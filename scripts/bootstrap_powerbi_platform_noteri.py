#!/usr/bin/env python3
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import platform
import shutil
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

EXPECTED_HOST = "NOTERI"
TARGET_REPO = "ericson-j-santos/powerbi-platform"
TARGET_URL = f"https://github.com/{TARGET_REPO}"
RUNNER_NAME = "Noteri"
RUNNER_LABELS = ["pc24x7", "powerbi-platform"]
# Adapted from reqsys-v2-enterprise-real 2069d377, scoped to #33.
RUN = 52854714860
JOB = 163620918716
HEAD = "1b454fbdae2abce3f53039eab304150882cc50fc"
ARCHIVE = "SIIAC_R5_DEV_candidata.zip"
DIGEST = "413a419ec24c189ad1d29c53e6dfc4de8df1dac8bc647bcb3094d1718a26041e"

class BootstrapError(RuntimeError):
    def __init__(self, state: str, message: str) -> None:
        super().__init__(message)
        self.state = state


def emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def gh_env() -> dict[str, str]:
    env = os.environ.copy()
    env.pop("GH_TOKEN", None)
    env.pop("GITHUB_TOKEN", None)
    return env


def child_env() -> dict[str, str]:
    env = os.environ.copy()
    env.pop("GH_TOKEN", None)
    env.pop("GITHUB_TOKEN", None)
    return env


def validate_host() -> str:
    if os.name != "nt":
        raise BootstrapError("windows_required", "Windows obrigatório")
    host = platform.node().strip()
    if host.casefold() != EXPECTED_HOST.casefold():
        raise BootstrapError("host_not_authorized", f"host não autorizado: {host}")
    return host


def find_gh() -> str:
    gh = shutil.which("gh")
    if not gh:
        raise BootstrapError("github_cli_required", "GitHub CLI ausente")
    return gh


