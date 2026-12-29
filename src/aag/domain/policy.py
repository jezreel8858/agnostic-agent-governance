"""Deterministic admission rules; no function in this module performs effects."""

from __future__ import annotations

from .errors import GovernanceError
from .knowledge import KNOWLEDGE_CAPABILITY, KNOWLEDGE_EFFECT, normalize_remote_scope
from .models import Authorization, Decision, HostCapabilities, OperationRequest, Policy
from .scope import is_protected_target, validate_relative_target
from .serialization import canonical_digest
from .work_items import ITEM_CAPABILITIES, READS, validate_scope

_AUTHORIZATION_REQUIRED = frozenset({"write", "execute", "external_write"})


def evaluate(request: OperationRequest, policy: Policy, host: HostCapabilities,
             authorization: Authorization | None = None) -> Decision:
    """Evaluate trusted policy/host facts and an optional application-issued authorization.

    The caller establishes the trust of policy, host observations and approval source.
    An authorization supplied by the model must never become this trusted argument.
    """
    if not isinstance(request, OperationRequest) or not isinstance(policy, Policy) or not isinstance(host, HostCapabilities):
        return Decision("deny", ("invalid_contract",))
    if request.effect not in policy.allowed_effects:
        return Decision("deny", ("effect_not_allowed",))
    if request.capability not in host.capabilities:
        return Decision("deny", ("capability_unavailable",))
    try:
        if request.capability in ITEM_CAPABILITIES:
            expected = "read" if request.capability in READS else "external_write"
            if request.effect != expected or request.targets or request.remote is not None:
                return Decision("deny", ("invalid_item_scope",))
            validate_scope(request.capability, request.parameters)
        elif request.capability == KNOWLEDGE_CAPABILITY:
            if request.effect != KNOWLEDGE_EFFECT:
                return Decision("deny", ("capability_effect_mismatch",))
            if request.targets:
                return Decision("deny", ("mixed_target_scope",))
            if request.remote is None:
                return Decision("deny", ("remote_scope_required",))
            normalize_remote_scope(request.remote)
        else:
            if request.remote is not None:
                return Decision("deny", ("unexpected_remote_scope",))
            if request.effect == KNOWLEDGE_EFFECT:
                return Decision("deny", ("external_capability_unsupported",))
            if not request.targets:
                return Decision("deny", ("scope_required",))
            for target in request.targets:
                validate_relative_target(target)
                # Preimages are for editable files. Keep ordinary consultation unchanged.
                if ((request.effect != "read" or request.parameters.get("metadata_only"))
                        and is_protected_target(target, policy.protected_paths)):
                    return Decision("deny", ("protected_target",))
    except GovernanceError as exc:
        return Decision("deny", (exc.code,))
    if request.effect not in policy.required_controls:
        return Decision("deny", ("policy_controls_undefined",))
    required = tuple(sorted(set(policy.required_controls[request.effect]) | set(request.required_controls)))
    missing = tuple(control for control in required if control not in host.controls)
    if missing:
        return Decision("deny", ("control_unavailable",), missing)
    if authorization is not None:
        if not isinstance(authorization, Authorization):
            return Decision("deny", ("invalid_authorization",))
        if authorization.request_digest != canonical_digest(request.to_dict()):
            return Decision("deny", ("authorization_request_mismatch",))
        if request.capability in ITEM_CAPABILITIES and authorization.source != "local_operator":
            return Decision("deny", ("untrusted_item_authorization",))
    needs_approval = request.effect in _AUTHORIZATION_REQUIRED or request.effect in policy.approval_effects
    if needs_approval and authorization is None:
        return Decision("require_approval", ("authorization_required",), ("trusted_authorization",))
    return Decision("allow", ("policy_satisfied",), required)
