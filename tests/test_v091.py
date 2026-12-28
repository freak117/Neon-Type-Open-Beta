"""0.9.1: regression guards through production Window and renderer."""
import copy, hashlib, io, json, os, sys, tempfile, zipfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageDraw, ImageFont
import numpy as np
from PySide6.QtWidgets import QMessageBox
import editor_core as ec
import model_manager as mm
import chapter_tools as ct

def run(win):
    assert ct.VERSION in ("0.9.1","0.9.2","0.9.2.1","0.9.2.2","0.9.3","0.9.3.1","0.9.3.2","0.9.3.3","0.9.3.4","0.1.0")
    with tempfile.TemporaryDirectory(prefix="neon091-") as directory:
        root=Path(directory)
        files=[]
        for i in range(3):
            im=Image.new("RGB",(500,300),"#c9e6ef")
            ImageDraw.Draw(im).text((90,95),"ORIGINAL",font=ImageFont.truetype("arialbd.ttf",40),fill="black")
            im.putpixel((0,0),(i+1,0,0));f=root/f"{i+1}.png";im.save(f);files.append(f)
        hashes=[hashlib.sha256(f.read_bytes()).hexdigest() for f in files]
        pages=ec.append_sources([],files)
        for i,p in enumerate(pages):
            p.regions=[ec.Region([45,50,455,240],f"Текст {i+1}",force=True,cleanup_model="opencv",source_text="ORIGINAL",approved=True)]
            p.regions[0].applied=True
            cap={};_,errs=ec.render_page(p,preview=True,region_ids={p.regions[0].region_id},capture_approval=cap);assert not errs,errs
            p.regions[0].approved_patch=cap[p.regions[0].region_id]
        p=pages[0];r=p.regions[0];win.load(str(files[0]),pages)
        win.reg_list.setCurrentRow(0)
        base,w=ec.render_page(p);assert not w,w
        old=copy.deepcopy(r)
        # Exact failure modes produced by real glyph_mask boundary instead of
        # mocking the GUI or renderer. A force=True crop cannot take flat-panel shortcut.
        for value in (0,255):
            win.mask_model.setCurrentIndex(win.mask_model.findData("ctd"));win.mask_expand.setValue(4)
            with patch("ctd_adapter.glyph_mask",side_effect=lambda crop:np.full((crop.height,crop.width),value,np.uint8)):
                win.apply_region()
            assert r==old,(r,old)
            assert "Последний успешный результат сохранён" in win.apply_errors[r.region_id],win.apply_errors
            assert win.preview and win.view_mode=="translated"
            assert win.text.toPlainText()==old.text and win.mask_model.currentData()==old.mask_model
            rendered,w=ec.render_page(p);assert not w and rendered.tobytes()==base.tobytes(),w
        z=root/"safe.zip";ec.export_zip(pages,z)
        with zipfile.ZipFile(z) as f:
            with Image.open(io.BytesIO(f.read("001.png"))) as got:assert got.convert("RGB").tobytes()==base.tobytes()
        file=root/"project.json";file.write_text(json.dumps(ec.serialize(str(files[0]),pages)),encoding="utf-8")
        _,reopened=ec.load_project(file);assert reopened[0].regions[0]==old
        out,w=ec.render_page(reopened[0]);assert not w and out.tobytes()==base.tobytes()
        win.undo_action();assert win.pages[0].regions[0]==old
        print("CTD empty/oversize rollback, visible translation, undo, ZIP, reopen PASS")
        # Page index stability and no source mutation. Confirm only the test dialog.
        win.load(str(files[0]),reopened)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes):
            win.page_list.setCurrentRow(1);win.remove_selected_pages()
            assert [q.regions[0].text for q in win.pages]==["Текст 1","Текст 3"]
            assert win.idx==1 and win.pages[win.idx].name==files[2].name
            win.busy=True;win.remove_pages([0]);assert len(win.pages)==2;win.busy=False
            file.write_text(json.dumps(ec.serialize(str(files[0]),win.pages)),encoding="utf-8")
            _,remaining=ec.load_project(file);assert [q.regions[0].text for q in remaining]==["Текст 1","Текст 3"]
            z=root/"remaining.zip";ec.export_zip(remaining,z)
            with zipfile.ZipFile(z) as f:assert f.namelist()==["001.png","002.png"]
            win.undo_action();assert len(win.pages)==3
            win.remove_pages([0,2]);assert [q.name for q in win.pages]==[files[1].name]
            win.undo_action();assert len(win.pages)==3
            win.clear_pages();assert not win.pages and win.page_list.count()==0 and win.reg_list.count()==0 and not win.view.scene().items()
            file.write_text(json.dumps(ec.serialize(str(files[0]),win.pages)),encoding="utf-8")
            _,empty=ec.load_project(file);assert empty==[]
            win.undo_action();assert len(win.pages)==3
            win.clear_pages();win.append_paths([files[0]]);assert len(win.pages)==1
            win.undo_action();assert len(win.pages)==0
            win.undo_action();assert len(win.pages)==3
        assert hashes==[hashlib.sha256(f.read_bytes()).hexdigest() for f in files]
        print("Remove middle/first/last/multi/all, busy guard, reorder index, reopen/ZIP, undo and original SHA PASS")
        # Fixed, auto and bounded sizes plus independent horizontal/vertical position.
        layout=ec.Region([0,0,350,240],"Строка один\nСтрока два",size=36,size_mode="fixed")
        coords=[]
        for val in ("top","center","bottom"):
            layout.valign=val
            a=ec.choose_text(layout.text,350,240,layout);assert a and a[0].size==36
            coords.append(a[2][1])
        assert coords[0]<coords[1]<coords[2],coords
        layout.valign="center"; layout.align="right";a=ec.choose_text(layout.text,350,240,layout)
        layout.align="left";b=ec.choose_text(layout.text,350,240,layout)
        assert a[2][0]>b[2][0] and a[2][1]==b[2][1]
        assert ec.choose_text(layout.text,35,25,layout) is None
        layout.size_mode="fit_max";a=ec.choose_text(layout.text,210,100,layout);assert a and a[0].size<=36
        layout.size_mode="auto";a=ec.choose_text(layout.text,350,240,layout);assert a and a[0].size>=36
        layout.polygon=[[10,10],[340,10],[340,100],[200,100],[200,230],[10,230]]
        layout.box=[10,10,340,230];layout.size_mode="fit_max"
        pg=ec.Page("polygon",Image.new("RGB",(350,240),"white"),[layout])
        for valign in ("top","center","bottom"):
            layout.valign=valign;fit=ec.fit_region_text(pg,layout,layout.box);assert fit
            tb,(_,_,pos,_,_,layer)=fit;x,y=tb[0]+pos[0],tb[1]+pos[1]
            shape=ec.shape_mask(layout,tuple(layout.box))>0
            alpha=np.array(layer.getchannel("A"))>0
            assert np.all(shape[y-layout.box[1]:y-layout.box[1]+layer.height,x-layout.box[0]:x-layout.box[0]+layer.width][alpha])
        style=ct.get_style(layout);assert style["valign"]=="bottom" and style["size_mode"]=="fit_max"
        new=ec.Region([0,0,100,100]);ct.apply_style(new,style);assert new.valign=="bottom" and new.size_mode=="fit_max"
        print("Fixed fit refusal, max/auto, vertical/horizontal, concave safe contour, style round-trip PASS")
        # Unit check default/fallback and explicit overrides without touching a real installation.
        binary=root/"Program With Spaces"/"NeonType.exe";binary.parent.mkdir();binary.touch()
        with patch.object(mm,"APP_ROOT",root/"profile"),patch.object(mm,"settings",return_value={}),patch.object(mm.sys,"frozen",True,create=True),patch.object(mm.sys,"executable",str(binary)):
            assert mm.storage_root()==binary.parent/"Data"
            assert mm.storage_root().is_dir()
            with patch.object(mm,"settings",return_value={"storage":str(root/"custom data")}):
                assert mm.storage_root()==root/"custom data"
            with patch.object(mm,"settings",return_value={"configured":True,"storage":str(root/"profile"/"data"),"selected":["rapid"],"runtime":"cuda"}):
                assert mm.storage_root()==binary.parent/"Data" and mm.needs_initial_setup()
            custom=root/"explicit existing";custom.mkdir()
            with patch.object(mm,"settings",return_value={"configured":True,"storage":str(custom),"selected":["rapid"]}):
                assert mm.storage_root()==custom and not mm.needs_initial_setup()
            with patch.object(mm,"settings",return_value={"configured":True,"storage_mode":"default","storage":str(root/"removed installation"/"Data"),"selected":["rapid"]}):
                assert mm.storage_root()==binary.parent/"Data" and mm.needs_initial_setup()
            with patch.object(mm,"settings",return_value={"configured":True,"storage_mode":"default","storage":str(root/"old"/"Data"),"selected":[]}):
                assert not mm.needs_initial_setup()

        bad=root/"Blocked"/"NeonType.exe";bad.parent.mkdir();(bad.parent/"Data").write_text("not directory")
        with patch.object(mm,"APP_ROOT",root/"profile"),patch.object(mm,"settings",return_value={}),patch.object(mm.sys,"frozen",True,create=True),patch.object(mm.sys,"executable",str(bad)):
            assert mm.storage_root()==root/"profile"/"data"
        print("Data nested path, explicit custom path, fallback PASS")
    if os.environ.get("NEON091_REAL_TEST"):
        from tests.test_v091 import real_lab
        real_lab(win)
    print("0.9.1 regression suite PASS")
    return 0

