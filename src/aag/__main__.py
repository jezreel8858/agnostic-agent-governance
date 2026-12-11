"""Support ``python -m aag`` alongside the installed entry point."""

from aag.interfaces.cli import main

raise SystemExit(main())
