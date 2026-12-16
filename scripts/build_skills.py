"""Build portable skill ZIPs with the installed wheel's Python, outside the checkout."""

import argparse
import hashlib
import io
import json
import re
from pathlib import Path
from zipfile import ZipFile, ZipInfo

BOOTSTRAP = "initialize-aag"


def names(version):
    return f"aag-initialize-skill-{version}.zip", f"aag-skills-{version}.zip"


def contents(version, manifest, read):
    """Select only declared Markdown, with the same relative paths as the installed pack."""
    files = {}
    for skill in manifest["skills"]:
        for path in (skill["path"], *skill.get("references", [])):
            files[path.removeprefix("skills/")] = read(path).encode("utf-8")
    first = {name: data for name, data in files.items() if name.startswith(BOOTSTRAP + "/")}
    entry = BOOTSTRAP + "/SKILL.md"
    if entry not in first:
        raise ValueError("Missing initialization skill")
    links = re.findall(r"\]\(([^)]+)\)", first[entry].decode("utf-8"))
    if not links or {f"{BOOTSTRAP}/{link}" for link in links} != set(first) - {entry}:
        raise ValueError("Incomplete standalone bootstrap references")
    return dict(zip(names(version), (first, files), strict=True))


def archive(files):
    # Stored entries avoid zlib differences. Pin timestamps, creator and mode on every OS.
    data = io.BytesIO()
    with ZipFile(data, "w") as out:
        for name, content in sorted(files.items()):
            entry = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            out.writestr(entry, content)
    return data.getvalue()


def build(output):
    from aag.contracts.distribution import provenance
    from aag.packs import load_manifest, read_pack_file

    version = provenance()["version"]
    resources = contents(version, load_manifest(), read_pack_file)
    output.mkdir()
    hashes = {}
    for name, files in resources.items():
        data = archive(files)
        with (output / name).open("xb") as stream:
            stream.write(data)
        with ZipFile(output / name) as result:
            if result.namelist() != sorted(files) or any(
                result.read(path) != content for path, content in files.items()
            ):
                raise ValueError("Invalid skill archive")
        hashes[name] = hashlib.sha256(data).hexdigest()
    return hashes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="A new private directory")
    print(json.dumps(build(parser.parse_args().output), sort_keys=True))