def real_lab(win):
    lab=Path(os.environ["NEON091_REAL_TEST"])
    src=next((lab/"Исходники").glob("Цветная*"));f=src/"color_04.png"
    im=Image.open(f).convert("RGB")
    ref=next(r for r in json.loads((src/"manifest.json").read_text(encoding="utf-8")) if r["id"]=="color_04")["expected_boxes"][4]
    # Original lab regression selects actual detected bounding box of SUUSH.
    def match(b):return max(0,min(b[2],ref[2])-max(b[0],ref[0]))*max(0,min(b[3],ref[3])-max(b[1],ref[1]))/max(1,min((b[2]-b[0])*(b[3]-b[1]),(ref[2]-ref[0])*(ref[3]-ref[1])))>.35
    r=next(r for r in ec.suggest_regions(im) if match(r.box))
    r.text="Шурх";r.kind="Реплика";r.approved=True;r.applied=True;r.cleanup_model="lama";r.mask_model="ctd";r.mask_expand=4;r.force=True
    p=ec.Page("SUUSH lab copy",im,[r],str(f))
    out,errors=ec.render_page(p);assert not errors,errors
    assert out.tobytes()!=im.tobytes()
    win.load(str(f),[p]);win.reg_list.setCurrentRow(0);win.mask_expand.setValue(5)
    previous=copy.deepcopy(r)
    with patch("ctd_adapter.glyph_mask",side_effect=lambda crop:np.zeros((crop.height,crop.width),np.uint8)):
        win.apply_region()
    assert r==previous and "Последний успешный результат сохранён" in win.apply_errors[r.region_id]
    out2,errors=ec.render_page(p);assert not errors and out2.tobytes()==out.tobytes(),errors
    print("SUUSH actual CTD + Big-LaMa, forced empty retry preserves pixels PASS")

if __name__=="__main__":
    from manga_studio import Window
    from PySide6.QtWidgets import QApplication
    app=QApplication.instance() or QApplication([]);raise SystemExit(run(Window()))
