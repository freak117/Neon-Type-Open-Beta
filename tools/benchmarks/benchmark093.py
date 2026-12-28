from pathlib import Path
import os, sys
CHECKOUT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CHECKOUT / "app"))
import numpy as np,sys,json,time,hashlib
from PIL import Image
import adaptive_cleaner as ac,adaptive_bridge as bridge,model_manager as mm

ROOT=Path(os.environ.get("NEON_LAB_ROOT", CHECKOUT.parents[1]))
LAB=ROOT/"Документация и лаборатория"/"Лаборатория"/"CleanerLab_20261227"/"Stage2"
OUT=Path(os.environ.get("NEON_BENCH_OUTPUT", CHECKOUT/"test_artifacts"))/"adaptive_benchmark"
OUT.mkdir(parents=True,exist_ok=True)
records=json.loads((LAB/"case_manifest.json").read_text(encoding="utf-8"))
def rgb(p):
    with Image.open(p) as f:return np.array(f.convert("RGB"))
def mask(p):
    with Image.open(p) as f:return np.array(f.convert("L"))>0
result=[]
try:
    chosen=records if "--all" in sys.argv else [z for z in records if z["id"] in {"GT03-01","GT05-01","GT07-01","H13","H20"}]
    if not chosen:chosen=records[:3]
    for i,z in enumerate(chosen,1):
        p=LAB/"cases"/z["id"];im=Image.open(p/"input.png").convert("RGB");a=np.array(im);x,y,r,d=z["box"]
        protect=mask(p/"protect_box.png")
        tic=time.perf_counter();info={};error=None
        b=a.copy();write=np.zeros(a.shape[:2],bool)
        try:
            tile,m,info=ac.execute(im.crop((x,y,r,d)),(im,(x,y)),protect)
            write[y:d,x:r]=m>0;b[y:d,x:r]=np.array(tile)
        except Exception as e:
            error=str(e)[:350]
        changed=np.any(a!=b,axis=2)
        assert not (changed&protect).any() and not (changed&~write).any()
        stats=dict(id=z["id"],group=z["group"],category=z["category"],seconds=time.perf_counter()-tic,status="refused" if error else "rendered",error=error,changed=int(changed.sum()),outside_mask=int((changed&~write).sum()),protected=int((changed&protect).sum()),**info)
        if (p/"target.png").is_file() and (p/"truth.png").is_file():
            gt=mask(p/"target.png");truth=rgb(p/"truth.png")
            delta=np.abs(b.astype(float)-truth)
            stats.update(ink=int(gt.sum()),mae=round(float(delta[gt].mean()),5) if gt.any() else None,outside_ink=int((changed&~gt).sum()),recall=float((write&gt).sum()/max(1,gt.sum())))
        out=OUT/(z["id"]+".png");Image.fromarray(b).save(out)
        result.append(stats)
        if i<=5 or i%20==0:print(i,z["id"],stats["status"],info,stats.get("mae"),"secs",round(stats["seconds"],2),"error",error,flush=True)
        if i%10==0 or i==len(chosen):(OUT/"results.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
finally:
    bridge._stop()
print("Done",len(result),flush=True)
