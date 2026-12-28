"""Bounded candidate chooser for 0.9.3.3; no ground truth or translation in inference.

Uncertain candidates keep the previously safe adaptive result as a draft. The
authoritative approval gate remains in editor_core; even a winner is not proof
of restored artwork. All compositing is restricted to a validated glyph mask.
"""
import os,time
import cv2
import numpy as np
from PIL import Image
import adaptive_cleaner as ac

def _fraction(a,b):
    return float(np.count_nonzero(a & b))/max(1,int(np.count_nonzero(a)))

def _detect(im,name):
    if name=="CTM":return ac.ctm_mask(im)>0
    if name=="CTD":
        from ctd_adapter import glyph_mask
        return glyph_mask(im)>0
    raise ValueError("Unknown evidence")

def _edge_strength(a):
    f=np.asarray(a,dtype=np.float32)
    dx=np.zeros(f.shape[:2],np.float32);dy=dx.copy()
    dx[:,1:]=np.max(np.abs(f[:,1:]-f[:,:-1]),axis=2)
    dy[1:,:]=np.max(np.abs(f[1:,:]-f[:-1,:]),axis=2)
    return np.maximum(dx,dy)/255.

def _seam(a,b,m,seed):
    outer=ac.dil(m,5)&~m&~ac.dil(seed,2)
    inner=cv2.erode(m.astype("uint8"),np.ones((3,3),np.uint8)).astype(bool)
    eb=_edge_strength(b)
    # Exact cross-mask RGB jump, compared to nearby unmasked variation.
    pairs=[]
    for ma,mb,aa,bb in ((m[:,1:],m[:,:-1],b[:,1:],b[:,:-1]),(m[1:,:],m[:-1,:],b[1:,:],b[:-1,:])):
        cross=ma!=mb
        if cross.any():pairs.append(np.max(np.abs(aa.astype(np.int16)-bb.astype(np.int16)),axis=2)[cross]/255.)
    near=float(eb[outer].mean()) if outer.any() else 0.
    jump=float(np.concatenate(pairs).mean()) if pairs else 0.
    seam=max(0.,jump-near)
    # Both excessive texture and suspicious smoothing are disagreement.
    tex=float(abs(eb[inner].mean()-near)) if inner.any() and outer.any() else 0.
    return seam,tex

def _score(a,b,m,sl,evidence,seed):
    residuals={};missed={}
    after_im=Image.fromarray(b[sl])
    for name,before in evidence.items():
        try:
            if int(before.sum())>=12:
                after=_detect(after_im,name)
                if after.shape==before.shape:
                    # Residual from existing letters, not arbitrary new artwork.
                    missed[name]=_fraction(before,~m[sl])
                    residuals[name]=max(_fraction(before,after),.75*missed[name])
        except Exception:continue
    residual=max(residuals.values(),default=None)
    seam,texture=_seam(a,b,m,seed)
    unsupported=float((m&~ac.dil(seed,4)).sum()/max(1,m.sum()))
    # Score is diagnostic not an oracle. Selection uses additional hard bounds.
    risk=round(.52*(residual if residual is not None else .5)+.20*seam+.18*texture+.10*unsupported,6)
    return {"residual":None if residual is None else round(residual,6),
            "detectors":{k:round(v,6) for k,v in residuals.items()},
            "missed":round(max(missed.values(),default=0.),6),
            "seam":round(seam,6),"texture":round(texture,6),"unsupported":round(unsupported,6),
            "pixels":int(m.sum()),"risk":risk}

def _added_support(current,proposed,evidence):
    """Assess *newly erased* original pixels. Never inspect a truth image.

    Direct = any original detector marks the added pixel. Corroborated = that
    pixel is directly marked and a distinct detector marks it at distance <=1
    (small registration tolerance, not two dilated votes). Fractions are over
    the entire added fringe, not over the old mask.
    """
    extra=proposed & ~current
    n=int(extra.sum())
    if not n:return {"added":0,"direct":0,"corroborated":0}
    maps=[np.asarray(e,dtype=bool) for k,e in evidence.items() if k in ("CTD","CTM","SAM") and e.shape==extra.shape]
    direct=np.zeros(extra.shape,bool);pair=np.zeros_like(direct)
    for i,e in enumerate(maps):
        direct|=e
        for j,o in enumerate(maps):
            if i!=j:pair|=e & ac.dil(o,1)
    return {"added":n,"direct":int((extra&direct).sum()),"corroborated":int((extra&pair).sum())}

