#!/usr/bin/env python3
# coding: utf-8
"""Build a copy-only acoustic-video test bundle from the current clean Git commit.

Does not execute the robot backend or make any site/network connections.
Windows builds static frontend only; Linux/ARM app build is separate.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
FRONTEND = ROOT / "web"
SERVER = ROOT / "server"


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(ROOT), *args], stderr=subprocess.STDOUT
    ).decode("utf-8", errors="replace").strip()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def copy(src: Path, target: Path) -> None:
    if not src.is_file():
        raise FileNotFoundError(src)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, target)


def assert_clean() -> None:
    status = git("status", "--porcelain")
    if status:
        raise RuntimeError("Commit/stash all source changes before packaging.")
def tracked_server_files() -> list[Path]:
    raw = subprocess.check_output(
        ["git", "-C", str(ROOT), "ls-files", "-z", "--", "server"]
    )
    result: list[Path] = []
    for value in raw.split(b"\x00"):
        if not value:
            continue
        relative = Path(os.fsdecode(value))
        name = relative.name
        posix = relative.as_posix()
        if posix.startswith("server/component/") and name.endswith(".py"):
            if not name.startswith("test_"):
                result.append(relative)
        elif relative.parent.as_posix() == "server" and name.endswith(".py"):
            if not name.startswith(("test_", "mock_")):
                result.append(relative)
        elif posix.startswith("server/HKptz/"):
            if name.endswith(".py") or posix.startswith("server/HKptz/libArm/"):
                if not name.endswith((".log", ".pyc")):
                    result.append(relative)
        elif posix.startswith("server/models/"):
            result.append(relative)
        elif posix == "server/PlnsCru.spec":
            result.append(relative)
    return sorted(set(result))


def build_frontend() -> Path:
    print("== Vue frontend build ==")
    cmd = ["npm.cmd" if os.name == "nt" else "npm",
           "run", "build", "--", "--outDir", ".local-build", "--emptyOutDir"]
    run = subprocess.run(cmd, cwd=str(FRONTEND), text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         errors="replace", check=False)
    if run.returncode:
        print(run.stdout[-5000:].encode('ascii', 'backslashreplace').decode('ascii'))
        raise RuntimeError("Vue build failed (npm exit {})".format(run.returncode))
    print("\n".join(run.stdout.splitlines()[-5:]).encode('ascii', 'backslashreplace').decode('ascii'))
    web_build = FRONTEND / ".local-build"
    if not (web_build / "index.html").is_file():
        raise RuntimeError("Built web/index.html missing")
    return web_build
def create_stage(stage: Path, frontend_output: Path, commit: str) -> None:
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    web_dest = stage / "frontend" / "web_plns"
    shutil.copytree(frontend_output, web_dest)

    backend_dest = stage / "backend"
    for relative in tracked_server_files():
        src = ROOT / relative
        out = backend_dest / Path(*relative.parts[1:])
        copy(src, out)

    for file, target in (
        ("scripts/field_preflight.sh", "scripts/field_preflight.sh"),
        ("scripts/build_arm_in_stage.sh", "scripts/build_arm_in_stage.sh"),
        ("scripts/TEST_DEPLOY_README.md", "README_FIELD_DEPLOY.md"),
        ("ACOUSTIC_LIVE_VIDEO.md", "ACOUSTIC_LIVE_VIDEO.md"),
        ("FIELD_TEST_2026-09-29.md", "FIELD_TEST_2026-09-29.md"),
    ):
        copy(ROOT / file, stage / target)

    # Build scripts must have Unix line endings and no BOM on Linux ARM.
    for name in ("field_preflight.sh", "build_arm_in_stage.sh"):
        path = stage / "scripts" / name
        data = path.read_bytes().replace(b"\r\n", b"\n")
        path.write_bytes(data.lstrip(b"\xef\xbb\xbf"))

    manifest = {
        "package": "6A23-acoustic-live-video-test",
        "status": "TEST_CANDIDATE_NOT_FIELD_VALIDATED",
        "repository": "zhaoyang-0124/6A23",
        "branch": git("branch", "--show-current"),
        "git_commit": commit,
        "built_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "frontend": "frontend/web_plns",
        "backend": "backend",
        "system": "Target Linux/ARM must be verified; no ARM binary included",
        "requires_approved_field_test": True,
        "config_yaml_included": False,
        "production_service_modified": False,
    }
    (stage / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
def validate(stage: Path, archive: Path) -> tuple[int, str]:
    forbidden_names = {
        "Config.yaml", ".env", ".env.local", "plns_cru", "mock_server.py",
    }
    files = sorted(path for path in stage.rglob("*") if path.is_file())
    names = {path.name for path in files}
    if names & forbidden_names:
        raise RuntimeError("Unexpected credential/runtime file in bundle")
    if any("__pycache__" in path.parts or "node_modules" in path.parts
           or ".venv" in path.parts for path in files):
        raise RuntimeError("Unexpected developer cache in bundle")
    required = (
        "frontend/web_plns/index.html", "backend/PlnsCru.py",
        "backend/Command.py", "backend/Config.py",
        "backend/component/AcousticVideo.py",
        "backend/component/XSheng.py",
        "backend/component/Media.py", "backend/PlnsCru.spec",
        "scripts/build_arm_in_stage.sh",
        "scripts/field_preflight.sh",
        "README_FIELD_DEPLOY.md",
    )
    for relative in required:
        if not (stage / relative).is_file():
            raise RuntimeError("Missing required artifact: " + relative)

    checksums = [
        "{}  {}".format(sha256(path), path.relative_to(stage).as_posix())
        for path in files
    ]
    # Write LF even on Windows so Linux sha256sum -c does not see CR in paths.
    with (stage / "CHECKSUMS.sha256").open(
        "w", encoding="utf-8", newline="\n"
    ) as target:
        target.write("\n".join(checksums) + "\n")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=7, allowZip64=True) as stream:
        for path in sorted(stage.rglob("*")):
            if not path.is_file():
                continue
            arc_name = "{}/{}".format(stage.name, path.relative_to(stage).as_posix())
            info = zipfile.ZipInfo.from_file(path, arcname=arc_name)
            info.compress_type = zipfile.ZIP_DEFLATED
            if path.name in ("field_preflight.sh", "build_arm_in_stage.sh"):
                info.external_attr = (0o100755 << 16)
                info.create_system = 3
            with path.open("rb") as file:
                stream.writestr(info, file.read(), compress_type=zipfile.ZIP_DEFLATED,
                                compresslevel=7)
    with zipfile.ZipFile(archive) as stream:
        bad = stream.testzip()
        if bad:
            raise RuntimeError("Damaged zip entry: " + bad)
        if any("Config.yaml" in n or "node_modules" in n
               for n in stream.namelist()):
            raise RuntimeError("Forbidden entries in the ZIP")
    return len(files) + 1, sha256(archive)
def main() -> None:
    assert_clean()
    commit = git("rev-parse", "HEAD")
    if not git("branch", "--show-current") == "feature/acoustic-live-video":
        raise RuntimeError("Wrong branch: require feature/acoustic-live-video")
    frontend = build_frontend()
    # Build output is ignored by Git; ensure the package reflects this commit.
    assert_clean()
    short = commit[:8]
    name = "6A23-acoustic-live-video-test-{}".format(short)
    OUT.mkdir(exist_ok=True)
    stage = OUT / name
    archive = OUT / (name + ".zip")
    create_stage(stage, frontend, commit)
    if archive.exists():
        archive.unlink()
    count, ziphash = validate(stage, archive)
    assert_clean()
    print("TEST_PACKAGE_PATH={}".format(archive))
    print("TEST_PACKAGE_SHA256={}".format(ziphash))
    print("TEST_PACKAGE_BYTES={}".format(archive.stat().st_size))
    print("TEST_PACKAGE_FILE_COUNT={}".format(count))
    print("TEST_PACKAGE_COMMIT={}".format(commit))
    print("TEST_PACKAGE_READY")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError, OSError) as exc:
        print("TEST_PACKAGE_FAILED: {}".format(exc), file=sys.stderr)
        sys.exit(1)
