from pathlib import Path
def edit(p,old,new):
 p=Path(p);s=p.read_text(encoding="utf-8-sig")
 if new in s:return
 assert old in s,(p,old[:120]);p.write_text(s.replace(old,new,1),encoding="utf-8")
edit("model_manager.py",'''def installed(key):
    item=CATALOG[key]
    try:
        files=all(model_path(f["path"]).is_file() and model_path(f["path"]).stat().st_size==f["bytes"] for f in item["files"])
        return files and (runtime_ready(item["runtime"]) or dev_root() is not None)
    except OSError:return False''','''def file_identity(path):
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
    return p''')
edit("model_manager.py",'items=[f for k in keys for f in CATALOG[k]["files"] if not (model_path(f["path"]).is_file() and model_path(f["path"]).stat().st_size==f["bytes"])]','items=[f for k in keys for f in CATALOG[k]["files"] if not verified_model_file(f)]')
edit("model_dialog.py",'ready=sum(mm.installed(k) for k in keys)\n        self.summary.setText(f"Модели: {human(n)}{extra}. Уже доступно: {ready}/{len(keys)}. "+("GPU CUDA" if self.kind=="cuda" else "CPU"))','statuses={k:mm.model_status(k) for k in keys};ready=sum(v=="ready" for v in statuses.values())\n        corrupt=[mm.CATALOG[k]["title"] for k,v in statuses.items() if v=="corrupt"]\n        self.summary.setText(f"Модели: {human(n)}{extra}. Уже доступно: {ready}/{len(keys)}. "+("GPU CUDA" if self.kind=="cuda" else "CPU")+("\\nПовреждены: "+", ".join(corrupt)+". Нажмите «Далее» для восстановления." if corrupt else ""))')
edit("adaptive_cleaner.py",'def _ctm_session(path):','def _ctm_session(path,identity):')
edit("adaptive_cleaner.py",'''    from model_manager import model_path
    p=model_path("comic-text-mask.onnx")
    if not p.is_file():raise RuntimeError("Comic Text Mask не установлен")''','''    from model_manager import require_model,file_identity
    p=require_model("ctm");identity=file_identity(p)''')
edit("adaptive_cleaner.py",'_ctm_session(str(p)).run','_ctm_session(str(p),identity).run')
edit("adaptive_cleaner.py",'s=p.stat();paths.append((str(p),s.st_size,s.st_mtime_ns))','s=p.stat();paths.append((str(p),s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_ino))')
# CTD must not silently reuse the already loaded weight after a data change.
edit("ctd_adapter.py",'from model_manager import model_path','from model_manager import model_path,require_model,file_identity')
edit("ctd_adapter.py","_SESSION=None\n\ndef _session():\n    global _SESSION\n    if _SESSION is None:\n        import onnxruntime as ort\n        model=model_path('comictextdetector.pt.onnx')\n        if not model.is_file():raise RuntimeError('Comic Text Detector not installed')","_SESSION=None\n_SESSION_KEY=None\n\n\ndef _session():\n    global _SESSION,_SESSION_KEY\n    model=require_model('ctd');key=file_identity(model)\n    if _SESSION is None or _SESSION_KEY!=key:\n        _SESSION=None;_SESSION_KEY=None\n        import onnxruntime as ort")
edit("ctd_adapter.py","_SESSION=ort.InferenceSession(str(model),sess_options=opts,providers=['CPUExecutionProvider'])","_SESSION=ort.InferenceSession(str(model),sess_options=opts,providers=['CPUExecutionProvider']);_SESSION_KEY=key")
# Ensure local workers fail before using a damaged file.
edit("adaptive_bridge.py",'from model_manager import HERE, worker_info, model_path','from model_manager import HERE, worker_info, model_path, require_model, file_identity')
edit("adaptive_bridge.py",'                q = {"op":op,"model":str(model),"image":str(im),"out":str(out)}','                q = {"op":op,"model":str(model),"identity":file_identity(model),"image":str(im),"out":str(out)}')
edit("adaptive_bridge.py",'''    path = model_path("koharu-text-sam-ts-l.safetensors")
    if not path.is_file(): raise RuntimeError("SAM не установлен")''','''    path = require_model("sam")''')
edit("adaptive_bridge.py",'''    path = model_path({"anime_lama":"anime-manga-big-lama.pt","lama":"big-lama.pt"}[mode])
    if not path.is_file(): raise RuntimeError("LaMa не установлена")''','''    path = require_model(mode)''')
edit("adaptive_worker.py",'def sam_mask(path, image):','''def cuda_usable():
    # A CUDA-enabled runtime can report is_available with zero visible devices.
    try:return bool(torch.cuda.is_available() and torch.cuda.device_count()>0)
    except Exception:return False

def sam_mask(path, image, identity=None):''')
edit("adaptive_worker.py",'if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():','if not cuda_usable() or not torch.cuda.is_bf16_supported():')
edit("adaptive_worker.py",'if sam is None or sam_path != path:','if sam is None or sam_path != (path,identity):')
edit("adaptive_worker.py",'sam_path = path','sam_path = (path,identity)')
edit("adaptive_worker.py",'def inpaint(path, image, mask):','def inpaint(path, image, mask, identity=None):')
edit("adaptive_worker.py",'''    if torch.cuda.is_available():
        free, _ = torch.cuda.mem_get_info()
        if free >= 2 * 1024**3:
            device = "cuda"
    key = (path, device)''','''    if cuda_usable():
        try:
            free, _ = torch.cuda.mem_get_info()
            if free >= 2 * 1024**3:device="cuda"
        except Exception:pass
    key = (path, device, identity)''')
edit("adaptive_worker.py",'result = sam_mask(q["model"], im)','result = sam_mask(q["model"], im, q.get("identity"))')
edit("adaptive_worker.py",'result = inpaint(q["model"], im, mask)','result = inpaint(q["model"], im, mask, q.get("identity"))')
edit("lama_worker.py","    device=torch.device('cuda:0' if torch.cuda.is_available() else 'cpu')","    try:use_cuda=bool(torch.cuda.is_available() and torch.cuda.device_count()>0)\n    except Exception:use_cuda=False\n    device=torch.device('cuda:0' if use_cuda else 'cpu')")
edit("lama_worker.py","    print(torch.cuda.get_device_name(0) if device.type=='cuda' else 'CPU', flush=True)","    try:name=torch.cuda.get_device_name(0) if device.type=='cuda' else 'CPU'\n    except Exception:name=str(device)\n    print(name,flush=True)")
edit("lama_bridge.py","from model_manager import worker_info,model_path","from model_manager import worker_info,model_path,require_model")
edit("lama_bridge.py","    model=model_path(MODEL_FILES[mode])","    model=require_model(mode)")
print("P2 model integrity, session invalidation, consistent device selection")
