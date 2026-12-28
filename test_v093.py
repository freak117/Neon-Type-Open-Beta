"""0.9.3 safety, routing and genuine Window entry-point regressions."""
from pathlib import Path
import tempfile, hashlib, io, zipfile, json, os
from unittest.mock import patch
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox
import editor_core as ec
import chapter_tools as ct
import model_manager as mm
import adaptive_cleaner as ac

def expect_refusal(fn):
    try:fn()
    except (ValueError,RuntimeError):return
    raise AssertionError("Unsafe operation accepted")

def run(win):
    assert ct.VERSION in ("0.9.3","0.9.3.1","0.9.3.2","0.9.3.3","0.9.3.4","0.1.0")
    assert win.cleanup_model.findData("adaptive")>=0 and win.cleanup_model.findData("smart")>=0
    assert "ctm" in mm.PROFILES["lite"] and "sam" not in mm.PROFILES["lite"] and "sam" in mm.PROFILES["pro"]
    im=Image.new("RGB",(400,200),"white")
    ImageDraw.Draw(im).text((115,70),"ORIGINAL",font=ImageFont.truetype("arial.ttf",30),fill="black")
    box=(75,40,325,150);crop=im.crop(box);a=np.array(crop);truth=np.full_like(a,255)
    tile,mask,info=ac.execute(crop)
    assert info["route"]=="flat" and np.max(np.abs(np.array(tile).astype(int)-truth))<=3
    assert np.array_equal(np.array(tile)[mask==0],a[mask==0])
    protect=np.zeros(a.shape[:2],bool);protect[mask>0]=True
    expect_refusal(lambda:ac.execute(crop,protection=protect))
    expect_refusal(lambda:ac.execute(crop,expand=3))
    expect_refusal(lambda:ac.execute(crop,context=(Image.new("RGB",crop.size,"red"),(0,0))))
    print("Flat exact, protected overlap, context, expansion PASS")
    yy,xx=np.mgrid[:200,:400];clean=np.stack([60+xx*.3+yy*.1,100+xx*.16+yy*.1,150+xx*.12+yy*.05],-1).round().astype("uint8")
    noisy=Image.fromarray(clean.copy());ImageDraw.Draw(noisy).text((112,70),"GRADIENT",font=ImageFont.truetype("arial.ttf",30),fill="white")
    nc=noisy.crop(box);target=np.any(np.array(nc)!=clean[40:150,75:325],axis=2)
    with patch("ctd_adapter.glyph_mask",return_value=target.astype("uint8")*255),patch.object(ac,"ctm_mask",return_value=target):
        tile,mask,info=ac.execute(nc,(noisy,(75,40)))
        assert info["route"]=="plane",info
        assert np.mean(np.abs(np.array(tile).astype(float)-clean[40:150,75:325])[target])<3
        assert np.array_equal(np.array(tile)[mask==0],np.array(nc)[mask==0])
    print("Gradient plane exact compositing PASS")
    with patch("ctd_adapter.glyph_mask",return_value=np.zeros(target.shape,np.uint8)),patch.object(ac,"ctm_mask",return_value=np.zeros(target.shape,bool)),patch("adaptive_bridge.sam_mask",side_effect=RuntimeError("not available")):
        expect_refusal(lambda:ac.execute(nc,(noisy,(75,40))))
    print("No model agreement refusal PASS")
    # Real renderer: known SFX protection, saved approved revision, mode and PNG/ZIP.
    with tempfile.TemporaryDirectory(prefix="neon093-") as tmp:
        root=Path(tmp);source=root/"test.png";im.save(source);before=hashlib.sha256(source.read_bytes()).digest()
        pages=ec.open_source(source);p=pages[0];r=ec.Region(list(box),source_text="ORIGINAL",size=26,size_mode="fixed")
        p.regions=[r,ec.Region([0,0,50,35],kind="Звук",source_text="FX",approved=False)]
        p.protected_boxes=[[340,160,399,199]]
        win.load(str(source),pages);win.reg_list.setCurrentRow(0)
        win.retry_smart()
        assert win.cleanup_model.currentData()=="smart_adaptive" and win.mask_expand.value()==0 and not win.two_pass.isChecked()
        win.cleanup_model.setCurrentIndex(win.cleanup_model.findData("adaptive"))
        win.text.setPlainText("Привет");win.approve.setChecked(True)
        errors=[]
        with patch.object(win,"error",side_effect=lambda err:errors.append(str(err))),patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,"information",return_value=QMessageBox.StandardButton.Ok):
            win.apply_region();r=p.regions[0];assert r.applied and r.approved,(errors,r)
            assert r.cleanup_model=="adaptive"
            rendered,warn=ec.render_page(p);assert not warn,warn
            cleaned,warn=ec.render_page(p,mode="clean");assert not warn,warn
            masked,warn=ec.render_page(p,mode="mask");assert not warn,warn
            assert np.max(np.abs(np.array(cleaned).astype(int)-255))<=3
            assert np.array_equal(np.array(rendered)[:35,:50],np.array(im)[:35,:50])
            assert np.array_equal(np.array(rendered)[160:,340:],np.array(im)[160:,340:])
            with patch.object(QFileDialog,"getSaveFileName",return_value=(str(root/"result.png"),"")):win.export_page()
            with patch.object(QFileDialog,"getSaveFileName",return_value=(str(root/"result.zip"),"")):win.export()
            with Image.open(root/"result.png") as f:assert f.convert("RGB").tobytes()==rendered.tobytes()
            with zipfile.ZipFile(root/"result.zip") as z:
                with Image.open(io.BytesIO(z.read("001.png"))) as f:assert f.convert("RGB").tobytes()==rendered.tobytes()
            with patch.object(QFileDialog,"getSaveFileName",return_value=(str(root/"project.json"),"")):win.save_project()
            with patch.object(QFileDialog,"getOpenFileName",return_value=(str(root/"project.json"),"")),patch.object(win,"confirm_switch",return_value=True):win.open_project()
            assert win.pages[0].regions[0].cleanup_model=="adaptive"
            assert ec.render_page(win.pages[0])[0].tobytes()==rendered.tobytes()
        assert not errors,errors
        assert hashlib.sha256(source.read_bytes()).digest()==before
    print("Window adaptive Apply/approval, clean+mask, protected SFX, PNG/ZIP, project persistence PASS")
    if os.environ.get("NEON093_LAB"):
        real_check(Path(os.environ["NEON093_LAB"]))
    return 0

