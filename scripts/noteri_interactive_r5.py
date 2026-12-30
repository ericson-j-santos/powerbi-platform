"""#33: local, non-elevated adaptation of NoteriControlPlaneBootstrap (3a46e232)."""
import ctypes, hashlib, json, os, pathlib, platform, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path

REPO = "ericson-j-santos/powerbi-platform"
REV = "cfac1016334e95fb7a1d3688d77f344210372c0f"
FILE = "scripts/bootstrap_powerbi_platform_noteri.py"
DIGEST = "0df37a25d09465510223da3f4c4914347caa4ef2ef4d0ec30ec4b0a227511d0c"
PACKAGE = "SIIAC_R5_DEV_candidata.zip"
R5 = "413a419ec24c189ad1d29c53e6dfc4de8df1dac8bc647bcb3094d1718a26041e"
JOB = 163620918716
RUN = 52854714860
HEAD = "1b454fbdae2abce3f53039eab304150882cc50fc"

def check(ok, code):
    if not ok:
        raise SystemExit(code)

def validate(job, payload):
    check(job.get("id")==JOB and job.get("run_id")==RUN and job.get("head_sha")==HEAD
          and job.get("name")=="isolated-r5" and job.get("status")=="queued"
          and job.get("run_attempt")==1 and not job.get("runner_id"), "JOB_MISMATCH")
    check(hashlib.sha256(payload).hexdigest()==DIGEST, "INSTALLER_MISMATCH")

def copy_verified(paths, dest):
    def valid(p):
        return p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==R5
    if dest.exists():
        check(valid(dest),"LOCAL_CONFLICT")
        return
    src=next((p for p in paths if valid(p)),None)
    check(src is not None,"PRIVATE_DRIVE_OR_DOWNLOAD_REQUIRED")
    dest.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        t=Path(tmp)/PACKAGE
        shutil.copyfile(src,t)
        check(valid(t),"TRANSFER_FAILED")
        os.link(t,dest)
    check(valid(dest),"READBACK_FAILED")

def main():
    check(len(sys.argv)==1 and os.name=="nt" and platform.node().lower()=="noteri","NOTERI_REQUIRED")
    check(not os.getenv("GITHUB_ACTIONS") and not ctypes.windll.shell32.IsUserAnAdmin(),"LOCAL_STANDARD_USER_REQUIRED")
    k=ctypes.windll.kernel32
    sid=ctypes.c_ulong()
    check(k.ProcessIdToSessionId(os.getpid(),ctypes.byref(sid)) and sid.value>0 and
          sid.value==k.WTSGetActiveConsoleSessionId(),"CONSOLE_REQUIRED")
    base=Path(os.environ["LOCALAPPDATA"])
    root=base/"ReqSys"/"NoteriControlPlaneBootstrap"/REV
    root.mkdir(exist_ok=True,parents=True)
    import msvcrt
    with (root/"activation.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        gh=shutil.which("gh")
        check(gh,"GH_REQUIRED")
        def api(path):
            return json.loads(subprocess.check_output([gh,"api",path],timeout=30))
        check(api("user")["login"].lower()==REPO.split("/")[0],"ACCOUNT")
        url=f"https://raw.githubusercontent.com/{REPO}/{REV}/{FILE}"
        with urllib.request.urlopen(url,timeout=30) as res:
            data=res.read(65536)
        def gate():
            validate(api(f"repos/{REPO}/actions/jobs/{JOB}"),data)
        gate()
        paths=[Path.home()/"Downloads"]
        if os.getenv("R5_DRIVE_ROOT"):
            paths.insert(0,Path(os.environ["R5_DRIVE_ROOT"]))
        paths += [Path(f"{d}:/{p}") for d in "DEFGHIJKLMNOPQRSTUVWXYZ" for p in ("Meu Drive","My Drive")
                  if k.GetLogicalDrives() & (1 << (ord(d)-65))]
        copy_verified([p/PACKAGE for p in paths],base/"SIIAC_R5_DEV"/PACKAGE)
        print("R5_SHA256_OK",flush=True)
        gate()
        # Execute exactly the checked bytes in isolated Python, with no shell.
        raise SystemExit(subprocess.run([sys.executable,"-I","-"],input=data,cwd=root).returncode)

if __name__=="__main__":
    main()
