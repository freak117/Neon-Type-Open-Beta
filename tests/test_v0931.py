"""Regression for independent QA 0.9.3: exact approvals, risk gates and P2.
All file writes go into the configured test output/temp directory."""
import os, io, json, zipfile, hashlib, shutil, tempfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw,ImageFont
import numpy as np
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox
import editor_core as ec
import model_manager as mm
import chapter_tools as ct

def zip_rgb(path,member="001.png"):
    with zipfile.ZipFile(path) as z:
        with Image.open(io.BytesIO(z.read(member))) as im:return im.convert("RGB").tobytes()

def mkdir(p):
    p.mkdir(parents=True,exist_ok=True);return p

def send_export(win,path,errors):
    with patch.object(win,"error",side_effect=lambda err:errors.append(str(err))),patch.object(QFileDialog,"getSaveFileName",return_value=(str(path),"")):
        win.export()
    return path.is_file()

def yes(*a,**kw):return QMessageBox.StandardButton.Yes
def inform(*a,**kw):return QMessageBox.StandardButton.Ok
def check_pinned(win,root):
    im=Image.new("RGB",(500,230),"white")
    ImageDraw.Draw(im).text((170,86),"WORDS",font=ImageFont.truetype("arial.ttf",35),fill="black")
    src=root/"synthetic.png";im.save(src);p=ec.open_source(src)[0]
    r=ec.Region([100,50,400,170],"Первый",source_text="WORDS",background="white",size=30,size_mode="fixed")
    p.regions=[r];win.load(str(src),[p]);win.reg_list.setCurrentRow(0);win.approve.setChecked(True);win.apply_region()
    assert r.approved and r.approved_patch,(r,win.apply_errors)
    original=ec.render_page(p)[0].tobytes()
    fake=patch("editor_core.restore_text_background",side_effect=AssertionError("pinned export must not infer"))
    with fake:
        assert ec.render_page(p)[0].tobytes()==original
        errors=[];assert send_export(win,root/"first.zip",errors) and not errors
        assert zip_rgb(root/"first.zip")==original
    project=root/"state.json"
    with patch.object(QFileDialog,"getSaveFileName",return_value=(str(project),"")):win.save_project()
    assert json.loads(project.read_text(encoding="utf-8"))["version"]==5
    with patch.object(QFileDialog,"getOpenFileName",return_value=(str(project),"")),patch.object(win,"confirm_switch",return_value=True):win.open_project()
    p=win.pages[0];r=p.regions[0];assert r.approved_patch is not None
    with patch("editor_core.restore_text_background",side_effect=AssertionError("reopen must use pinned pixels")):
        assert ec.render_page(p)[0].tobytes()==original
    win.reg_list.setCurrentRow(0);win.text.setPlainText("Черновик")
    assert not r.approved and r.saved_approved["approved_patch"] and not r.approved_patch
    assert ec.render_page(p)[0].tobytes()==original
    before=ec.render_page(p)[0].tobytes();assert before==original
    win.approve.setChecked(True);win.apply_region()
    assert r.approved and r.approved_patch and not r.saved_approved
    assert ec.render_page(p)[0].tobytes()!=original
    # Malformed approval or changed settings may not regenerate silently.
    payload=json.loads(project.read_text(encoding="utf-8"));payload["pages"][0]["regions"][0]["text"]="Подмена"
    bad=root/"bad.json";bad.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf-8")
    try:ec.load_project(bad)
    except ValueError:pass
    else:raise AssertionError("Tampered approval state accepted")
    legacy=ec.open_source(src)[0];legacy.regions=[ec.Region([100,50,400,170],"Старое",approved=True,background="white")]
    old=root/"legacy.json";old.write_text(json.dumps(ec.serialize(str(src),[legacy]),ensure_ascii=False),encoding="utf-8")
    _,ps=ec.load_project(old)
    try:ec.export_zip(ps,root/"legacy.zip")
    except ValueError as e:assert "утверждение" in str(e)
    else:raise AssertionError("Legacy unsigned result exported")
    assert not (root/"legacy.zip").exists()
    win.load(str(src),ps);win.reg_list.setCurrentRow(0);win.approve.setChecked(True);win.apply_region()
    assert ps[0].regions[0].approved_patch
    assert send_export(win,root/"migrated.zip",[])
    print("P1-01 pin, project v5, draft, tampering, unsigned migration, exact ZIP PASS")