def real_check(stage2):
    import adaptive_bridge as bridge
    d=stage2/"cases"/"GT03-01"
    im=Image.open(d/"input.png").convert("RGB")
    original=np.array(im);truth=np.array(Image.open(d/"truth.png").convert("RGB"))
    ink=np.array(Image.open(d/"target.png").convert("L"))>0
    before=hashlib.sha256(im.tobytes()).hexdigest()
    try:
        cleaned,mask,info=ac.execute(im)
        assert info.get("backend")=="anime_lama" and "SAM" in info.get("models",[]),info
        score=float(np.abs(np.array(cleaned).astype(float)-truth)[ink].mean())
        assert score<20,score
        assert np.array_equal(np.array(cleaned)[mask==0],original[mask==0])
        r=ec.Region([0,0,im.width,im.height],source_text="ORIGINAL",kind="Название",approved=True,force=True,cleanup_model="adaptive",mask_model="hybrid")
        page=ec.Page("actual",im,[r])
        notes=[];ids=set();tile,errors=ec.render_page(page,mode="clean",notices=notes,rendered_ids=ids)
        assert not errors and r.region_id in ids,(errors,notes)
        assert ec.requires_visual_review(notes),notes
        delta=np.abs(np.array(tile).astype(int)-np.array(cleaned).astype(int))
        assert delta.max()<=1 and not np.any(delta[mask==0]),(delta.max(),delta.mean())
        # Raw GPU rerender can differ by one 8-bit level. The cached actual
        # renderer must reproduce identical pixels for preview and export.
        assert ec.render_page(page,mode="clean")[0].tobytes()==tile.tobytes()
        masked,errors=ec.render_page(page,mode="mask")
        assert not errors and np.array_equal(np.array(masked)[mask==0],original[mask==0])
        assert hashlib.sha256(im.tobytes()).hexdigest()==before
        if os.environ.get("NEON093_ACTUAL_REPORT"):
            Path(os.environ["NEON093_ACTUAL_REPORT"]).write_text(json.dumps({"pass":True,"route":info,"MAE":score,"raw_repeat_max_delta":int(delta.max()),"cached_render_exact":True,"mask_outside_unchanged":True},ensure_ascii=False,indent=2),encoding="utf8")
        print("Real CTD/CTM/SAM+Anime-LaMa via production render_page PASS: MAE",score)
    finally:bridge._stop()

if __name__=="__main__":
    from manga_studio import Window
    app=QApplication.instance() or QApplication([])
    raise SystemExit(run(Window()))
