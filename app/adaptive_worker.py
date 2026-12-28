"""Offline persistent worker for 0.9.3. Commands originate only from the parent app."""
from pathlib import Path
import contextlib, json, os, sys
os.environ.setdefault('CUBLAS_WORKSPACE_CONFIG', ':4096:8')
import numpy as np
from PIL import Image
import torch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "adaptive_vendor"))
# PyInstaller deploys the vendor tree next to the worker in workers/.
torch.set_num_threads(2)
torch.backends.cudnn.benchmark=False
torch.backends.cudnn.deterministic=True
torch.use_deterministic_algorithms(True,warn_only=True)
sam = None
sam_path = None
lama = None
lama_key = None

def cuda_usable():
    # A CUDA-enabled runtime can report is_available with zero visible devices.
    try:return bool(torch.cuda.is_available() and torch.cuda.device_count()>0)
    except Exception:return False

def sam_mask(path, image, identity=None):
    global sam, sam_path
    if not cuda_usable() or not torch.cuda.is_bf16_supported():
        raise RuntimeError("SAM requires a CUDA GPU with BF16 support")
    if sam is None or sam_path != (path,identity):
        free, _ = torch.cuda.mem_get_info()
        if free < 7 * 1024**3:
            raise RuntimeError("SAM: less than 7 GiB free GPU memory")
        from safetensors.torch import load_file
        from types import SimpleNamespace
        from torch.utils import checkpoint
        from hi_sam.modeling.build import model_registry
        candidate = model_registry["vit_l"](args=SimpleNamespace(checkpoint=None, model_type="vit_l", attn_layers=1, prompt_len=12, hier_det=False))
        candidate.load_state_dict(load_file(str(path), device="cpu"), strict=True)
        sam = candidate.eval().to("cuda")
        sam_path = (path,identity)
    w, h = image.size
    scale = 1024 / max(w, h)
    size = tuple(max(1, round(v * scale)) for v in image.size)
    canvas = Image.new("RGB", (1024, 1024), (128, 128, 128))
    canvas.paste(image.resize(size, Image.Resampling.BILINEAR), (0, 0))
    x = torch.from_numpy(np.asarray(canvas, dtype=np.float32).copy()).permute(2, 0, 1).to("cuda")
    with torch.inference_mode(), torch.autocast(device_type="cuda", dtype=torch.bfloat16):
        out = sam([{"image": x.contiguous(), "original_size": (1024, 1024)}], multimask_output=False)
    m = out[4][0, 0, :size[1], :size[0]].byte().cpu().numpy() * 255
    return Image.fromarray(m).resize(image.size, Image.Resampling.NEAREST)

def inpaint(path, image, mask, identity=None):
    global lama, lama_key
    a = np.array(image)
    m = np.asarray(mask.convert("L")) > 0
    h, w = m.shape
    if a.shape[:2] != m.shape or h*w > 2000000 or max(h,w)>2048:
        raise ValueError("Invalid or oversized crop")
    device = "cpu"
    if cuda_usable():
        try:
            free, _ = torch.cuda.mem_get_info()
            if free >= 2 * 1024**3:device="cuda"
        except Exception:pass
    key = (path, device, identity)
    if lama_key != key:
        lama = None
        with Path(path).open("rb") as f:
            lama = torch.jit.load(f, map_location="cpu").eval().to(device)
        lama_key = key
    ph, pw = (-h)%8, (-w)%8
    im = np.pad(a, ((0,ph),(0,pw),(0,0)), mode="edge")
    mp = np.pad(m, ((0,ph),(0,pw)), mode="constant")
    x = torch.from_numpy(im.copy()).permute(2,0,1).unsqueeze(0).to(device, dtype=torch.float32)/255
    y = torch.from_numpy(mp.copy()).unsqueeze(0).unsqueeze(0).to(device, dtype=torch.float32)
    with torch.inference_mode():
        z = lama(x,y)
    v = (z[0,:,:h,:w].permute(1,2,0).clamp(0,1)*255).byte().cpu().numpy()
    a[m] = v[m]
    return Image.fromarray(a)

def main():
    for line in sys.stdin:
        try:
            q = json.loads(line)
            # Do not let third-party diagnostic prints enter the JSON protocol.
            with contextlib.redirect_stdout(sys.stderr):
                with Image.open(q["image"]) as f: im = f.convert("RGB")
                if q["op"] == "sam":
                    result = sam_mask(q["model"], im, q.get("identity"))
                elif q["op"] == "lama":
                    with Image.open(q["mask"]) as f: mask = f.convert("L")
                    result = inpaint(q["model"], im, mask, q.get("identity"))
                else:
                    raise ValueError("Unknown worker operation")
                result.save(q["out"])
            print(json.dumps({"ok": True}), flush=True)
        except Exception as e:
            print(json.dumps({"ok": False, "error": str(e)[:500]}), flush=True)

if __name__ == "__main__":
    main()
