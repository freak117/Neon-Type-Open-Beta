from pathlib import Path
import tempfile,hashlib,copy,json,zipfile,io
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QMessageBox,QFileDialog
import adaptive_cleaner as ac, smart_cleaner as sc, editor_core as ec
def run(win):
    im=Image.new("RGB",(360,160),"white");ImageDraw.Draw(im).text((70,50),"CLEAN",font=ImageFont.truetype("arialbd.ttf",32),fill="black")
    box=[42,24,280,130];crop=im.crop(box);a=np.array(crop)
    t,m,i=sc.execute(crop)
    assert i["candidate_count"]==i["attempt_count"]==1 and i["decision"]=="fast_path"
    old,om,oi=ac.execute(crop)
    assert np.array_equal(np.array(old),np.array(t)) and np.array_equal(om,m)
    print("Flat one attempt; existing adaptive exact PASS")
    mask=m>0;protect=mask.copy()
    try:sc.execute(crop,protection=protect)
    except ValueError:pass
    else:raise AssertionError("Protected text should refuse")
    # Controlled, deterministic scoring under a known fabricated candidate set.
    h,w=80,160;yy,xx=np.mgrid[:h,:w];src=np.stack([(xx*5+yy*7)%180+30,(xx*3+yy*9)%170+40,(xx*7+yy*3)%160+50],-1).astype("uint8")
    ink=np.zeros((h,w),bool);ink[25:47,45:75]=True; original=src.copy();original[ink]=255
    wider=ac.dil(ink,1);narrow=ink.copy();narrow[:,69:]=False
    evidence={"CTM":ink.copy(),"CTD":ink.copy()}
    def fakeplan(crop,context,protection,expand,_options):
        _options.update(evidence=evidence,seed=ink,masks={"wider":wider,"narrower":narrow})
        return original.copy(),np.s_[:,:],ink.copy(),None,{"route":"neural","models":["CTD","CTM"],"fallback":False,"protected_clip":0}
    def fakepaint(a,mask,backend):
        b=a.copy()
        if backend=="anime_lama":
            b[mask]=src[mask];b[25:43,46:71]=255 # residue in both detectors, entirely within mask
        else:b[mask]=src[mask]
        return b
    def detector(img,name):
        return np.asarray(img).min(2)>240
    with patch.object(ac,"plan",side_effect=fakeplan),patch.object(sc,"_budget",return_value=(3,"gpu")),patch.object(sc,"_backends",return_value=["anime_lama","lama"]),patch.object(sc,"_inpaint",side_effect=fakepaint),patch.object(sc,"_detect",side_effect=detector):
        t,m,i=sc.execute(Image.fromarray(original))
        assert i["selected"]=="base / lama" and i["decision"]=="alternate",i
        assert i["attempt_count"]<=3 and np.array_equal(np.asarray(t)[m==0],original[m==0])
    with patch.object(ac,"plan",side_effect=fakeplan),patch.object(sc,"_budget",return_value=(2,"cpu")),patch.object(sc,"_backends",return_value=["anime_lama","lama"]),patch.object(sc,"_inpaint",side_effect=fakepaint),patch.object(sc,"_detect",side_effect=RuntimeError("no OCR")):
        t,m,i=sc.execute(Image.fromarray(original))
        assert i["decision"]=="baseline" and i["uncertain"] and i["attempt_count"]<=2,i
    ref=dict(residual=.20,detectors={"CTM":.20,"CTD":.20},missed=0.,seam=.04,texture=.03,unsupported=0.,pixels=1000,risk=.13)
    bigger=dict(ref,residual=.05,detectors={"CTM":.05,"CTD":.05},pixels=1100,risk=.04)
    assert not sc._better(bigger,ref)
    ref["missed"]=.10;bigger["missed"]=.05
    assert sc._better(bigger,ref,{"added":100,"direct":90,"corroborated":65})
    print("Bounded alternate backend, no confidence -> known candidate, no unsupported widening PASS")
    # A model failure is allowed to try a different verified backend, not a third after the cap.
    def failfirst(a,mask,backend):
        if backend=="anime_lama":raise RuntimeError("unavailable")
        return fakepaint(a,mask,backend)
    with patch.object(ac,"plan",side_effect=fakeplan),patch.object(sc,"_budget",return_value=(2,"cpu")),patch.object(sc,"_backends",return_value=["anime_lama","lama"]),patch.object(sc,"_inpaint",side_effect=failfirst),patch.object(sc,"_detect",side_effect=detector):
        _,_,i=sc.execute(Image.fromarray(original));assert i["decision"]=="fallback_model" and i["attempt_count"]==2
    # GUI/persistence: smart defaults for button, original adaptive still selectable.
    assert win.cleanup_model.findData("adaptive")>=0 and win.cleanup_model.findData("smart_adaptive")>=0
    with tempfile.TemporaryDirectory(prefix="neon933-") as x,patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,"information",return_value=QMessageBox.StandardButton.Ok):
        d=Path(x);p=d/"src.png";im.save(p);pg=ec.open_source(p)[0];r=ec.Region(box,"Привет",source_text="CLEAN",size=24);pg.regions=[r]
        win.load(str(p),[pg]);win.reg_list.setCurrentRow(0);win.retry_smart()
        assert win.cleanup_model.currentData()=="smart_adaptive"
        win.approve.setChecked(True);errs=[]
        with patch.object(win,"error",side_effect=lambda e:errs.append(str(e))):win.apply_region()
        assert r.approved and r.approved_patch and r.cleanup_model=="smart_adaptive",errs
        base=ec.render_page(pg)[0].tobytes();f=d/"project.json";ec.save_project_file(f,str(p),[pg]);_,pages=ec.load_project(f)
        assert base==ec.render_page(pages[0])[0].tobytes()
        assert pages[0].regions[0].cleanup_model=="smart_adaptive"
        z=d/"out.zip";ec.export_zip(pages,z)
        with zipfile.ZipFile(z) as ar:assert Image.open(io.BytesIO(ar.read("001.png"))).convert("RGB").tobytes()==base
        # A previous accepted result stays pinned if the mode changes as draft.
        ec.remember_approved(r);r.cleanup_model="adaptive";r.text="Новый черновик";r.approved=False
        assert ec.render_page(pg)[0].tobytes()==base
        from manga_studio import Window
        # Auto-detection only sets the default for newly-created translatable
        # regions. An existing accepted draft and sound effects are not touched.
        new=ec.Region([285,24,345,100],source_text="NEXT");sfx=ec.Region([285,110,345,150],kind="Звук")
        with patch.dict(win.auto_find.__func__.__globals__,{"suggest_regions":lambda *args,**kwargs:[new,sfx]}):win.auto_find()
        assert new in pg.regions and new.cleanup_model=="smart_adaptive" and new.mask_model=="hybrid"
        assert sfx.cleanup_model=="opencv" and r.cleanup_model=="adaptive"
    print("Smart UI selector, detection default, saved approved raster and old adaptive preserved PASS")
    import os
    real=os.environ.get("NEON0933_LAB")
    if real:
        root=Path(real)/"CleanerLab_20261227"/"Stage2"/"cases"/"GT03-02"
        with tempfile.TemporaryDirectory(prefix="neon933-real-") as x,patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,"information",return_value=QMessageBox.StandardButton.Ok):
            q=Path(x);p=q/"fixture.png";src=Image.open(root/"input.png").convert("RGB");src.save(p)
            page=ec.open_source(p)[0];r=ec.Region([0,0,src.width,src.height],"Да",source_text="",cleanup_model="smart_adaptive",mask_model="hybrid",size=18,color="#ffffff",outline=True);page.regions=[r]
            win.load(str(p),[page]);win.approve_chapter();assert not r.approved
            assert "ручн" in win.apply_errors.get(r.region_id,"").casefold(),win.apply_errors
            win.reg_list.setCurrentRow(0);win.approve.setChecked(True);errors=[]
            with patch.object(win,"error",side_effect=lambda err:errors.append(str(err))):win.apply_region()
            assert r.approved and r.approved_patch,(errors,win.apply_errors)
            assert any(k[0]=="smart0933" for k in page._restore_cache)
            infos=[v[2] for k,v in page._restore_cache.items() if k[0]=="smart0933"]
            assert infos and all(v["attempt_count"]<=v["budget"]<=3 for v in infos)
            before=ec.render_page(page)[0].tobytes();f=q/"real.json";ec.save_project_file(f,str(p),[page]);_,ps=ec.load_project(f)
            assert ec.render_page(ps[0])[0].tobytes()==before
            print("REAL CPU: smart neural batch refused; individual pins exact candidate; reopen PASS",[(v.get("selected"),v.get("attempt_count")) for v in infos])
    return 0
if __name__=="__main__":
    from manga_studio import Window
    app=QApplication.instance() or QApplication([]);raise SystemExit(run(Window()))
