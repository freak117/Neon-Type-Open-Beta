"""Model catalog, local storage, hardware recommendation and resumable installer."""
from __future__ import annotations
import ctypes, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.request, zipfile
from pathlib import Path
from threading import Event
from functools import lru_cache

APP_ROOT=Path(os.environ.get("LOCALAPPDATA",str(Path.home())))/"Neon Type 0.1.0 Open Beta"
CONFIG=APP_ROOT/"models.json"
HERE=Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parent))
CATALOG=json.loads((HERE/"model_catalog.json").read_text(encoding="utf-8"))
RUNTIME_CATALOG=json.loads((HERE/"runtime_catalog.json").read_text(encoding="utf-8"))
PROFILES={
    "lite":("rapid","ctd","rt_detr","ctm"),
    "standard":("rapid","ctd","rt_detr","lama","anime_lama","ctm"),
    "pro":("rapid","ctd","rt_detr","lama","anime_lama","hayai","ctm","sam"),
    "ultra":("rapid","ctd","rt_detr","lama","anime_lama","hayai","paddle","ctm","sam"),
}
PROFILE_NAMES={"lite":"Лёгкий","standard":"Средний","pro":"Продвинутый","ultra":"Максимальный"}

def log(stage,**fields):
    try:
        import chapter_tools
        chapter_tools.event(stage,**fields)
    except Exception:pass

def settings():
    try:
        d=json.loads(CONFIG.read_text(encoding="utf-8"))
        return d if isinstance(d,dict) else {}
    except (OSError,ValueError):return {}

def save_settings(**kw):
    d=settings();d.update(kw);APP_ROOT.mkdir(parents=True,exist_ok=True)
    t=CONFIG.with_suffix(".tmp");t.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding="utf-8");t.replace(CONFIG)

@lru_cache(maxsize=8)
def installation_data(exe):
    root=Path(exe).resolve().parent/"Data"
    try:
        root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryFile(dir=root):pass
        return root
    except OSError:return APP_ROOT/"data"

def default_storage_root():
    if getattr(sys,"frozen",False):return installation_data(str(sys.executable))
    return APP_ROOT/"data"

def legacy_storage_missing(config=None):
    """0.9.0 wrote its auto-selected external path as if manually chosen.
    Keep existing overrides, but never recreate an explicitly removed old default.
    """
    d=settings() if config is None else config
    raw=d.get("storage")
    if not raw:return False
    old=Path(raw)
    if old.exists():return False
    return old==APP_ROOT/"data" or (old.name.casefold()=="neon type data" and old.parent==Path(old.anchor))

def storage_root():
    d=settings()
    if d.get("storage_mode")=="default":return default_storage_root()
    if d.get("storage") and not legacy_storage_missing(d):return Path(d["storage"])
    return default_storage_root()

def needs_initial_setup():
    d=settings()
    if not d.get("configured") or legacy_storage_missing(d):return True
    # A default path can differ when the editor was newly installed elsewhere.
    # A deliberate Skip leaves no selected profile, so don't reopen every time.
    return bool(d.get("storage_mode")=="default" and d.get("selected") and not installed("rapid"))

def defer_setup():
    d=settings()
    if legacy_storage_missing(d) or (d.get("storage_mode")=="default" and d.get("selected") and not installed("rapid")):
        save_settings(configured=True,storage=str(default_storage_root()),storage_mode="default",selected=[])
    else:save_settings(configured=True)


def managed_models():return storage_root()/"models"

def dev_root():
    # Only source runs may discover the development tree. A frozen app never climbs
    # to another installation to silently borrow models or a Python executable.
    if getattr(sys,"frozen",False):return None
    for p in (Path(__file__).resolve().parent,*Path(__file__).resolve().parents):
        worker_here=(p/"lama_worker.py").is_file() or (p==HERE.parent and (HERE/"lama_worker.py").is_file())
        if worker_here and (p/"models"/"python_path.txt").is_file():return p
    explicit=os.environ.get("NEON_DEV_ROOT")
    if explicit:
        p=Path(explicit)
        if (p/"models"/"python_path.txt").is_file():return p
    return None