def check_ambiguous(win,root):
    im=Image.new("RGB",(450,225),"white");dr=ImageDraw.Draw(im)
    dr.text((66,75),"WORDS",font=ImageFont.truetype("arialbd.ttf",35),fill="black")
    dr.polygon([(250,90),(263,76),(274,86),(285,76),(298,90),(274,119)],fill=(220,43,82))
    src=root/"word-heart.png";im.save(src);p=ec.open_source(src)[0]
    r=ec.Region([49,42,326,154],"Слово",source_text="WORDS",kind="Реплика",cleanup_model="adaptive",mask_model="hybrid")
    p.regions=[r];win.load(str(src),[p]);win.approve_chapter()
    assert not r.approved,win.apply_errors
    assert "ручная проверка" in win.apply_errors.get(r.region_id,"").casefold()
    assert not send_export(win,root/"heart.zip",[]), "Unreviewed artwork exported"
    # Explicitly selected safe rectangle around the word stays usable.
    p=ec.open_source(src)[0];r=ec.Region([49,42,213,154],"Слово",source_text="WORDS",kind="Реплика",cleanup_model="opencv",mask_model="legacy")
    p.regions=[r];win.load(str(src),[p]);win.approve_chapter()
    assert r.approved and r.approved_patch,(win.apply_errors,r)
    arr=np.array(ec.render_page(p)[0]);orig=np.array(im);heart=np.all(orig==[220,43,82],axis=2)
    assert np.array_equal(arr[heart],orig[heart])
    print("P1-03 unmarked decor blocked, correctly bounded real word accepted PASS")
