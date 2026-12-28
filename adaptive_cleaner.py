"""Adaptive cleaner beta: exact compositing, bounded masks and explicit refusal.
No oracle, user translations, network or ground-truth images are used by inference.
"""
from functools import lru_cache
from pathlib import Path
import numpy as np
import cv2
from PIL import Image

def dil(m,n=1):
    return cv2.dilate(m.astype("uint8"),cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*n+1,2*n+1)))>0

@lru_cache(maxsize=2)
def _ctm_session(path,identity):
    import onnxruntime as ort
    opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
    return ort.InferenceSession(path,sess_options=opts,providers=["CPUExecutionProvider"])

def ctm_mask(crop):
    from model_manager import require_model,file_identity
    p=require_model("ctm");identity=file_identity(p)
    a=np.asarray(crop.convert("RGB"));h,w=a.shape[:2];s=384/max(w,h)
    nw,nh=max(1,round(w*s)),max(1,round(h*s))
    x=np.zeros((384,384,3),np.uint8)
    x[:nh,:nw]=cv2.resize(a,(nw,nh),interpolation=cv2.INTER_LINEAR)
    v=_ctm_session(str(p),identity).run(None,{"image":np.ascontiguousarray(x.transpose(2,0,1)[None])})[0][0,0]
    return cv2.resize(v[:nh,:nw],(w,h),interpolation=cv2.INTER_LINEAR)>.5

def model_signature():
    from model_manager import model_path,settings
    paths=[]
    for n in ("comictextdetector.pt.onnx","comic-text-mask.onnx","koharu-text-sam-ts-l.safetensors","anime-manga-big-lama.pt","big-lama.pt"):
        p=model_path(n)
        try: s=p.stat();paths.append((str(p),s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_ino))
        except OSError: paths.append((str(p),0,0))
    return (settings().get("runtime"),tuple(paths))

def _consensus(peers,roi,protect):
    for i,p in enumerate(peers):
        for q in peers[i+1:]:
            p1=p&roi&~protect;q1=q&roi&~protect
            n=min(p1.sum(),q1.sum())
            if n>=12 and (p1&q1).sum()/n>=.25:return True
    return False

def _safe(raw,roi,protect,peers):
    m=raw&roi&~protect;conflict=int((raw&protect).sum())
    if (roi&protect).sum()>.40*max(1,roi.sum()) or conflict>max(12,.10*raw.sum()):return None,"overlap"
    if m.sum()<16:return None,"empty"
    if m.sum()>.60*max(1,(roi&~protect).sum()):return None,"wide"
    if not _consensus(peers,roi,protect):return None,"consensus"
    return m,"ok"

