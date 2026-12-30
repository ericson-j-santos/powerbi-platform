"""Local console only. Guard for #33. Does not grant an exclusive GitHub routing reservation."""
import hashlib, json, os, platform, subprocess, sys, urllib.request
from pathlib import Path

REPO = "ericson-j-santos/powerbi-platform"
REV = "ff5c3b31f29af034c3f5857a67db528451c42e98"
SHA = "abd49c3a3fa25aaa3d4001337390149f5291bd2c68de56cf51805e324da8ce54"
REF = "refs/heads/dev/33-siiac-r5-noteri"
HOST = "Noteri"
KEY = "isolated-r5"

def require(condition):
    if not condition:
        raise SystemExit("R5_DENIED")

def config(data):
    require(hashlib.sha256(data).hexdigest()==SHA)
    scope={"__name__":"pinned_launcher"}
    exec(compile(data,"ff5c3b31","exec"),scope)
    require(scope["REPO"]==REPO)
    return scope

def verify(c,e,j):
    expected={"GITHUB_REPOSITORY":REPO,"GITHUB_RUN_ID":str(c["RUN"]),
              "GITHUB_RUN_ATTEMPT":"1","GITHUB_JOB":KEY,"GITHUB_SHA":c["HEAD"],
              "GITHUB_REF":REF,"GITHUB_EVENT_NAME":"workflow_dispatch",
              "RUNNER_NAME":HOST,"RUNNER_OS":"Windows","RUNNER_ARCH":"X64"}
    require(all(e.get(k)==v for k,v in expected.items()))
    require(j.get("id")==c["JOB"] and j.get("run_id")==c["RUN"] and
            j.get("run_attempt")==1 and j.get("head_sha")==c["HEAD"] and
            j.get("name")==KEY and j.get("status")=="in_progress" and
            j.get("runner_name")==HOST and int(j.get("runner_id") or 0)>0)

def main():
    require(os.name=="nt" and platform.node().casefold()==HOST.casefold())
    if sys.argv[1:]==["check"]:
        root=Path(__file__).resolve().parent
        c=config((root/"launcher.py").read_bytes())
        url=f"https://api.github.com/repos/{REPO}/actions/jobs/{c['JOB']}"
        with urllib.request.urlopen(url,timeout=12) as res:
            verify(c,os.environ,json.load(res))
        with (root/"claimed").open("x") as f:
            f.write(str(c["JOB"]))
        return
    require(len(sys.argv)==1 and not os.getenv("GITHUB_ACTIONS"))
    require(not os.getenv("ACTIONS_RUNNER_HOOK_JOB_STARTED"))
    url=f"https://raw.githubusercontent.com/{REPO}/{REV}/scripts/noteri_interactive_r5.py"
    with urllib.request.urlopen(url,timeout=20) as res:
        data=res.read(65536)
    c=config(data)
    root=Path(os.environ["LOCALAPPDATA"])/"ReqSys"/"NoteriControlPlaneBootstrap"/REV
    root.mkdir(parents=True,exist_ok=True)
    guard=Path(__file__).read_bytes()
    hook=("& '"+sys.executable.replace("'","''")+"' -I (Join-Path $PSScriptRoot 'guard.py') check\n"
          "if (-not $? -or $LASTEXITCODE -ne 0) { exit 1 }\nexit 0\n")
    for name,body in [("launcher.py",data),("guard.py",guard),("before.ps1",hook.encode("utf-8-sig"))]:
        path=root/name
        if not path.exists():
            with path.open("xb") as f: f.write(body)
        require(path.read_bytes()==body)
    require(not (root/"claimed").exists())
    env=dict(os.environ,ACTIONS_RUNNER_HOOK_JOB_STARTED=str(root/"before.ps1"))
    raise SystemExit(subprocess.run([sys.executable,"-I",str(root/"launcher.py")],env=env).returncode)

if __name__=="__main__":
    main()