def _supported(proof):
    n=proof.get("added",0)
    return not n or (proof.get("direct",0)*5>=3*n and proof.get("corroborated",0)*4>=n)

def _better(candidate,base,addition=None):
    # A proxy can be misleading. Keep the known baseline unless improvement is
    # substantial AND the other independent damage proxies do not get worse.
    s,t=candidate,base
    if s["residual"] is None or t["residual"] is None:return False
    if set(s["detectors"])!=set(t["detectors"]):return False
    if s["unsupported"]>t["unsupported"]+.035 or s["pixels"]>1.20*t["pixels"]:return False
    # More erased pixels need positive evidence that actual source glyphs had
    # been left out of the first mask. A detector hallucination on a clean
    # drawing is not enough to justify widening it.
    if s["pixels"]>t["pixels"] and (not addition or not addition.get("added")):return False
    if addition and addition.get("added") and (not _supported(addition) or t["missed"]<.025 or t["missed"]-s["missed"]<.015):return False
    if s["seam"]>t["seam"]+.035 or s["texture"]>t["texture"]+.035:return False
    if any(s["detectors"][k]>v+.045 for k,v in t["detectors"].items()):return False
    return (t["residual"]-s["residual"]>=.045 and t["risk"]-s["risk"]>=.012) or (
           max(t["seam"]-s["seam"],t["texture"]-s["texture"])>=.045 and
           s["residual"]<=t["residual"]+.015 and t["risk"]-s["risk"]>=.009)

def _budget(shape):
    # CPU can afford one retry for modest contexts; CUDA allows two retries
    # only when the installed runtime and available VRAM support it.
    from model_manager import settings,hardware
    size=shape[0]*shape[1]
    if size>800000:return 1,"large_region"
    visible=os.environ.get("CUDA_VISIBLE_DEVICES")
    cuda=settings().get("runtime")=="cuda" and (visible is None or visible.strip() not in ("","-1"))
    if cuda:
        try:
            g=hardware().get("gpu") or {}
            if g.get("cuda") and g.get("free",0)>=5500:return 3,"gpu"
        except Exception:pass
    return (2,"cpu") if size<=350000 else (1,"cpu_large")

def _backends():
    from model_manager import require_model
    out=[]
    for mode in ("anime_lama","lama"):
        try:require_model(mode);out.append(mode)
        except Exception:continue
    return out

def _inpaint(a,m,mode):
    from adaptive_bridge import restore
    generated=restore(a,m.astype("uint8")*255,mode)
    if generated.shape!=a.shape:raise RuntimeError("Неверный размер клина")
    b=a.copy();b[m]=generated[m]
    return b