def model_path(rel):
    p=managed_models()/rel
    if p.is_file():return p
    d=dev_root()
    if d:
        q=(d/".ocrdeps"/"rapidocr"/"models"/Path(rel).name) if rel.startswith("rapidocr/") else d/"models"/rel
        if q.is_file():return q
    return p

def hardware():
    ram=0
    try:
        class M(ctypes.Structure):
            _fields_=[("length",ctypes.c_ulong),("load",ctypes.c_ulong),("total",ctypes.c_ulonglong),("avail",ctypes.c_ulonglong),("totalpage",ctypes.c_ulonglong),("availpage",ctypes.c_ulonglong),("totalvirt",ctypes.c_ulonglong),("availvirt",ctypes.c_ulonglong),("ext",ctypes.c_ulonglong)]
        m=M();m.length=ctypes.sizeof(M)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):ram=round(m.total/2**30,1)
    except Exception:pass
    gpus=[]
    try:
        p=subprocess.run(["nvidia-smi","--query-gpu=index,name,memory.total,memory.free,driver_version,compute_cap","--format=csv,noheader,nounits"],capture_output=True,encoding="utf-8",errors="replace",timeout=4,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        for line in p.stdout.splitlines():
            v=[x.strip() for x in line.split(",")]
            if len(v)!=6:continue
            i,name,total,free,driver,cap=v
            # cu128 wheels are conservative: NVIDIA Turing or newer, suitable driver.
            usable=float(cap)>=7.5 and int(driver.split(".")[0])>=570
            gpus.append({"index":int(i),"name":name,"vram":int(total),"free":int(free),"driver":driver,"cuda":usable})
    except (OSError,ValueError,subprocess.SubprocessError):pass
    gpu=max((g for g in gpus if g["cuda"]),key=lambda g:g["vram"],default=None)
    return {"ram":ram,"cpus":os.cpu_count() or 1,"gpu":gpu,"gpus":gpus}

def recommended(hw):
    g=hw.get("gpu") or {}
    v=g.get("vram",0) if g.get("cuda") else 0
    ram=hw.get("ram",0)
    if v>=23000 and ram>=24:return "ultra"
    if v>=11000 and ram>=16:return "pro"
    if v>=5500 and ram>=12:return "standard"
    return "lite"

def runtime_kind(hw=None):
    v=(hw or hardware()).get("gpu")
    return "cuda" if v and v.get("cuda") else "cpu"

def runtime_path(kind=None):
    return storage_root()/("runtime-"+(kind or settings().get("runtime","cpu")))

def runtime_ready(need,kind=None):
    if need=="builtin":return True
    p=runtime_path(kind)
    try:
        d=json.loads((p/"ready.json").read_text(encoding="utf-8"))
        return (p/"python.exe").is_file() and need in d.get("features",[])
    except (OSError,ValueError):return False

def preferred_ocr():
    return next((k for k in ("paddle","hayai","rapid") if installed(k)),"rapid")

def file_identity(path):
    p=Path(path).resolve();s=p.stat()
    return (str(p),s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_ino)

@lru_cache(maxsize=256)
def _verified_identity(identity,expected):
    return sha(identity[0]).lower()==expected.lower()

def verified_model_file(item,path=None):
    """Check a local weight even after installation; cache by filesystem identity."""
    try:
        ident=file_identity(path or model_path(item["path"]))
        return ident[1]==item["bytes"] and _verified_identity(ident,item["sha256"])
    except (OSError,ValueError):return False

def model_status(key):
    item=CATALOG[key]
    paths=[model_path(f["path"]) for f in item["files"]]
    if any(not p.is_file() for p in paths):return "missing"
    if not all(verified_model_file(f,p) for f,p in zip(item["files"],paths)):return "corrupt"
    if not (runtime_ready(item["runtime"]) or dev_root() is not None):return "runtime"
    return "ready"

def installed(key):return model_status(key)=="ready"

def require_model(key,index=0):
    item=CATALOG[key]["files"][index];p=model_path(item["path"])
    if not p.is_file():raise RuntimeError(CATALOG[key]["title"]+" не установлен(а). Откройте «Модели».")
    if not verified_model_file(item,p):
        raise RuntimeError(CATALOG[key]["title"]+": файл повреждён; восстановите через «Модели».")
    return p

def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()

class Cancelled(RuntimeError):pass

def validate_target(root,rel):
    dest=(Path(root)/rel).resolve()
    if not dest.is_relative_to(Path(root).resolve()):raise ValueError("Invalid catalog path")
    return dest

def fetch(url,dest,size,digest,cancel,progress=lambda n:None,opener=urllib.request.urlopen):
    """Streaming atomic download; resume only when the server confirms the range."""
    if not url.startswith("https://"):raise ValueError("Only HTTPS is supported")
    dest=Path(dest);dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists() and dest.stat().st_size==size and sha(dest)==digest:
        progress(size);return
    part=dest.with_name(dest.name+".part")
    n=part.stat().st_size if part.exists() else 0
    if n>size:part.unlink();n=0
    if n<size:
        if cancel.is_set():raise Cancelled()
        request=urllib.request.Request(url,headers={"User-Agent":"NeonType/0.9","Accept-Encoding":"identity",**({"Range":f"bytes={n}-"} if n else {})})
        with opener(request,timeout=45) as r:
            if not r.geturl().startswith("https://"):raise RuntimeError("Unsafe redirect")
            if n and (getattr(r,"status",200)!=206 or not r.headers.get("Content-Range","").startswith(f"bytes {n}-")):n=0
            with part.open("ab" if n else "wb") as w:
                while True:
                    if cancel.is_set():raise Cancelled()
                    b=r.read(1024*256)
                    if not b:break
                    n+=len(b)
                    if n>size:raise RuntimeError("Unexpected download size")
                    w.write(b);progress(n)
    if n!=size or sha(part)!=digest:
        part.unlink(missing_ok=True)
        raise RuntimeError("Downloaded file failed integrity check")
    os.replace(part,dest);progress(size)

def safe_extract(z,root):
    for entry in z.infolist():
        validate_target(root,entry.filename)
        if entry.external_attr>>16 & 0o170000 == 0o120000:raise ValueError("Unexpected symlink")
    z.extractall(root)

def fetch_metadata(url):
    with urllib.request.urlopen(url,timeout=25) as r:
        return json.load(r)

def run_worker_process(args,cancel,info):
    env=os.environ.copy()
    for k in ("PYTHONHOME","PYTHONPATH","PIP_TARGET","PIP_INDEX_URL","PIP_EXTRA_INDEX_URL"):env.pop(k,None)
    temp=storage_root()/"runtime-temp";temp.mkdir(parents=True,exist_ok=True)
    env.update(PYTHONUTF8="1",PYTHONDONTWRITEBYTECODE="1",PIP_NO_INPUT="1",PIP_DISABLE_PIP_VERSION_CHECK="1",PIP_NO_CACHE_DIR="1",TEMP=str(temp),TMP=str(temp))
    if getattr(sys,"frozen",False):
        dll=getattr(sys,"_MEIPASS",None)
        if dll:
            env["PATH"]=os.pathsep.join(x for x in env.get("PATH","").split(os.pathsep) if not x.casefold().startswith(str(dll).casefold()))
    # Keep lengthy pip work off the GUI thread; do not retain network URLs or output.
    with tempfile.TemporaryFile() as output:
        dll=getattr(sys,"_MEIPASS",None)
        if dll and os.name=="nt":ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            p=subprocess.Popen([str(x) for x in args],env=env,stdout=output,stderr=output,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)|getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0))
        finally:
            if dll and os.name=="nt":ctypes.windll.kernel32.SetDllDirectoryW(str(dll))
        while p.poll() is None:
            if cancel.wait(.25):
                p.terminate()
                try:p.wait(5)
                except subprocess.TimeoutExpired:p.kill();p.wait()
                raise Cancelled()
        if p.returncode:
            if os.environ.get("NEON_BUILD_TEST_LOG"):
                output.seek(0);Path(os.environ["NEON_BUILD_TEST_LOG"]).write_bytes(output.read())
            raise RuntimeError(info+" (код "+str(p.returncode)+")")

