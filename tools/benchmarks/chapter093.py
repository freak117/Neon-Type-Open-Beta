from pathlib import Path
import os, sys
CHECKOUT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CHECKOUT / "app"))
from collections import Counter
import json,time,hashlib,sys
import numpy as np
from PIL import Image
import editor_core as ec
import adaptive_bridge as bridge
ROOT=Path(os.environ.get("NEON_LAB_ROOT", CHECKOUT.parents[1]))
LAB=ROOT/"Документация и лаборатория"/"Лаборатория"/"Benchmark Blue Archive"
OUT=Path(os.environ.get("NEON_BENCH_OUTPUT", CHECKOUT/"test_artifacts"))/"adaptive_chapter"
OUT.mkdir(parents=True,exist_ok=True)
ann=json.loads((LAB/"blue_archive_ru_draft.json").read_text(encoding="utf-8-sig"))
pgs=[];result=[]
try:
    for pg in range(1,21):
        f=LAB/f"4-Koma_EP{pg}.webp";before=hashlib.sha256(f.read_bytes()).hexdigest()
        im=Image.open(f).convert("RGB");a=np.array(im)
        rs=[x for x in ann if x["page"]==pg];regions=[];sfx=[]
        for row in rs:
            b=list(map(int,row["box"]));kind=row["kind"]
            r=ec.Region(b,source_text=str(row.get("source","")),kind=kind,approved=kind!="Звук",cleanup_model="adaptive",mask_model="hybrid")
            regions.append(r)
            if kind=="Звук":sfx.append(b)
        page=ec.Page(f.name,im,regions,protected_boxes=sfx)
        ids=set();notes=[]
        tic=time.perf_counter();tile,errors=ec.render_page(page,preview=True,mode="clean",notices=notes,rendered_ids=ids)
        arr=np.array(tile);changed=np.any(a!=arr,axis=2)
        protect=np.zeros(a.shape[:2],bool)
        for x,y,r,d in sfx:protect[y:d,x:r]=True
        allowed=np.zeros_like(protect)
        for r in page.regions:
            if r.region_id in ids:
                x,y,rr,dd=ec.clipped_glyph_box(page,r,ec.normalized_box(r.box,im))
                allowed[y:dd,x:rr]=True
        assert not (changed&protect).any() and not (changed&~allowed).any(),pg
        assert hashlib.sha256(f.read_bytes()).hexdigest()==before
        tile.save(OUT/f"{pg:03}_clean.png")
        result.append(dict(page=pg,targets=len(rs)-len(sfx),rendered=len(ids),protected_sfx=len(sfx),protected_changed=int((changed&protect).sum()),outside_region_changed=int((changed&~allowed).sum()),errors=errors,notices=notes,seconds=time.perf_counter()-tic))
        print(pg,len(ids),"/",len(rs)-len(sfx),"SFX",len(sfx),"warnings",len(errors),"review",sum("Требуется ручная проверка" in x for x in notes),round(result[-1]["seconds"],1),flush=True)
        (OUT/"results.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
finally:bridge._stop()
print("Whole pages",len(result),"regions",sum(x["rendered"] for x in result),"SFX",sum(x["protected_sfx"] for x in result),flush=True)
