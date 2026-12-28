"""Lifetime-managed local model process; no requests leave the computer."""
from pathlib import Path
import atexit, ctypes, json, os, queue, subprocess, sys, tempfile, threading
import numpy as np
from PIL import Image
from model_manager import HERE, worker_info, model_path, require_model, file_identity

_lock = threading.RLock()
_proc = None
_key = None
_lines = None
_timer = None
_generation = 0

def _stop():
    global _proc, _key, _lines, _timer, _generation
    with _lock:
        _generation += 1
        if _timer: _timer.cancel(); _timer = None
        p = _proc
        _proc = _key = _lines = None
        if p is not None:
            try:
                if p.stdin: p.stdin.close()
                p.wait(timeout=2)
            except Exception:
                try: p.kill(); p.wait(timeout=5)
                except Exception: pass

def _idle(generation):
    with _lock:
        if generation == _generation: _stop()

atexit.register(_stop)

def _start():
    global _proc, _key, _lines
    py, _, root, models = worker_info("lama")
    worker = HERE / "workers" / "adaptive_worker.py"
    if not worker.is_file(): worker = Path(__file__).with_name("adaptive_worker.py")
    key = (str(py), str(worker), str(models))
    if _proc is not None and _proc.poll() is None and _key == key: return
    _stop()
    env = os.environ.copy()
    env.pop("PYTHONHOME", None); env.pop("PYTHONPATH", None)
    if root: env["PYTHONPATH"] = str(root / ".lamadeps")
    env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    dll = getattr(sys, "_MEIPASS", None)
    if dll and os.name == "nt":
        env["PATH"] = os.pathsep.join(x for x in env.get("PATH","").split(os.pathsep) if not x.casefold().startswith(str(dll).casefold()))
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        p = subprocess.Popen([str(py), "-B", str(worker)], cwd=str(worker.parent), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)|getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0))
    finally:
        if dll and os.name == "nt": ctypes.windll.kernel32.SetDllDirectoryW(str(dll))
    _proc, _key = p, key
    lines = queue.Queue(); _lines = lines
    def read():
        try:
            for line in p.stdout: lines.put(line)
        finally: lines.put(None)
    threading.Thread(target=read, daemon=True).start()

def _call(op, model, image, mask=None):
    global _timer, _generation
    with _lock:
        if _timer: _timer.cancel(); _timer = None
        _generation += 1
        try:
            _start()
            with tempfile.TemporaryDirectory(prefix="neon_adaptive_") as folder:
                d = Path(folder); im = d/"image.png"; out = d/"output.png"
                image.save(im)
                q = {"op":op,"model":str(model),"identity":file_identity(model),"image":str(im),"out":str(out)}
                if mask is not None:
                    mp = d/"mask.png"; Image.fromarray(mask).save(mp); q["mask"]=str(mp)
                _proc.stdin.write(json.dumps(q)+"\n"); _proc.stdin.flush()
                line = _lines.get(timeout=180)
                if line is None: raise RuntimeError("Локальная модель завершилась без результата")
                reply = json.loads(line)
                if not reply.get("ok"): raise RuntimeError(reply.get("error","Ошибка модели"))
                with Image.open(out) as rendered: result=rendered.convert("L" if op=="sam" else "RGB")
                if result.size != image.size: raise RuntimeError("Размер результата модели изменился")
                return np.array(result)
        except (queue.Empty, BrokenPipeError, OSError, ValueError):
            _stop(); raise RuntimeError("Локальный клинер недоступен или превысил время ожидания")
        finally:
            _timer = threading.Timer(20, _idle, args=(_generation,)); _timer.daemon=True; _timer.start()

def sam_mask(image):
    path = require_model("sam")
    return _call("sam", path, image)>127

def restore(image, mask, mode):
    path = require_model(mode)
    return _call("lama", path, Image.fromarray(image), mask)