def make_runtime(kind,needs,cancel,status):
    if not needs or all(runtime_ready(x,kind) for x in needs):return
    p=runtime_path(kind);p.mkdir(parents=True,exist_ok=True)
    py=p/"python.exe"
    if not py.is_file():
        status("Подготовка локальной среды Python")
        # The official CPython archive is pinned for reproducible Windows x64 setup.
        item=RUNTIME_CATALOG["python"];archive=p/item["path"]
        fetch(item["url"],archive,item["bytes"],item["sha256"],cancel)
        with zipfile.ZipFile(archive) as z:safe_extract(z,p)
        archive.unlink()
        (p/"python313._pth").write_text("python313.zip\n.\nsite-packages\nimport site\n",encoding="ascii")
    site=p/"site-packages";site.mkdir(exist_ok=True)
    if not (site/"pip"/"__init__.py").is_file():
        status("Подготовка установщика библиотек")
        j=fetch_metadata("https://pypi.org/pypi/pip/25.3/json")
        wheel=next(x for x in j["urls"] if x["filename"].endswith("py3-none-any.whl"))
        f=p/wheel["filename"];fetch(wheel["url"],f,wheel["size"],wheel["digests"]["sha256"],cancel)
        with zipfile.ZipFile(f) as z:safe_extract(z,site)
        f.unlink()
    base=[py,"-m","pip","install","--only-binary=:all:","--no-warn-script-location","--no-cache-dir","--upgrade","--target",site]
    packages=["numpy","Pillow","filelock","typing-extensions","setuptools","sympy==1.14.0","networkx","jinja2","fsspec"]
    features=["torch"]
    if "ocr" in needs or runtime_ready("ocr",kind):
        packages += ["transformers==5.25.0","onnxruntime","sentencepiece","safetensors","protobuf","jaconv","loguru"]
        features.append("ocr")
    if "sam" in needs or runtime_ready("sam",kind):
        packages += ["safetensors==0.8.0"]
        features.append("sam")
    status("Установка общих библиотек")
    common_probe="import numpy,PIL,filelock,sympy,networkx,jinja2,fsspec"
    if "ocr" in features:common_probe+=";import transformers,onnxruntime,sentencepiece,safetensors,google.protobuf,jaconv,loguru"
    if "sam" in features:common_probe+=";import safetensors"
    try:run_worker_process([py,"-c",common_probe],cancel,"Проверка общих библиотек")
    except Cancelled:raise
    except Exception:run_worker_process([*base,"--index-url","https://pypi.org/simple",*packages],cancel,"Общие библиотеки")
    torch_ok=runtime_ready("torch",kind)
    if not torch_ok:
        try:
            run_worker_process([py,"-c","import torch,torchvision;"+("assert torch.cuda.is_available()" if kind=="cuda" else "assert not torch.version.cuda")],cancel,"Проверка существующего PyTorch")
            torch_ok=True
        except Cancelled:raise
        except Exception:pass
    if not torch_ok:
        status("Загрузка PyTorch и CUDA — может занять несколько минут" if kind=="cuda" else "Загрузка PyTorch для CPU")
        wheels=p/"wheels";wheels.mkdir(exist_ok=True);paths=[];last=[0]
        for item in RUNTIME_CATALOG[kind]:
            dest=wheels/item["path"]
            def report(n):
                if time.monotonic()-last[0]>1 or n==item["bytes"]:
                    last[0]=time.monotonic();status("Загрузка PyTorch: "+str(int(100*n/item["bytes"]))+"%")
            fetch(item["url"],dest,item["bytes"],item["sha256"],cancel,report)
            paths.append(dest)
        status("Распаковка и установка PyTorch")
        run_worker_process([*base,"--no-index","--no-deps",*paths],cancel,"PyTorch")
        for wheel in paths:wheel.unlink(missing_ok=True)
    if "ocr" in features:
        try:run_worker_process([py,"-c","import hayai_ocr"],cancel,"Проверка Hayai")
        except Cancelled:raise
        except Exception:run_worker_process([*base,"--index-url","https://pypi.org/simple","--no-deps","hayai-ocr==2.4.0"],cancel,"Hayai OCR")
    status("Проверка среды")
    code="import torch,numpy,PIL;"+("assert torch.cuda.is_available(); " if kind=="cuda" else "")+("import transformers,hayai_ocr,onnxruntime;" if "ocr" in features else "")
    if "sam" in features:code+=";import safetensors"
    run_worker_process([py,"-c",code],cancel,"Проверка среды")
    tmp=p/"ready.tmp";tmp.write_text(json.dumps({"features":features,"kind":kind}),encoding="utf-8");tmp.replace(p/"ready.json")