def execute(crop,context=None,protection=None,expand=0,mask_only=False,*,observer=None,allow_preliminary=False):
    """Same return contract as adaptive_cleaner.execute, plus bounded diagnostics."""
    opts={}
    a,sl,m,plane,info=ac.plan(crop,context,protection,expand,_options=opts)
    info=dict(info)
    info["smart"]=True
    if plane is not None:
        b=a.copy();b[m]=plane[m]
        assert np.array_equal(a[~m],b[~m])
        info.update(candidate_count=1,attempt_count=1,selected="flat" if info["route"]=="flat" else "plane",
                    budget=1,decision="fast_path",candidates=[{"name":info["route"],"status":"ok"}])
        return (crop.copy() if mask_only else Image.fromarray(b[sl])),m[sl].astype("uint8")*255,info
    # No extra unsafe retry is possible when the original plan refused.
    budget,budget_reason=_budget(a.shape)
    modes=_backends()
    def preliminary(reason):
        preview=dict(info,preliminary=True,preliminary_reason=reason,decision="preliminary",candidate_count=0,attempt_count=len(entries),selected="базовая маска",candidates=list(entries))
        return crop.copy(),m[sl].astype("uint8")*255,preview
    entries=[]
    if not modes:
        if allow_preliminary or mask_only:return preliminary("no_backend")
        raise RuntimeError("Для сложного фона установите Anime Manga Big-LaMa или Big-LaMa в «Модели»")
    evidence=opts.get("evidence",{})
    direct=opts.get("direct_evidence",evidence)
    seed=opts.get("seed",m)
    options=opts.get("masks",{})
    plans=[("base",m,modes[0])]
    successful=[];vetoes=[]
    started=time.perf_counter()
    def attempt(label,mask,backend):
        if len(entries)>=budget:return
        try:
            # Validated mask returned by ac.plan; test bit exact composition.
            b=_inpaint(a,mask,backend)
            if not np.array_equal(a[~mask],b[~mask]):raise RuntimeError("Изменения за безопасной маской")
            s=_score(a,b,mask,sl,evidence,seed)
            item={"name":label+" / "+backend,"backend":backend,"mask":label,"status":"ok",**s}
            successful.append((item,b,mask));entries.append(item)
        except Exception as e:
            entries.append({"name":label+" / "+backend,"backend":backend,"mask":label,"status":"failed","error":type(e).__name__})
            return
        if observer is not None:observer(dict(item),Image.fromarray(b[sl]),mask[sl].copy())
    attempt(*plans[0])
    if not successful and len(modes)>1 and budget>1:attempt("base",m,modes[1])
    if not successful:
        if allow_preliminary or mask_only:return preliminary("worker_unavailable")
        raise RuntimeError("Умный клинер: локальное восстановление не удалось. Проверьте модели и память.")
    base=successful[0]
    s=base[0]
    suspect=(s["residual"] is not None and s["residual"]>=.10) or s["seam"]>=.075 or s["texture"]>=.05 or info.get("fallback") or info.get("protected_clip")
    # Prefer second restoration backend for equivalent mask. If no alternative
    # model is available, a validated better-targeted mask is the retry.
    altmask="wider" if s["residual"] is not None and s["residual"]>=.10 else "narrower"
    if altmask not in options:altmask="narrower" if "narrower" in options else "wider"
    if altmask in options:
        fringe=_added_support(m[sl],options[altmask][sl],direct)
        if not _supported(fringe):
            vetoes.append(dict(mask=altmask,reason="weak_added_support",**fringe))
            options={k:v for k,v in options.items() if k!=altmask}
    if suspect and len(entries)<budget:
        # When parts of confirmed ink were left outside the mask, compare
        # targeted mask first rather than changing the restoration backend.
        if s["missed"]>=.08 and altmask=="wider" and altmask in options:
            attempt(altmask,options[altmask],base[0]["backend"])
        elif len(modes)>1 and modes[1]!=base[0]["backend"]:
            attempt("base",m,modes[1])
        elif altmask in options:attempt(altmask,options[altmask],base[0]["backend"])
    if suspect and len(entries)<budget:
        if altmask in options and not any(e["mask"]==altmask for e in entries):
            best=min(successful,key=lambda v:v[0]["risk"])
            attempt(altmask,options[altmask],best[0]["backend"])
        elif len(modes)>1 and not any(e["backend"]==modes[1] for e in entries):
            attempt("base",m,modes[1])
    selected=base
    for v in successful[1:]:
        proof=_added_support(base[2][sl],v[2][sl],direct)
        v[0]["added_support"]=proof
        if _better(v[0],base[0],proof) and (selected is base or _better(v[0],selected[0],_added_support(selected[2][sl],v[2][sl],direct))):selected=v
    row,b,mask=selected
    info.update(candidate_count=len(successful),attempt_count=len(entries),budget=budget,budget_reason=budget_reason,
        selected=row["name"],backend=row["backend"],candidates=entries,available_backends=modes,vetoes=vetoes,
        decision=("alternate" if row is not base[0] else "fallback_model" if base[0]["backend"]!=modes[0] else "baseline"),
        uncertain=True,score=row["risk"],residual_proxy=(row["residual"]>.25 if row["residual"] is not None else None),
        elapsed=round(time.perf_counter()-started,3))
    assert np.array_equal(a[~mask],b[~mask])
    return (crop.copy() if mask_only else Image.fromarray(b[sl])),mask[sl].astype("uint8")*255,info
