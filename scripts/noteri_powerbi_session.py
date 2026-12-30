"""PC24x7 #33: visible per-user Power BI task. Only the reviewed R5 profile."""
import ctypes, hashlib, json, os, platform, subprocess, sys, urllib.request
from pathlib import Path
PROFILE = dict(host="Noteri",repo="ericson-j-santos/powerbi-platform",run=52854714860,
    job=163620918716,head="1b454fbdae2abce3f53039eab304150882cc50fc",attempt=1,
    revision="52a70f82c5bfcd4a9cab7aa7bbcef730726df7ec",
    digest="0b41e197d23d30e10b59b19f4c730504e8dd05501725dd941f6728049cce2ee9",
    minutes=5,task="PC24x7-PowerBI-33")
P=PROFILE
def check(ok,msg):
    if not ok: raise SystemExit(msg)
def pending(j):
    return all(j.get(k)==v for k,v in dict(id=P["job"],run_id=P["run"],run_attempt=P["attempt"],
        head_sha=P["head"],name="isolated-r5",status="queued").items()) and not j.get("runner_id")
def read(url):
    with urllib.request.urlopen(url,timeout=20) as response: return response.read(262144)
def valid(b): return hashlib.sha256(b).hexdigest()==P["digest"]
def put(path,data):
    if not path.exists():
        with path.open("xb") as f: f.write(data)
    check(path.read_bytes()==data,"LOCAL_CONFLICT")
TASK=r"""
$ErrorActionPreference='Stop'
$id=[Security.Principal.WindowsIdentity]::GetCurrent().Name
$name=$env:PBI_TASK
$prior=Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
$argsLine='-I "'+$env:PBI_ENTRY+'" check'
if($prior){
 if($prior.Actions.Count -ne 1 -or $prior.Actions[0].Execute -ne $env:PBI_PY -or $prior.Actions[0].Arguments -ne $argsLine -or $prior.Principal.UserId -ne $id -or $prior.Principal.RunLevel -ne 'Limited' -or $prior.Principal.LogonType -ne 'Interactive'){throw 'TASK_CONFLICT'}
}else{
 $a=New-ScheduledTaskAction -Execute $env:PBI_PY -Argument $argsLine
 $p=New-ScheduledTaskPrincipal -UserId $id -LogonType Interactive -RunLevel Limited
 $t=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes ([int]$env:PBI_MIN))
 $l=New-ScheduledTaskTrigger -AtLogOn -User $id
 $s=New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 60)
 Register-ScheduledTask -TaskName $name -TaskPath '\' -Action $a -Principal $p -Trigger @($l,$t) -Settings $s -Description 'Power BI #33 - R5 autorizada no Noteri' | Out-Null
}
Get-ScheduledTask -TaskName $name -TaskPath '\' | Select-Object TaskName,State
Start-ScheduledTask -TaskName $name -TaskPath '\'
"""
def main():
    check(platform.node().casefold()==P["host"].casefold() and os.name=="nt","NOTERI_REQUIRED")
    check(not os.getenv("GITHUB_ACTIONS") and not ctypes.windll.shell32.IsUserAnAdmin(),"LOCAL_STANDARD_ONLY")
    check(len(sys.argv)==2 and sys.argv[1] in ("install","check"),"install | check")
    root=Path(os.environ["LOCALAPPDATA"])/"PC24x7"/P["task"]
    root.mkdir(parents=True,exist_ok=True)
    guard=root/"guard.py"
    if sys.argv[1]=="install":
        b=read("https://raw.githubusercontent.com/{repo}/{revision}/scripts/noteri_r5_guard.py".format(**P))
        check(valid(b),"GUARD_MISMATCH")
        put(guard,b)
        entry=root/"interactive.py"
        put(entry,Path(__file__).read_bytes())
        env=dict(os.environ,PBI_ENTRY=str(entry),PBI_PY=sys.executable,PBI_TASK=P["task"],PBI_MIN=str(P["minutes"]))
        ps=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        subprocess.run([str(ps),"-NoProfile","-NonInteractive","-Command",TASK],env=env,check=True)
        return
    receipt=root/(str(P["job"])+".json")
    if receipt.exists(): return
    j=json.loads(read("https://api.github.com/repos/{repo}/actions/jobs/{job}".format(**P)))
    if not pending(j): return
    check(valid(guard.read_bytes()),"GUARD_MISMATCH")
    # Exclusive local claim. No automatic retry after an uncertain registration.
    with receipt.open("x") as f: json.dump({"job":P["job"],"state":"starting"},f)
    rc=subprocess.run([sys.executable,"-I",str(guard)],cwd=root).returncode
    after=json.loads(read("https://api.github.com/repos/{repo}/actions/jobs/{job}".format(**P)))
    with receipt.open("w") as f: json.dump({"job":P["job"],"exit":rc,"status":after.get("status"),"result":after.get("conclusion")},f)
    raise SystemExit(rc)
if __name__=="__main__": main()