def estimated_bytes(keys,kind):
    items=[f for k in keys for f in CATALOG[k]["files"] if not verified_model_file(f)]
    size=sum(f["bytes"] for f in items)
    needs={CATALOG[k]["runtime"] for k in keys}-{"builtin"}
    if needs and not all(runtime_ready(n,kind) for n in needs):
        size+=(12 if kind=="cuda" else 5)*2**30  # conservative disk reservation, not exact transfer
    return size

def install(keys,root,kind,cancel,progress,status):
    keys=list(dict.fromkeys(["rapid",*keys]))
    if not keys or any(k not in CATALOG for k in keys):raise ValueError("Выберите модели")
    if kind not in ("cpu","cuda"):raise ValueError("Invalid runtime")
    root=Path(root).expanduser().resolve();root.mkdir(parents=True,exist_ok=True)
    # Reserve disk space before downloading. All assets live under selected storage.
    previous=settings();previous.setdefault("storage_mode",None)
    mode="default" if root==default_storage_root().resolve() else "custom"
    save_settings(storage=str(root),storage_mode=mode,runtime=kind)
    if shutil.disk_usage(root).free<estimated_bytes(keys,kind):
        if previous.get("configured") and previous.get("selected"):save_settings(**previous)
        raise RuntimeError("Недостаточно места на выбранном диске")
    fs=[(k,f) for k in keys for f in CATALOG[k]["files"]];total=sum(f["bytes"] for _,f in fs)
    done=0
    log("model_install",status="started",count=len(keys),operation=kind)
    try:
        for k,f in fs:
            status("Загрузка: "+CATALOG[k]["title"])
            target=validate_target(root/"models",f["path"])
            fetch(f["url"],target,f["bytes"],f["sha256"],cancel,lambda n:progress(done+n,total))
            done+=f["bytes"];log("model_file",model=k,status="ok",count=f["bytes"])
        needs={CATALOG[k]["runtime"] for k in keys}-{"builtin"}
        if needs:make_runtime(kind,needs,cancel,status)
        if cancel.is_set():raise Cancelled()
        save_settings(configured=True,selected=keys,runtime=kind,storage=str(root),storage_mode=mode)
        log("model_install",status="ok",count=len(keys),operation=kind)
    except Exception as e:
        log("model_install",status="cancelled" if isinstance(e,Cancelled) else "error",error=type(e).__name__)
        if previous.get("configured") and previous.get("selected"):save_settings(**previous)
        raise

def worker_info(kind):
    rt=runtime_path()
    if runtime_ready("torch" if kind=="lama" else "ocr"):
        worker=HERE/"workers"/("lama_worker.py" if kind=="lama" else "ai_worker.py")
        if not worker.is_file():worker=Path(__file__).with_name("lama_worker.py" if kind=="lama" else "ai_worker.py")
        return rt/"python.exe",worker,None,managed_models()
    d=dev_root()
    if d:
        py=Path((d/"models"/"python_path.txt").read_text(encoding="utf-8").strip())
        name="lama_worker.py" if kind=="lama" else "ai_worker.py"
        worker=d/name
        if d==HERE.parent and not worker.is_file():worker=HERE/name
        return py,worker,d,d/"models"
    raise RuntimeError("Модель или среда не установлена. Откройте «Модели».")

