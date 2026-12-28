"""Independent Neon Type updater; runs after the editor closes."""
from __future__ import annotations
import ctypes as c,json,os,shutil,subprocess,sys,tempfile,time,uuid
from pathlib import Path
from ctypes import wintypes as w
from update_core import verify,sha

def wait_parent(pid,seconds=60):
    k=c.WinDLL("kernel32",use_last_error=True)
    k.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];k.OpenProcess.restype=w.HANDLE
    k.WaitForSingleObject.argtypes=[w.HANDLE,w.DWORD];k.WaitForSingleObject.restype=w.DWORD
    k.CloseHandle.argtypes=[w.HANDLE]
    h=k.OpenProcess(0x00100000,False,int(pid))
    if not h:
        if c.get_last_error()==87:return
        raise RuntimeError("Cannot wait for editor")
    try:
        if k.WaitForSingleObject(h,seconds*1000)!=0:raise RuntimeError("Editor did not close")
    finally:k.CloseHandle(h)

def app_parts(root):
    root=Path(root).resolve()
    exe=root/"NeonType.exe";internal=root/"_internal"
    if not exe.is_file() or not internal.is_dir() or exe.is_symlink() or internal.is_symlink():raise RuntimeError("Invalid app directory")
    # Only managed application files are copied, not models, projects or settings.
    parts=[exe,internal]
    for f in root.glob("unins*.exe"): 
        if f.is_file() and not f.is_symlink():parts.append(f)
    for f in root.glob("unins*.dat"):
        if f.is_file() and not f.is_symlink():parts.append(f)
    return parts

def backup_app(root,backups,current):
    root=Path(root).resolve();backups=Path(backups).resolve();backups.mkdir(parents=True,exist_ok=True)
    parts=app_parts(root)
    size=sum(f.stat().st_size for p in parts for f in ([p] if p.is_file() else p.rglob("*")) if f.is_file())
    if shutil.disk_usage(backups).free<size+256*1024**2:raise RuntimeError("Not enough space for backup")
    b=backups/("backup-"+current+"-"+uuid.uuid4().hex)
    b.mkdir()
    for p in parts:
        if p.is_dir():shutil.copytree(p,b/p.name)
        else:shutil.copy2(p,b/p.name)
    (b/"neon-backup.json").write_text(json.dumps({"version":current,"created":time.time(),"parts":[p.name for p in parts]}),encoding="utf-8")
    return b

def restore_app(root,b):
    root=Path(root).resolve();b=Path(b).resolve()
    meta=json.loads((b/"neon-backup.json").read_text(encoding="utf-8"))
    quarantine=root/(".neon-failed-"+uuid.uuid4().hex);quarantine.mkdir()
    for name in meta["parts"]:
        if name not in ("NeonType.exe","_internal") and not (name.startswith("unins") and name.endswith((".exe",".dat")) and Path(name).name==name):raise ValueError("Invalid backup entry")
        src=b/name;dst=root/name
        if not src.exists():raise RuntimeError("Backup file missing")
        if dst.exists():os.replace(dst,quarantine/name)
        if src.is_dir():shutil.copytree(src,dst)
        else:shutil.copy2(src,dst)
    return quarantine

def stage_existing(root):
    root=Path(root).resolve()
    stage=root/(".neon-update-stage-"+uuid.uuid4().hex)
    stage.mkdir()
    # The backup has already been created. Moving only owned binaries prevents
    # an in-place installer from leaving removed DLLs from the previous release.
    for name in ("NeonType.exe","_internal"):
        if (root/name).exists():os.replace(root/name,stage/name)
    return stage

def discard_stage(root,stage):
    if stage is None:return
    root=Path(root).resolve();stage=Path(stage).resolve()
    if stage.parent!=root or not stage.name.startswith(".neon-update-stage-"):raise ValueError("Invalid stage directory")
    shutil.rmtree(stage)

def smoke(root,new_version):
    root=Path(root);v=(root/"_internal"/"release_version.txt").read_text(encoding="utf-8").strip()
    if v!=new_version:raise RuntimeError("Installed wrong release version")
    with tempfile.TemporaryDirectory(prefix="neon-update-check-") as d:
        env=os.environ.copy();env.update(QT_QPA_PLATFORM="offscreen",LOCALAPPDATA=d,APPDATA=d,PYINSTALLER_RESET_ENVIRONMENT="1")
        env.pop("PYTHONPATH",None)
        r=subprocess.run([str(root/"NeonType.exe"),"--smoke-test"],cwd=d,env=env,timeout=60,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if r.returncode:raise RuntimeError("Installer smoke test failed")

def event(stage,status,error=""):
    try:
        root=Path(os.environ["LOCALAPPDATA"])/"Neon Type 0.1.0 Open Beta"/"diagnostics";root.mkdir(parents=True,exist_ok=True)
        p=root/"updates.jsonl"
        if p.exists() and p.stat().st_size>512*1024:os.replace(p,root/"updates.jsonl.1")
        with p.open("a",encoding="utf-8") as f:f.write(json.dumps({"time":time.time(),"stage":stage,"status":status,"error":error})+"\n")
    except OSError:pass

def launch(root):
    env=os.environ.copy();env["PYINSTALLER_RESET_ENVIRONMENT"]="1"
    subprocess.Popen([str(root/"NeonType.exe")],cwd=str(root),env=env)

def run(job):
    app=Path(job["app"]).resolve();backups=Path(job["backups"]).resolve()
    manifest=verify(job["manifest"],job["current"])
    if manifest is None:raise RuntimeError("No newer release")
    installer=Path(job["installer"]).resolve()
    # Do not let a signed manifest invoke other commands or an arbitrary local binary.
    if not installer.is_file() or installer.suffix.lower()!=".exe" or installer.stat().st_size!=manifest["size"] or sha(installer)!=manifest["sha256"]:raise RuntimeError("Installer verification failed")
    c.windll.kernel32.SetDllDirectoryW(None)
    wait_parent(job["pid"])
    b=None;stage=None
    try:
        b=backup_app(app,backups,job["current"]);event("backup","ok")
        stage=stage_existing(app)
        r=subprocess.run([str(installer),"/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/SP-","/DIR="+str(app)],cwd=str(installer.parent),timeout=1200)
        if r.returncode:raise RuntimeError("Setup failed")
        smoke(app,manifest["version"]);event("update","ok")
    except Exception as e:
        event("update","error",type(e).__name__)
        if b:
            try:
                restore_app(app,b);smoke(app,job["current"]);event("rollback","ok")
                if stage:discard_stage(app,stage)
            except Exception as re:event("rollback","error",type(re).__name__);raise
        launch(app);return 1
    if stage:
        try:discard_stage(app,stage)
        except OSError:event("stage_cleanup","error","OSError")
    # Retain exactly one confirmed backup; never touch arbitrary data or unmarked paths.
    for old in backups.glob("backup-*"):
        if old.resolve()==b.resolve() or not (old/"neon-backup.json").is_file() or not old.resolve().is_relative_to(backups):continue
        try:shutil.rmtree(old)
        except OSError:pass
    launch(app);return 0

def main():
    job=Path(sys.argv[1]).resolve();d=json.loads(job.read_text(encoding="utf-8"))
    try:return run(d)
    except Exception as e:
        event("update_helper","error",type(e).__name__)
        try:c.windll.user32.MessageBoxW(None,"Обновить Neon Type не удалось. Рабочая версия и резервная копия сохранены, если они были созданы. Подробности в локальном журнале.","Neon Type",0x10)
        except Exception:pass
        return 2
if __name__=="__main__":raise SystemExit(main())

