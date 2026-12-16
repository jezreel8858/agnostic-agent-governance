"""Fail closed on conflicting remote assets. Never execute files from the bundle."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from scripts.release import REPO, candidate, digest, output, require, verify_bundle


def gh(*args):
    require(os.environ.get("GH_TOKEN"), "GitHub credential missing")
    return subprocess.check_output(["gh", *args], text=True, encoding="utf-8")


def check_remote(info):
    obj = json.loads(gh("api", f"repos/{REPO}/git/ref/tags/{info['tag']}"))["object"]
    if obj["type"] == "tag":
        obj = json.loads(gh("api", f"repos/{REPO}/git/tags/{obj['sha']}"))["object"]
    require(obj["type"] == "commit" and obj["sha"] == info["commit"], "Release tag moved")
    # A failed promotion can be retried after an unrelated main fast-forward.
    diff = json.loads(gh("api", f"repos/{REPO}/compare/{info['commit']}...main?per_page=1"))
    require(diff["status"] in {"identical", "ahead"}
            and diff["merge_base_commit"]["sha"] == info["commit"], "Commit not on main")


def index_metadata(info):
    url = f"https://pypi.org/pypi/{info['name']}/{info['version']}/json"
    try:
        with urlopen(url, timeout=20) as response:
            require(response.status == 200 and response.url == url, "Unexpected PyPI response")
            data = json.load(response)
            require(isinstance(data, dict), "Invalid PyPI metadata")
            return data
    except HTTPError as exc:
        if exc.code == 404 and exc.url == url:
            return None
        raise


def pypi_exists(info, wheel):
    data = index_metadata(info)
    if data is None:
        return False
    item, = data["urls"]
    require(data["info"]["name"] == info["name"] and data["info"]["version"] == info["version"]
            and item["filename"] == wheel.name and item["digests"]["sha256"] == digest(wheel)
            and item["yanked"] is False, "Conflicting PyPI release. Never replace an existing file.")
    return True


def find_release(info):
    pages = json.loads(gh("api", "--paginate", "--slurp", f"repos/{REPO}/releases"))
    matches = [r for page in pages for r in page if r["tag_name"] == info["tag"]]
    require(len(matches) <= 1, "Ambiguous release")
    return matches[0] if matches else None


def missing_assets(release, notes, dist):
    require(release["body"].strip() == notes and type(release["draft"]) is bool
            and release["prerelease"] is False, "Different run, notes or release state")
    pending = {path.name: "sha256:" + digest(path) for path in dist.iterdir()}
    for asset in release["assets"]:
        name = asset["name"]
        require(asset["state"] == "uploaded" and name in pending
                and pending.pop(name) == asset["digest"], "Unexpected, unverified or conflicting asset")
    require(release["draft"] or not pending, "Public release is incomplete")
    return sorted(pending)


def github(info, dist, *, announce, published):
    tag = info["tag"]
    notes = (dist / "release-notes.md").read_text("utf-8")
    release = find_release(info)
    if not release:
        require(not announce and not published, "Cannot recover original draft. Review release history.")
        gh("release", "create", tag, "--repo", REPO, "--verify-tag", "--draft",
           "--title", f"AAG {tag}", "--notes-file", str(dist / "release-notes.md"))
        release = find_release(info)
    require(release, "Draft unavailable. Retry this job after checking GitHub.")
    pending = missing_assets(release, notes, dist)
    if announce:
        require(published and not pending, "Verify both destinations before announcement")
        if release["draft"]:
            gh("release", "edit", tag, "--repo", REPO, "--draft=false")
            final = find_release(info)
            require(final and not final["draft"] and not missing_assets(final, notes, dist),
                    "Check final release state")
    elif pending:
        gh("release", "upload", tag, "--repo", REPO, *(str(dist / name) for name in pending))
        require(not missing_assets(find_release(info), notes, dist), "Draft incomplete")
    else:
        require(published or release["draft"], "Public release without matching PyPI wheel")


def promote(command):
    info = candidate()
    if command == "preflight":
        check_remote(info)
        require(index_metadata(info) is None and not find_release(info),
                "Version exists. Resume failed jobs of the original run.")
        return
    dist = Path("dist")
    wheel = verify_bundle(info, dist, os.environ["SUMS_SHA"], os.environ["WHEEL_SHA"])
    check_remote(info)
    published = pypi_exists(info, wheel)
    if command == "pypi":
        if not published:
            require(os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL")
                    and os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN"), "OIDC unavailable")
            target = Path("pypi")
            target.mkdir()
            shutil.copyfile(wheel, target / wheel.name)
            require(digest(target / wheel.name) == os.environ["WHEEL_SHA"], "Upload copy changed")
        output("upload", "false" if published else "true")
    elif command in ("stage", "announce"):
        github(info, dist, announce=command == "announce", published=published)
    else:
        raise SystemExit("Expected preflight, stage, pypi or announce")


if __name__ == "__main__":
    promote(*sys.argv[1:])