def gh(args: list[str], *, timeout: int = 45) -> str:
    proc = subprocess.run(
        [find_gh(), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        env=gh_env(),
    )
    if proc.returncode != 0:
        raise BootstrapError("github_api_failed", f"gh falhou: {args[0]}")
    return proc.stdout.strip()


def runner_home() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        raise BootstrapError("localappdata_missing", "LOCALAPPDATA não definido")
    return Path(local) / "PowerBIPlatform" / str(RUN)


def binary_contract(root: Path) -> bool:
    return (
        (root / "config.cmd").is_file()
        and (root / "run.cmd").is_file()
        and (root / "bin" / "Runner.Listener.exe").is_file()
    )


def local_contract(root: Path) -> bool:
    return binary_contract(root) and (root / ".runner").is_file()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_extract(zip_path: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    root = target.resolve()
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            destination = (target / member.filename).resolve()
            if root not in destination.parents and destination != root:
                raise BootstrapError("runner_archive_invalid", "caminho inválido no ZIP")
        archive.extractall(target)


def require(value, reason):
    if not value:
        raise BootstrapError(reason, reason)


def stage(source, dest, digest=DIGEST):
    if dest.exists():
        require(sha256_file(dest) == digest, "existing_archive_conflict")
        return
    require(source.is_file() and sha256_file(source) == digest, "private_drive_required")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        copy = Path(tmp) / dest.name
        shutil.copyfile(source, copy)
        require(sha256_file(copy) == digest, "transfer_mismatch")
        os.link(copy, dest)
    require(sha256_file(dest) == digest, "readback_failed")


def api(path):
    return json.loads(gh(["api", f"repos/{TARGET_REPO}/actions/{path}"]))


def gate():
    job = api(f"jobs/{JOB}")
    require(job["run_id"] == RUN and job["head_sha"] == HEAD and
            job["name"] == "isolated-r5" and job["status"] == "queued" and
            set(job["labels"]) == {"self-hosted","Windows","X64","pc24x7"}, "job_changed")
    reg = api("runners?per_page=100")
    require(reg["total_count"] == len(reg["runners"]), "incomplete_inventory")
    for r in reg["runners"]:
        tags = {v["name"].lower() for v in r["labels"]}
        require(r["name"].lower() != RUNNER_NAME.lower() and
                not {x.lower() for x in job["labels"]} <= tags, "reconcile_existing_runner")


def install(root):
    release = json.loads(gh(["api", "repos/actions/runner/releases/latest"]))
    tag = release["tag_name"]
    name = f"actions-runner-win-x64-{tag.lstrip('v')}.zip"
    asset, = [a for a in release["assets"] if a["name"] == name]
    url = asset["browser_download_url"]
    require(url == f"https://github.com/actions/runner/releases/download/{tag}/{name}", "asset")
    with tempfile.TemporaryDirectory() as folder:
        package = Path(folder) / name
        with urllib.request.urlopen(url, timeout=120) as response, package.open("xb") as out:
            shutil.copyfileobj(response, out)
        require(asset.get("digest") == "sha256:" + sha256_file(package), "runner_digest")
        safe_extract(package, root)
    require(binary_contract(root), "runner_incomplete")


def main():
    validate_host()
    session = ctypes.c_ulong()
    kernel = ctypes.windll.kernel32
    require(kernel.ProcessIdToSessionId(os.getpid(), ctypes.byref(session)) and
            session.value > 0 and session.value == kernel.WTSGetActiveConsoleSessionId(),
            "interactive_console_required")
    require(not os.getenv("GITHUB_ACTIONS"), "local_session_only")
    require(gh(["api","user","--jq",".login"]).lower() == TARGET_REPO.split("/")[0], "account")
    gate()
    require((Path(os.environ["ProgramFiles"]) / "Microsoft Power BI Desktop/bin/PBIDesktop.exe").is_file(), "desktop")
    dest = Path(os.environ["LOCALAPPDATA"]) / "SIIAC_R5_DEV" / ARCHIVE
    sources = [Path(os.getenv("R5_DRIVE_ROOT", "G:/My Drive")), Path("G:/Meu Drive"), Path.home() / "Downloads"]
    stage(next((d / ARCHIVE for d in sources if (d / ARCHIVE).is_file()), dest), dest)
    emit({"private_copy_verified": True})
    root = runner_home()
    root.mkdir(parents=True, exist_ok=False)
    install(root)
    gate()
    env = child_env()
    env["ACTIONS_RUNNER_INPUT_TOKEN"] = gh(["api","-X","POST",
        f"repos/{TARGET_REPO}/actions/runners/registration-token","--jq",".token"])
    require(len(env["ACTIONS_RUNNER_INPUT_TOKEN"]) >= 20, "registration")
    proc = subprocess.run([str(root/"bin/Runner.Listener.exe"),"configure","--unattended",
        "--ephemeral","--url",TARGET_URL,"--name",RUNNER_NAME,"--labels",",".join(RUNNER_LABELS),
        "--work","_work"], cwd=root, env=env, capture_output=True, timeout=120)
    del env["ACTIONS_RUNNER_INPUT_TOKEN"]
    require(proc.returncode == 0 and local_contract(root), "registration_failed")
    record = json.loads((root/".runner").read_text(encoding="utf-8-sig"))
    require(record["agentName"] == RUNNER_NAME and next(v for k,v in record.items() if k.lower()=="githuburl").rstrip("/") == TARGET_URL, "wrong_scope")
    require(api(f"jobs/{JOB}")["status"] == "queued", "job_changed")
    subprocess.run([str(root/"run.cmd")], cwd=root, env=env, check=True)
    result = api(f"jobs/{JOB}")
    emit({"target": JOB, "runner": result.get("runner_name"), "status": result.get("status")})


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        emit({"ok":False,"stage":getattr(exc,"state",type(exc).__name__)})
        raise SystemExit(1)
