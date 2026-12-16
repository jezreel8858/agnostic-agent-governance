"""Operator-only installation commands."""

from pathlib import Path

from aag.application.service import manage_installation
from aag.domain.errors import GovernanceError


def add_commands(commands) -> None:
    setup = commands.add_parser("setup", help="Prepare local configuration without replacing TOML")
    setup.add_argument("--home", required=True, type=Path)
    action = setup.add_mutually_exclusive_group()
    action.add_argument("--dry-run", action="store_true")
    action.add_argument("--check", action="store_true")

    upgrade = commands.add_parser("upgrade", help="Inspect or activate a local wheel")
    upgrade.add_argument("--home", type=Path)
    action = upgrade.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true")
    action.add_argument("--from", dest="wheel", type=Path)
    upgrade.add_argument("--wheelhouse", type=Path, help="Offline dependencies only")

    rollback = commands.add_parser("rollback", help="Activate the compatible previous executable")
    rollback.add_argument("--home", type=Path)

    remove = commands.add_parser("uninstall", help="Inspect removal of managed executables only")
    remove.add_argument("--home", required=True, type=Path)
    remove.add_argument("--apply", action="store_true", help="Remove using an independent CLI")


def installation_origin(*, declared: str | None = None) -> dict:
    return manage_installation(command="origin", home=None, declared=declared)


def dispatch(args) -> dict:
    if args.workspace or args.ecosystem or args.project:
        raise GovernanceError("invalid_selection", "Installation commands are machine-local")
    return manage_installation(
        command=args.command, home=args.home, config=args.config, runtime=args.runtime_dir,
        check=getattr(args, "check", False),
        dry_run=not args.apply if args.command == "uninstall" else getattr(args, "dry_run", False),
        wheel=getattr(args, "wheel", None), wheelhouse=getattr(args, "wheelhouse", None),
    )