def _plane(a,roi,protect,seed):
    h,w=a.shape[:2];yy,xx=np.mgrid[:h,:w]
    X=np.stack([np.ones((h,w)),xx/max(w,1),yy/max(h,1)],-1)
    sel=(dil(roi,16)&~roi&~protect)&~dil(seed,4)
    if sel.sum()<200:sel=roi&~dil(seed,6)&~protect
    if sel.sum()<200:return None
    stride=max(1,int(sel.sum())//20000);Xs=X[sel][::stride];ys=a[sel][::stride].astype(float)
    keep=np.ones(len(ys),bool)
    for _ in range(3):
        if keep.sum()<100:return None
        coef=np.linalg.lstsq(Xs[keep],ys[keep],rcond=None)[0]
        res=np.max(np.abs(ys-Xs@coef),axis=1);keep=res<=max(2.5,np.percentile(res,80))
    if np.percentile(res,95)>3.5:return None
    bg=np.rint(np.clip(X@coef,0,255)).astype("uint8")
    dif=np.max(np.abs(a.astype("int16")-bg.astype("int16")),axis=2)
    if not (roi&~protect).any() or (dif[roi&~protect]>5).mean()>.55:return None
    raw=(dif>4)&roi
    # Guard against extrapolating the wrong plane into a framed textbox: reject
    # long border-connected deviation and excessive disagreement away from text.
    if raw.sum()>0 and (raw&~dil(seed,8)).sum()>.27*raw.sum():return None
    return bg,raw

def _flat(crop):
    from editor_core import assess_background,_flat_color_mask
    a=np.asarray(crop);bg,_=assess_background(crop)
    m=_flat_color_mask(a,bg)
    if m is None:return None
    m=m>0
    if m.sum()<16 or m.mean()>.55:return None
    _,_,stats,_=cv2.connectedComponentsWithStats(m.astype("uint8"),8)
    h,w=m.shape
    if any(v[4]>.18*w*h or v[2]>.85*w or v[3]>.85*h for v in stats[1:]):return None
    return np.broadcast_to(np.array(bg,dtype=np.uint8),a.shape).copy(),m

def _source_context(crop,context,protection):
    w,h=crop.size
    if context is None: full=crop; x=y=0
    else: full,(x,y)=context
    a=np.array(full.convert("RGB"))
    if x<0 or y<0 or x+w>a.shape[1] or y+h>a.shape[0] or a.shape[0]*a.shape[1]>2000000 or max(a.shape[:2])>2048:
        raise ValueError("Адаптивный клинер: слишком большая область; разделите рамку")
    sl=np.s_[y:y+h,x:x+w]
    roi=np.zeros(a.shape[:2],bool);roi[sl]=True
    protect=np.zeros_like(roi) if protection is None else np.asarray(protection,dtype=bool)
    if protect.shape!=roi.shape:raise ValueError("Размер защиты не совпадает с контекстом")
    if not np.array_equal(a[sl],np.asarray(crop.convert("RGB"))):raise ValueError("Контекст не совпадает с исходной областью")
    return a,roi,protect,sl

def plan(crop,context=None,protection=None,expand=0,_options=None):
    """Return original full context, slice, immutable mask, plane and route."""
    if not 0<=int(expand)<=2:raise ValueError("Адаптивный клинер: расширение 0–2 px; для большей маски используйте ручную настройку")
    crop=crop.convert("RGB");a,roi,p,sl=_source_context(crop,context,protection)
    if (roi&p).sum()>.40*roi.sum():raise ValueError("Адаптивный клинер: пересечение с защищённой областью")
    def full(m):
        v=np.zeros_like(roi);v[sl]=m;return v
    exact=_flat(crop)
    if exact is not None:
        bg,m=exact;raw=full(m)
        if (raw&p).any():raise ValueError("Адаптивный клинер: буквы пересекают защищённую область")
        plane=a.copy();plane[sl]=bg
        return a,sl,raw,plane,{"route":"flat","models":[],"fallback":False,"protected_clip":0}
    peers=[];names=[];fail=[]
    try:
        from ctd_adapter import glyph_mask
        ctd=full(glyph_mask(crop)>0);peers.append(ctd);names.append("CTD")
    except Exception: ctd=np.zeros_like(roi);fail.append("CTD")
    try:
        ctm=full(ctm_mask(crop));peers.append(ctm);names.append("CTM")
    except Exception: ctm=np.zeros_like(roi);fail.append("CTM")
    base=ctd|ctm
    if _consensus(peers,roi,p):
        plane=_plane(a,roi,p,base)
        if plane is not None:
            bg,raw=plane;m,reason=_safe(raw,roi,p,peers)
            if m is not None:
                return a,sl,m,bg,{"route":"plane","models":names,"fallback":False,"protected_clip":int((raw&p).sum())}
    # SAM is optional. Only try if the owner installed the weight and a local
    # GPU is suitable; worker checks actual free VRAM before loading.
    try:
        from model_manager import model_path
        if not model_path("koharu-text-sam-ts-l.safetensors").is_file():raise RuntimeError("not installed")
        from adaptive_bridge import sam_mask
        sam_native=sam_mask(crop)>0
        sam=full(dil(sam_native,1));peers.append(sam);names.append("SAM")
    except Exception: sam=np.zeros_like(roi);fail.append("SAM")
    base=(ctd|sam)&roi if "SAM" in names else (ctd|ctm)&roi
    if base.sum()<24 and (sam&ctm).sum()>=24:base=(sam|ctm)&roi
    guided=(base|(ctm&dil(base,5)))&roi
    ring=dil(guided,7)&~guided&roi
    white=(a.min(2)>230)&(np.ptp(a,axis=2)<25)
    add=ring&white if ring.any() and (ring&white).sum()/ring.sum()<.75 else np.zeros_like(roi)
    outline=dil(guided|add,1+int(expand))&roi
    if not _consensus(peers,roi,p):raise ValueError("Адаптивный клинер: нет согласия моделей. Установите CTD и Comic Text Mask или уточните ручную маску.")
    plane=_plane(a,roi,p,base)
    if plane is not None:
        bg,raw=plane;m,reason=_safe(raw,roi,p,peers)
        if m is not None:
            return a,sl,m,bg,{"route":"plane","models":names,"fallback":False,"protected_clip":int((raw&p).sum())}
    raw=outline;m,reason=_safe(raw,roi,p,peers);fallback=False
    if reason=="wide":
        raw=base;m,reason=_safe(raw,roi,p,peers);fallback=True
    if m is None:
        reason_ru={"overlap":"маска пересекает соседнюю область","empty":"не найдены буквы","wide":"слишком широкая маска","consensus":"модели не согласны"}
        raise ValueError("Адаптивный клинер: "+reason_ru.get(reason,reason)+"; уточните область или ручную маску")
    if _options is not None:
        _options["evidence"]={name:peer[sl].copy() for name,peer in zip(names,peers) if name in ("CTD","CTM")}
        _options["direct_evidence"]=dict(_options["evidence"])
        if "SAM" in names:_options["direct_evidence"]["SAM"]=sam_native.copy()
        _options["seed"] = guided.copy()
        _options["masks"]={}
        # Reuse the already computed CTD/CTM/SAM evidence, not three SAM passes.
        for label,proposal in (("narrower",base),("wider",(dil(m,1)|((ctd|ctm|sam)&dil(m,4)))&roi)):
            n,why=_safe(proposal,roi,p,peers)
            if n is not None and not np.array_equal(n,m) and n.sum()<=1.20*m.sum():
                _options["masks"][label]=n.copy()
    return a,sl,m,None,{"route":"neural","models":names,"fallback":fallback,"protected_clip":int((raw&p).sum()),"unavailable":fail}

def execute(crop,context=None,protection=None,expand=0,mask_only=False):
    a,sl,m,plane,info=plan(crop,context,protection,expand)
    local=m[sl].astype("uint8")*255
    if mask_only:return crop.copy(),local,info
    b=a.copy()
    if plane is not None:
        b[m]=plane[m]
    else:
        from model_manager import model_path
        from adaptive_bridge import restore
        mode=next((k for k,n in (("anime_lama","anime-manga-big-lama.pt"),("lama","big-lama.pt")) if model_path(n).is_file()),None)
        if mode is None:
            raise RuntimeError("Для сложного фона установите Anime Manga Big-LaMa или Big-LaMa в «Модели»")
        try: generated=restore(a,m.astype("uint8")*255,mode)
        except RuntimeError as err: raise RuntimeError("Адаптивный клинер: восстановление недоступно. Проверьте локальные модели и память.") from err
        if generated.shape!=a.shape:raise RuntimeError("Неверный размер клина")
        b[m]=generated[m]
        info["backend"]=mode
        try:
            before=ctm_mask(crop);after=ctm_mask(Image.fromarray(b[sl]))
            ink=int(before.sum())
            info["residual_proxy"]=bool(ink>=16 and (before&after).sum()/ink>.25)
        except Exception:info["residual_proxy"]=None
    assert np.array_equal(a[~m],b[~m])
    return Image.fromarray(b[sl]),local,info
