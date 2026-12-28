"""0.9.2.1: independent QA P1 production entry-point regressions."""
from pathlib import Path
from unittest.mock import patch
import copy, json, io, hashlib, tempfile, zipfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox
import editor_core as ec
import chapter_tools as ct

def must_fail(fn):
    try:fn()
    except (ValueError,ec.ImportCancelled):return
    raise AssertionError("Unsafe operation accepted")

def zip_pixels(path,n=1):
    with zipfile.ZipFile(path) as z:
        with Image.open(io.BytesIO(z.read(f"{n:03}.png"))) as im:return im.convert("RGB").tobytes()

def run(win):
    assert ct.VERSION in ("0.9.2.1","0.9.2.2","0.9.3","0.9.3.1","0.9.3.2","0.9.3.3","0.9.3.4","0.1.0")
    with tempfile.TemporaryDirectory(prefix="neon0921-") as d:
        root=Path(d);src=root/"one.png";src2=root/"two.png"
        im=Image.new("RGB",(500,300),"#c9e6ef")
        ImageDraw.Draw(im).text((90,95),"ORIGINAL",font=ImageFont.truetype("arialbd.ttf",40),fill="black")
        im.save(src);im.putpixel((0,0),(255,0,0));im.save(src2)
        hashes=[hashlib.sha256(f.read_bytes()).digest() for f in (src,src2)]
        p=ec.open_source(src)[0];r=ec.Region([45,50,455,240],"Уже готово",force=True,approved=True,applied=True);p.regions=[r]
        cap={};_,errors=ec.render_page(p,preview=True,region_ids={r.region_id},capture_approval=cap);assert not errors,errors
        r.approved_patch=cap[r.region_id]
        win.load(str(src),[p]);win.reg_list.setCurrentRow(0)
        base,w=ec.render_page(p);assert not w,w
        old=copy.deepcopy(r)
        # 01: exact reproduction changing kind then declining confirmation.
        win.kind.setCurrentText(ec.BLOCK_KIND);win.approve.setChecked(True)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.No):win.apply_region()
        assert r==old,(r,old)
        ec.export_zip([p],root/"decline.zip");assert zip_pixels(root/"decline.zip")==base.tobytes()
        print("P1-01 cancel block, export retained PASS")
        # 02: typing alone does not remove accepted result; empty/oversize CTD fails without applying.
        win.text.setPlainText("Новый черновик");assert r.text=="Новый черновик" and not r.approved and r.saved_approved
        assert ec.render_page(p)[0].tobytes()==base.tobytes()
        for value in (0,255):
            win.mask_model.setCurrentIndex(win.mask_model.findData("ctd"));win.mask_expand.setValue(4);win.approve.setChecked(True)
            with patch("ctd_adapter.glyph_mask",side_effect=lambda crop:np.full((crop.height,crop.width),value,np.uint8)):win.apply_region()
            assert r.saved_approved and not r.approved and not r.applied and r.text=="Новый черновик"
            assert r.region_id in win.apply_errors
            assert ec.render_page(p)[0].tobytes()==base.tobytes()
        target=root/"project.json";target.write_text(json.dumps(ec.serialize(str(src),[p]),ensure_ascii=False),encoding="utf-8")
        _,pages=ec.load_project(target);rr=pages[0].regions[0]
        assert rr.text=="Новый черновик" and rr.saved_approved and rr.saved_approved["text"]=="Уже готово"
        ec.export_zip(pages,root/"draft.zip");assert zip_pixels(root/"draft.zip")==base.tobytes()
        # Successful approval replaces previous revision; preview before approval remains separate.
        win.load(str(src),pages);win.reg_list.setCurrentRow(0);win.mask_model.setCurrentIndex(win.mask_model.findData("legacy"));win.force.setChecked(True);win.approve.setChecked(True)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes):win.apply_region()
        assert rr.approved and rr.applied and rr.saved_approved is None,(rr,win.apply_errors)
        final,w=ec.render_page(pages[0]);assert not w and final.tobytes()!=base.tobytes()
        ec.export_zip(pages,root/"new.zip");assert zip_pixels(root/"new.zip")==final.tobytes()
        print("P1-02 typing, rejected CTD, project reopen, ZIP and approved replacement PASS")
        # 03: removed page, legacy JSON and CSV positional data are never silently applied.
        pa,pb=ec.open_source(src)[0],ec.open_source(src2)[0]
        pa.regions=[ec.Region([40,40,460,240],source_text="first")];pb.regions=[ec.Region([40,40,460,240],source_text="second")]
        stable=ec.export_translation_rows([pa,pb])[0];stable["text"]="Чужой"
        win.load(str(src),[pa,pb])
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes):win.remove_pages([0])
        assert win.pages==[pb]
        for suffix,body in (("json",json.dumps([{"page":1,"text":"Чужой"}],ensure_ascii=False)),("csv","page,text\n1,Чужой\n")):
            f=root/f"wrong.{suffix}";f.write_text(body,encoding="utf-8")
            asked=[]
            def reject(entries):
                asked.extend(entries);assert not pb.regions[0].text;return False
            with patch.object(QFileDialog,"getOpenFileName",return_value=(str(f),"")),patch.object(win,"confirm_import_mapping",side_effect=reject):win.import_text()
            assert asked and "two.png" in asked[0] and not pb.regions[0].text
        must_fail(lambda:ec.import_translations([stable],[pb]))
        must_fail(lambda:ec.import_translations([{"page":1,"text":"Чужой"}],[pb]))
        assert not pb.regions[0].text
        print("P1-03 deleted page JSON/CSV confirmation, stable-ID rejection, raw API rejection PASS")
        # 04: repeat TXT is rejected even after reopening; blank middle line preserves position.
        p=ec.open_source(src)[0];p.regions=[ec.Region([20+150*i,60,150+150*i,170]) for i in range(3)]
        win.load(str(src),[p]);f=root/"one.txt";f.write_text("Раз\n",encoding="utf-8")
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(f),"")),patch.object(win,"confirm_import_mapping",return_value=True):win.import_text()
        assert [x.text for x in p.regions]==["Раз","",""] and len(p.txt_imports)==1
        for i in range(2):
            errors=[]
            with patch.object(QFileDialog,"getOpenFileName",return_value=(str(f),"")),patch.object(win,"error",side_effect=lambda e:errors.append(str(e))),patch.object(win,"confirm_import_mapping",return_value=True):win.import_text()
            assert errors and "уже импортирован" in errors[0] and [x.text for x in p.regions]==["Раз","",""]
            target.write_text(json.dumps(ec.serialize(str(src),[p])),encoding="utf-8");_,ps=ec.load_project(target);p=ps[0];win.load(str(src),ps)
        p=ec.open_source(src)[0];p.regions=[ec.Region([20+150*i,60,150+150*i,170]) for i in range(3)];win.load(str(src),[p])
        f.write_text("Первый\n\nТретий\n",encoding="utf-8")
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(f),"")),patch.object(win,"confirm_import_mapping",return_value=True):win.import_text()
        assert [x.text for x in p.regions]==["Первый","","Третий"],[x.text for x in p.regions]
        win.undo_action();assert [x.text for x in p.regions]==["","",""] and not p.txt_imports
        print("P1-04 replay/resume, blank slots, undo and stored fingerprint PASS")
        # 05: repeated rasters are different pages; exact re-add is suppressed.
        archive=root/"repeat.zip"
        with zipfile.ZipFile(archive,"w") as z:
            for i,f in enumerate((src,src2,src,src2),1):z.writestr(f"{i:02}.png",f.read_bytes())
        h=hashlib.sha256(archive.read_bytes()).digest()
        with patch.object(QFileDialog,"getOpenFileNames",return_value=([str(archive)],"")),patch.object(win,"confirm_switch",return_value=True):win.open_file()
        assert len(win.pages)==4
        win.append_paths([str(archive)]);assert len(win.pages)==4
        target.write_text(json.dumps(ec.serialize(str(archive),win.pages)),encoding="utf-8");_,ps=ec.load_project(target);assert len(ps)==4
        ec.export_zip(ps,root/"repeated.zip")
        with zipfile.ZipFile(root/"repeated.zip") as z:assert z.namelist()==["001.png","002.png","003.png","004.png"]
        assert zip_pixels(root/"repeated.zip",1)==zip_pixels(root/"repeated.zip",3) and zip_pixels(root/"repeated.zip",2)==zip_pixels(root/"repeated.zip",4)
        assert hashes==[hashlib.sha256(f.read_bytes()).digest() for f in (src,src2)] and h==hashlib.sha256(archive.read_bytes()).digest()
        print("P1-05 duplicate rasters 4/4 opened/reopened/exported; sources intact PASS")
    return 0
if __name__=="__main__":
    from manga_studio import Window
    app=QApplication([]);win=Window();win.show();app.processEvents();raise SystemExit(run(win))
