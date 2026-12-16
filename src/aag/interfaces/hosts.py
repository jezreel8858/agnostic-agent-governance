"""CLI translation for the operator's host projections."""

from argparse import Namespace
from pathlib import Path

from aag.application.service import HOST_TARGETS, Ecosystem, render_bundle


def add_commands(commands) -> None:
    render = commands.add_parser("render", help="Generate a reviewable host bundle")
    render.add_argument("--output", type=Path, required=True)
    host = commands.add_parser("host", help="Check a bundle without installing it")
    actions = host.add_subparsers(dest="host_action", required=True)
    verify = actions.add_parser("verify", help="Check against the expected projection")
    diff = actions.add_parser("diff", help="Compare verified files to local customizations")
    register = actions.add_parser("register", help="Remember a verified original for this installation")
    register.add_argument("--destination", type=Path, required=True)
    diff.add_argument("--destination", type=Path, required=True)
    diff.add_argument("--base", metavar="INVENTORY_DIGEST")
    for parser in (render, verify, diff, register):
        parser.add_argument("--host", required=True, choices=HOST_TARGETS)
        parser.add_argument("--host-version", default="unknown")
        parser.add_argument("--executable", type=Path, help="Absolute path to the installed aag executable")
        parser.add_argument("--skill", action="append", metavar="ID@DIGEST")
        if parser is not render:
            parser.add_argument("--bundle", dest="output", type=Path, required=True)


def dispatch(args: Namespace, eco: Ecosystem | None = None) -> dict:
    options = dict(host_version=args.host_version, skills=args.skill, executable=args.executable,
                   register=getattr(args, "host_action", None) == "register", base=getattr(args, "base", None),
                   verify=args.command == "host", destination=getattr(args, "destination", None))
    if eco is not None:
        return eco.render(args.host, args.output, **options)
    return render_bundle(args.workspace or Path.cwd(), args.host, args.output, **options,
                         runtime_dir=args.runtime_dir, config_file=args.config)
