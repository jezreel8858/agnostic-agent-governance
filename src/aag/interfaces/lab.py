"""Optional local CLI. No consumer workspace or personal profile is inferred."""

import json
import os
import sys
from pathlib import Path

from aag.application.service import lab_calibrate, laboratory


def positive(text):
    value = int(text)
    if value < 0:
        raise ValueError("nonnegative integer required")
    return value


def add_commands(commands):
    actions = commands.add_parser(
        "lab", help="Run an isolated qualification campaign"
    ).add_subparsers(dest="action", required=True)
    for name in (
        "calibrate",
        "doctor",
        "prepare",
        "run",
        "resume",
        "cancel",
        "retry",
        "result",
        "compare",
        "diagnose",
        "insights",
        "clean",
        "skill",
        "pilot",
    ):
        p = actions.add_parser(name)
        formats = ("json", "human", "html") if name == "insights" else ("json", "human")
        p.add_argument("--format", choices=formats, default="json")
        if name in ("run", "resume", "retry", "calibrate"):
            p.add_argument("--review-timeout", type=positive, default=120)
            p.add_argument("--judge", choices=("off", "shadow"), default="off")
            p.add_argument("--judge-url")
            p.add_argument("--judge-model")
            p.add_argument("--judge-max-calls", type=positive)
            p.add_argument("--judge-max-output-tokens", type=positive)
            p.add_argument("--judge-timeout", type=positive)
            p.add_argument("--authorize-judge", choices=("synthetic-local", "calibration-local"))
        if name == "calibrate":
            p.add_argument(
                "--split", choices=("regression", "development", "reserved"), default="reserved"
            )
            p.add_argument("--label", action="store_true")
            p.add_argument("--repeats", type=positive, default=1)
            for key in ("reference", "second", "resolution", "candidate"):
                p.add_argument("--" + key, type=Path)
            continue
        if name in ("doctor", "prepare", "run"):
            p.add_argument("--provider", choices=("copilot", "codex", "claude", "simulator"))
        if name in ("prepare", "run"):
            p.add_argument("--suite", choices=("offline", "full", "sdk", "ide"), default="offline")
            p.add_argument("--seed", type=positive, default=43)
            p.add_argument("--case", help="Run a single SDK scenario with its prerequisites")
            p.add_argument("--profile", default="isolated")
            p.add_argument("--effort", choices=("low", "medium", "high"))
            model = p.add_mutually_exclusive_group()
            model.add_argument("--model")
            model.add_argument("--select-models", action="store_true")
            p.add_argument("--explore", action="store_true")
            for key, default in (
                ("sessions", 8),
                ("turns", 12),
                ("attempts", 3),
                ("seconds", 600),
                ("tokens", None),
            ):
                p.add_argument("--max-" + key, type=positive, default=default, dest=key)
            p.add_argument("--max-credits", type=float, dest="credits")
            p.add_argument("--max-cost-usd", type=float, dest="cost_usd")
        elif name not in ("doctor", "skill"):
            p.add_argument("--id")
        if name in ("prepare", "run", "retry", "pilot"):
            p.add_argument("--host", choices=("intellij", "vscode"))
        if name in ("run", "resume", "retry"):
            p.add_argument("--human-review", choices=("off", "ambiguous", "all"), default="off")
            p.add_argument("--authorize-spend", action="store_true")
            p.add_argument("--account")
            p.add_argument("--billing", choices=("copilot", "api", "chatgpt", "apiKey"))
            p.add_argument("--inject", choices=("MAI-11",))
        if name == "retry":
            p.add_argument("--failed", required=True, action="store_true")
        if name == "clean":
            p.add_argument("--purge", action="store_true")
        if name == "compare":
            p.add_argument("--baseline", required=True)
            p.add_argument("--baseline-file", type=Path)
            p.add_argument(
                "--variable",
                choices=("version", "model", "sdk", "host", "profile", "configuration", "repeat"),
                default="version",
            )
        if name == "pilot":
            p.add_argument("--ide-version")
            p.add_argument("--extension-version")
            p.add_argument("--collect", action="store_true")


