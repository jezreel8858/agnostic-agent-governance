"""Compose disposable windows for installed campaigns and benchmarks."""

import json

from aag.application.service import Ecosystem, parallel_runtime, repositories


def configure_window(root, paths, capabilities, ecosystem):
    config = root / "operator.toml"
    projects = ""
    if ecosystem:
        projects = "[ecosystems.demo.projects]\n" + "".join(
            f"{p.name}={json.dumps(p.name)}\n" for p in paths
        )
    config.write_text(
        'runtime_dir="runtime"\n'
        f"[parallel]\nallowed={json.dumps([root.as_posix()], ensure_ascii=False)}\n"
        f"[mcp]\ncapabilities={json.dumps(capabilities)}\n{projects}",
        encoding="utf-8",
    )
    # CLI/API overrides precede environment variables. Keep the disposable
    # fixture independent of any AAG_RUNTIME_DIR configured by the operator.
    runtime_dir = root / "runtime"
    if ecosystem:
        registry = Ecosystem("demo", config_file=config, runtime_dir=runtime_dir)
        return dict(window="pilot", ecosystem=registry)
    return dict(window="pilot", workspace=paths[0], config_file=config, runtime_dir=runtime_dir)


def admit(windows, paths):
    # Prepare in bounded batches so the discovery deadline applies independently
    # of runner speed. Both measured observations below cover the entire window.
    for offset in range(0, len(paths), 16):
        batch = paths[offset : offset + 16]
        preview = windows.sync(source="roots", folders=batch, dry_run=True)
        admitted = windows.sync(source="roots", folders=batch, admit=preview["admission_digest"])
        if any(p["status"] != "ready" for p in admitted["projects"]):
            raise ValueError("Fixture admission failed")
    return admitted["generation"]


def prepare(root, size, *, capabilities=("parallel",), ecosystem=False):
    """Set up disposable repositories outside all timed or observed requests."""
    root.mkdir()
    paths = repositories(root, 0, size)
    options = configure_window(root, paths, capabilities, ecosystem)
    windows = parallel_runtime(**options).windows
    windows.setup(paths[0])
    generation = admit(windows, paths)
    if len(windows.selected()["projects"]) != size:
        raise ValueError("Fixture count changed")
    return paths, options, generation


def select(windows, paths):
    inventory = paths[0].parent / "inventory.json"
    inventory.write_text(
        json.dumps(
            {"schema_version": "1", "complete": True, "folders": [{"path": str(p)} for p in paths]}
        ),
        encoding="utf-8",
    )
    args = dict(source="inventory", inventory=inventory)
    preview = windows.sync(**args, dry_run=True)
    report = windows.sync(
        **args, admit=preview.get("admission_digest"), confirm=preview.get("selection_digest")
    )
    if not report["complete"]:
        raise ValueError("Incomplete selection")
    return report


def window(root, count, *, excluded=False, trees=False):
    paths = repositories(root, 0, count + int(excluded))
    options = configure_window(
        root, paths, ["parallel", "operations", "collaboration", "modules"], False
    )
    if trees:
        from aag.application.service import initialize_project, lab_git

        for path in paths:
            initialize_project(path, None)
            lab_git(path, "add", ".")
            lab_git(path, "commit", "-m", "base")
            lab_git(path, "update-ref", "refs/remotes/origin/develop", "HEAD")
        config = options["config_file"]
        config.write_text(
            config.read_text(encoding="utf-8").replace(
                "[parallel]", "[parallel]\nworktree_dir=" + json.dumps((root / "wt").as_posix())
            ),
            encoding="utf-8",
        )
    runtime = parallel_runtime(**options)
    runtime.windows.setup(paths[0])
    select(runtime.windows, paths[:count])
    return paths, runtime


def demand(runtime, action, **values):
    return runtime.request({"schema_version": "1", "window": "pilot", "action": action, **values})