def actual_cases(win,root,lab,qa):
    import adaptive_bridge as bridge,lama_bridge
    config=mm.settings()
    rootdir=Path(__file__).resolve().parents[2] if not getattr(__import__("sys"),"frozen",False) else lab.parent.parent
    dataA=Path(os.environ["NEON0931_DATA_A"]);dataB=Path(os.environ["NEON0931_DATA_B"]);lite=Path(os.environ["NEON0931_DATA_LITE"])
    def select(data):mm.save_settings(storage=str(data),storage_mode="custom",configured=True,runtime="cuda",selected=[])
    try:
        # True source/contour, both manual LaMa routes require individual review.
        src=qa/"High"/"fixtures"/"manual-gate-source.png";select(dataA)
        for kind in ("polygon","brush"):
            p=ec.open_source(src)[0];reg=ec.Region([80,70,335,168],"Да",kind="Реплика",source_text="LETTER",cleanup_model="adaptive",mask_model="legacy" if kind=="polygon" else "manual",size=27)
            if kind=="polygon":reg.polygon=[[80,70],[335,70],[335,168],[80,168]]
            else:reg.mask_strokes=[{"points":[[110,122],[250,122]],"radius":18,"erase":False}]
            p.regions=[reg];win.load(str(src),[p]);calls=[];fn=lama_bridge.restore
            def track(a,m,mode):calls.append(mode);return fn(a,m,mode)
            with patch.object(lama_bridge,"restore",side_effect=track):
                win.approve_chapter()
            assert calls and not reg.approved and ec.requires_visual_review([win.apply_errors[reg.region_id]]),(kind,calls,win.apply_errors)
            win.reg_list.setCurrentRow(0);win.approve.setChecked(True);win.apply_region()
            assert reg.approved and reg.approved_patch
        print("P1-02 real Anime-LaMa polygon/brush: batch refuses 2/2; individual pins 2/2")
        # Previous negative cases, including no letters.
        for key,b in [("N01",[76,75,312,166]),("N02",[76,75,312,166])]:
            src=qa/"High"/"fixtures"/key/"input.png";p=ec.open_source(src)[0];r=ec.Region(b,"Да",source_text="LOOK!",kind="Реплика",cleanup_model="adaptive",mask_model="hybrid")
            p.regions=[r];win.load(str(src),[p]);win.approve_chapter();assert not r.approved,(key,win.apply_errors)
        # N04 has no characters at all: prior automatic wipe of the dot pattern.
        src=lab/"CleanerLab_20261227"/"Stage2"/"negative_extra"/"N04"/"input.png"
        p=ec.open_source(src)[0];r=ec.Region([25,25,375,215],"Тест",source_text="",kind="Реплика",cleanup_model="adaptive",mask_model="hybrid")
        p.regions=[r];win.load(str(src),[p]);win.approve_chapter()
        assert not r.approved and not send_export(win,root/"raster.zip",[]),win.apply_errors
        print("P1-03 false dialogue raster blocked")
        # Reproduce all 3 real residuals in original neighbourhood.
        B=lab/"Benchmark Blue Archive";ann=json.loads((B/"blue_archive_ru_draft.json").read_text(encoding="utf-8-sig"))
        for pn,idx in [(5,2),(16,1),(17,1)]:
            rs=[z for z in ann if z["page"]==pn];ip=B/f"4-Koma_EP{pn}.webp";im=Image.open(ip).convert("RGB")
            regs=[ec.Region(z["box"],kind=z["kind"],source_text=z.get("source",""),text=z["text"] if j+1==idx else "",approved=False,cleanup_model="adaptive",mask_model="hybrid",mask_expand=0) for j,z in enumerate(rs)]
            p=ec.Page(ip.name,im,regs,protected_boxes=[z["box"] for z in rs if z["kind"]=="Звук"])
            win.load(str(ip),[p]);win.approve_chapter()
            assert not regs[idx-1].approved,(pn,idx,win.apply_errors)
            assert not send_export(win,root/f"residue-{pn}.zip",[])
        print("P1-03 eyes 2/2; P1-04 Japanese residues 3/3 blocked before ZIP")
        # Actual SAM approval, switch Data paths / unavailable model. Render must
        # stay pixel-exact, with no neural invocation after acceptance.
        stage=lab/"CleanerLab_20261227"/"Stage2";src=stage/"cases"/"GT03-01"/"input.png"
        source_pinned=os.environ.get("NEON0931_PINNED_PROJECT")
        if source_pinned:
            # GPU is occupied by another application. Reopen the real v5 project
            # approved by the source QA and verify from the packaged renderer
            # *without* allocating a GPU or requiring any original model.
            project=Path(source_pinned);select(dataA)
            with patch.object(QFileDialog,"getOpenFileName",return_value=(str(project),"")),patch.object(win,"confirm_switch",return_value=True):win.open_project()
            r=win.pages[0].regions[0];assert r.approved and r.approved_patch
            base=zip_rgb(project.parent/"sam-A.zip")
            with patch("adaptive_cleaner.execute",side_effect=AssertionError("approved export must not infer")):
                A=root/"sam-A.zip";assert send_export(win,A,[]) and zip_rgb(A)==base
        else:
            select(dataA);p=ec.open_source(src)[0];r=ec.Region([0,0,p.image.width,p.image.height],"Тест",source_text="No way back",kind="Название",force=True,cleanup_model="adaptive",mask_model="hybrid",size=15,size_mode="fixed",outline=True)
            p.regions=[r];win.load(str(src),[p]);win.reg_list.setCurrentRow(0);win.approve.setChecked(True);sam_calls=[];real_sam=bridge.sam_mask
            def track_sam(im):
                mask=real_sam(im);sam_calls.append(int(mask.sum()));return mask
            with patch.object(bridge,"sam_mask",side_effect=track_sam):win.apply_region()
            assert r.approved and r.approved_patch and sam_calls,(win.apply_errors,sam_calls,r)
            A=root/"sam-A.zip";assert send_export(win,A,[])
            base=zip_rgb(A);project=root/"sam-pinned.json"
            with patch.object(QFileDialog,"getSaveFileName",return_value=(str(project),"")):win.save_project()
        with patch("adaptive_cleaner.execute",side_effect=AssertionError("approved export must not infer")):
            for label,data in (("no-SAM",dataB),("no-models",mkdir(root/"empty_models")),("restored",dataA)):
                select(data)
                with patch.object(QFileDialog,"getOpenFileName",return_value=(str(project),"")),patch.object(win,"confirm_switch",return_value=True):win.open_project()
                f=root/(label+".zip");assert send_export(win,f,[]) and zip_rgb(f)==base,label
        # Migration of the previous approved but unsigned model-dependent project.
        _,old=ec.load_project(qa/"Medium"/"approved_route_change"/"Утверждено.json")
        try:ec.export_zip(old,root/"old-unsigned-route.zip")
        except ValueError:pass
        else:raise AssertionError("Old unsigned model-dependent approval exported")
        print("P1-01 real A/B/A and no weights: approved PNG/ZIP RGB identical; legacy missing raster requires review")
        # P2 manual fills must not require LaMa.
        select(lite);src=qa/"Medium"/"edge_final_093"/"исходник.png"
        for bg in ("white","black"):
            p=ec.open_source(src)[0];r=ec.Region([20,15,245,145],"Проба",kind="Название",source_text="WORDS",background=bg,mask_model="manual",cleanup_model="adaptive",outline=True,mask_strokes=[{"points":[[53,67],[150,70]],"radius":7,"erase":False}])
            p.regions=[r];win.load(str(src),[p]);win.reg_list.setCurrentRow(0);win.approve.setChecked(True);win.apply_region()
            assert r.applied and r.approved and r.approved_patch,(bg,win.apply_errors)
            tile,errors=ec.render_page(p,mode="clean")
            assert not errors,errors
            bx=ec.normalized_box(r.box,p.image);mask=ec.stroke_mask(r.mask_strokes,bx,np.zeros((bx[3]-bx[1],bx[2]-bx[0]),np.uint8))>0
            before=np.array(p.image);after=np.array(tile);full=np.zeros(before.shape[:2],bool);full[bx[1]:bx[3],bx[0]:bx[2]]=mask
            assert np.array_equal(before[~full],after[~full])
            assert np.all(after[full]==(255 if bg=="white" else 0))
        print("P2-01 actual GUI Lite manual white/black 2/2, exact brush pixels")
        # P2 CTM corrupted local offline copy, repair and verify cached state.
        from adaptive_cleaner import ctm_mask
        work=mkdir(root/"model_copy"/"models");f=work/"comic-text-mask.onnx";orig=dataA/"models"/f.name
        shutil.copy2(orig,f);select(work.parent)
        cm=Image.open(stage/"cases"/"GT03-01"/"input.png").convert("RGB")
        expected=ctm_mask(cm);size=f.stat().st_size
        with f.open("r+b") as ft:ft.write(b"\\x00"*4096)
        assert f.stat().st_size==size and not mm.installed("ctm") and mm.model_status("ctm")=="corrupt"
        try:ctm_mask(cm)
        except RuntimeError as err:assert "повреждён" in str(err)
        else:raise AssertionError("stale CTM session reused")
        shutil.copy2(orig,f)
        assert mm.installed("ctm") and np.array_equal(expected,ctm_mask(cm))
        print("P2-02 damaged same-length CTM rejected, repaired copy reloaded exactly")
    finally:
        bridge._stop();mm.save_settings(**config)
def run(win):
    assert ct.VERSION in ("0.9.3.1","0.9.3.2","0.9.3.3","0.9.3.4","0.1.0")
    output=os.environ.get("NEON0931_OUTPUT")
    with tempfile.TemporaryDirectory(prefix="neon931-") as tmp:
        root=mkdir(Path(output)) if output else Path(tmp)
        with patch.object(QMessageBox,"question",side_effect=yes),patch.object(QMessageBox,"information",side_effect=inform):
            check_pinned(win,root);check_ambiguous(win,root)
            if os.environ.get("NEON0931_QA"):
                actual_cases(win,root,Path(os.environ["NEON0931_LAB"]),Path(os.environ["NEON0931_QA"]))
        report={"passed":True,"actual_cases":bool(os.environ.get("NEON0931_QA")),"version":ct.VERSION}
        if output:(root/"summary.json").write_text(json.dumps(report,indent=2),encoding="utf8")
        print(report,flush=True)
    return 0
if __name__=="__main__":
    from manga_studio import Window
    app=QApplication.instance() or QApplication([]);raise SystemExit(run(Window()))