def run_lab(args):
    try:
        if any((args.workspace, args.project, args.config, args.ecosystem, args.work_context)):
            raise ValueError("synthetic_only")
        runtime = args.runtime_dir or (
            Path(os.environ["AAG_LAB_HOME"]) if os.getenv("AAG_LAB_HOME") else None
        )
        operator = laboratory(runtime) if args.action != "calibrate" else None
        if getattr(args, "select_models", False):
            if not args.provider or not sys.stdin.isatty():
                raise ValueError("interactive_model_required")
            models = operator.doctor(args.provider).get("models", ())
            if not models:
                raise ValueError("model_unavailable")
            for i, model in enumerate(models, 1):
                print(f"{i}. {model}", file=sys.stderr)
            print("Selecione um modelo. Use 0 para cancelar.", file=sys.stderr)
            choice = int(input())
            if not 1 <= choice <= len(models):
                return 130
            args.model = models[choice - 1]
        if args.action == "calibrate":
            try:
                result = lab_calibrate(vars(args))
            except (ValueError, KeyError, TypeError, OSError):
                raise ValueError("invalid_calibration") from None
        elif args.action == "pilot":
            from aag.interfaces.lab_pilot import collect, guide

            result = operator.pilot(vars(args), guide, collect)
        else:
            result = operator.command(vars(args))
        if args.action == "skill":
            print(result["skill"])
        elif args.action == "insights" and args.format == "html":
            from aag.interfaces.lab_insights import render

            print(render(result))
        elif args.format == "human" and "exceptions" in result:
            metrics = result["metrics"]
            print(
                f"{result['id']} · {result['state']} · {metrics['verified']}/{metrics['applicable']} verificados"
            )
            for item in result["evaluations"]:
                dims = item["dimensions"]
                print(
                    item["id"],
                    item["provider"],
                    item["host"],
                    "·",
                    " ".join(f"{k}={v}" for k, v in dims.items() if k != "version"),
                )
                for k in ("human_review", "shadow"):
                    if k in item:
                        print(" ", k, item[k]["status"], item[k]["decision"] or "-")
            actions = {
                "repeat_required_operation": "Repita a operação obrigatória.",
                "inspect_and_retry": "Confira a evidência e repita o caso.",
                "run_native_pilot": "Use aag lab pilot e confira o cliente.",
                "review_budget": "Confira identidade, autorização e orçamento.",
                "stop_and_review_scope": "Interrompa e confira o escopo.",
                "collect_full_trace": "Repita com captura completa.",
                "review_answer_locally": "Revise a resposta no cliente.",
                "review_session": "Confira o encerramento da sessão e a propriedade dos recursos.",
            }
            for r in result["exceptions"]:
                print(
                    *(r[k] for k in ("host", "provider", "id") if k in r),
                    r["verdict"],
                    r["reason"],
                    "→",
                    actions.get(r["next"], r["next"]),
                )
        else:
            print(
                json.dumps(
                    result,
                    allow_nan=False,
                    ensure_ascii=True,
                    indent=2 if args.format == "human" else None,
                )
            )
        if args.action == "calibrate":
            # Emit the complete import shape first. Only receipts from this invocation
            # carry its stop signal, never a cancelled reference supplied as input.
            receipts = result.get("labels", ()) or (result.get("shadow") or {}).get("receipts", ())
            if any(item["status"] == "cancelled" for item in receipts):
                return 130
        if result.get("state") in {"cancelled", "interrupted"}:
            return 130
        if result.get("metrics", {}).get("failed"):
            return 1
        if (
            result.get("state") == "stopped"
            or result.get("exceptions")
            or result.get("session_errors")
            or result.get("problem")
            or result.get("compatible") is False
        ):
            return 3
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        # Only local fixed codes, never untrusted paths, SDK exceptions or arguments.
        allowed = {
            "resource_changed",
            "identity_changed",
            "invalid_calibration",
            "invalid_campaign",
            "context_changed",
            "no_campaign",
            "invalid_baseline",
            "baseline_file_required",
            "interactive_model_required",
            "synthetic_only",
            "combination_required",
            "invalid_limit",
            "model_unavailable",
            "terminal_state",
            "invalid_identifier",
            "invalid_case",
            "pilot_required",
            "version_required",
            "invalid_observation",
            "invalid_history",
            "workspace_busy",
            "private_path_in_workspace",
            "discovery_link_rejected",
        }
        code = getattr(exc, "code", str(exc))
        print(
            json.dumps({"error": code if code in allowed else "lab_unavailable"}), file=sys.stderr
        )
        return 2
