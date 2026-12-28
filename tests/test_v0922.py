"""0.9.2.2: production Window entrypoints, independent QA Z/V/I regressions."""
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw,ImageFont
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox,QGraphicsPixmapItem
import editor_core as ec
import chapter_tools as ct
import copy,csv,hashlib,io,json,tempfile,zipfile

def pixels(path):
    with Image.open(path) as im:return im.convert("RGB").tobytes()

def zip_pixels(path,n=1):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        return pixels(io.BytesIO(z.read(f"{n:03}.png")))

def canvas(win,mode):
    win.set_preview_mode(mode);QApplication.processEvents()
    pixmaps=[i.pixmap() for i in win.view.scene().items() if isinstance(i,QGraphicsPixmapItem)]
    assert len(pixmaps)==1
    im=pixmaps[0].toImage().convertToFormat(__import__("PySide6.QtGui",fromlist=["QImage"]).QImage.Format.Format_RGB888)
    return b"".join(bytes(im.constBits()[y*im.bytesPerLine():y*im.bytesPerLine()+im.width()*3]) for y in range(im.height()))

def run(win):
    assert ct.VERSION in ("0.9.2.2","0.9.3","0.9.3.1","0.9.3.2","0.9.3.3","0.9.3.4","0.1.0")
    with tempfile.TemporaryDirectory(prefix="neon0922-") as directory:
        root=Path(directory);a=root/"001.png";b=root/"002.png";c=root/"different.png"
        im=Image.new("RGB",(566,310),"white");ImageDraw.Draw(im).text((160,120),"ORIGINAL",fill="black",font=ImageFont.truetype("arial.ttf",40))
        im.save(a);im.save(b);im.putpixel((0,0),(0,128,255));im.save(c)
        source_hashes={p:hashlib.sha256(p.read_bytes()).digest() for p in (a,b,c)}
        errors=[];asks=[]
        def gui_export(key,expected,summary=1):
            errors.clear();zip_path=root/(key+".zip");png_path=root/(key+".png")
            questions=[]
            def yes(*args,**kw):
                questions.append(args[2]);return QMessageBox.StandardButton.Yes
            with patch.object(QFileDialog,"getSaveFileName",return_value=(str(zip_path),"")),patch.object(QMessageBox,"question",side_effect=yes):
                win.export()
            with patch.object(QFileDialog,"getSaveFileName",return_value=(str(png_path),"")):win.export_page()
            assert not errors,errors
            assert len(questions)==1 and f"{summary} утверждённых" in questions[0],questions
            assert zip_path.is_file() and png_path.is_file()
            assert zip_pixels(zip_path)==pixels(png_path)==expected
        def persist(key):
            f=root/(key+".json")
            with patch.object(QFileDialog,"getSaveFileName",return_value=(str(f),"")):win.save_project()
            with patch.object(QFileDialog,"getOpenFileName",return_value=(str(f),"")),patch.object(win,"confirm_switch",return_value=True):win.open_project()
            assert not errors,errors
        def do_import(key,rows,accept=False):
            f=root/key; errors.clear();asks.clear()
            if key.endswith(".txt"):f.write_text(rows,encoding="utf-8")
            elif key.endswith(".csv"):
                keys=list(dict.fromkeys(k for row in rows for k in row))
                with f.open("w",encoding="utf-8",newline="") as stream:
                    writer=csv.DictWriter(stream,fieldnames=keys);writer.writeheader()
                    writer.writerows([{k:json.dumps(v,ensure_ascii=False) if isinstance(v,list) else v for k,v in row.items()} for row in rows])
            else:f.write_text(json.dumps(rows,ensure_ascii=False),encoding="utf-8")
            def answer(msg):
                asks.append(msg.detailedText())
                return QMessageBox.StandardButton.Yes if accept else QMessageBox.StandardButton.No
            with patch.object(QFileDialog,"getOpenFileName",return_value=(str(f),"")),patch.object(QMessageBox,"exec",answer):win.import_text()
        def seed(paths):
            pages=[ec.open_source(path)[0] for path in paths]
            for p in pages:p.regions=[ec.Region([40,40,520,250],source_text="OK",background="white",size=38,size_mode="fixed")]
            win.load(str(paths[0]),pages)
            return pages
        with patch.object(win,"error",side_effect=lambda err:errors.append(str(err))),patch.object(QMessageBox,"information",return_value=QMessageBox.StandardButton.Ok),patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes):
            p=seed([a])[0];win.reg_list.setCurrentRow(0);win.text.setPlainText("Принято");win.approve.setChecked(True);win.apply_region()
            r=p.regions[0];assert r.approved and r.applied
            accepted,w=ec.render_page(p);assert not w,w;accepted=accepted.tobytes()
            assert canvas(win,"translated")==accepted
            gui_export("accepted",accepted)
            win.text.setPlainText("Черновик");assert r.saved_approved and not r.approved
            assert canvas(win,"translated")==accepted;gui_export("typed",accepted)
            persist("draft-project");r=win.pages[0].regions[0];assert r.saved_approved
            assert canvas(win,"translated")==accepted;gui_export("reopened",accepted)
            win.reg_list.setCurrentRow(0);win.approve.setChecked(False);win.apply_region()
            assert r.applied and not r.approved and r.saved_approved
            assert win.view_mode=="drafts" and win.preview_select.currentData()=="drafts"
            draft=canvas(win,"drafts");assert draft!=accepted
            assert canvas(win,"translated")==accepted;gui_export("applied",accepted)
            persist("applied-project");assert canvas(win,"translated")==accepted;gui_export("applied-reopened",accepted)
            win.reg_list.setCurrentRow(0);win.approve.setChecked(True);win.apply_region()
            r=win.pages[0].regions[0];assert r.approved and r.applied and not r.saved_approved
            assert canvas(win,"translated")==draft;gui_export("new-approved",draft)
            print("Z/V actual GUI: typed, reopen, Apply, draft/accepted screen, PNG, ZIP, new approval PASS")
            # Only one approved empty plaque: guard and GUI export must not require nonempty text.
            p=seed([a])[0];r=p.regions[0];r.kind=ec.BLOCK_KIND;r.text="";r.approved=True;r.applied=True;r.cleanup_model="lama"
            # Deterministic restoration stub isolates the GUI guard from the model;
            # real restoration is separately exercised by --block/--lama-smoke-test.
            with patch.object(ec,"restore_block",side_effect=lambda page,reg,box:Image.new("RGB",(box[2]-box[0],box[3]-box[1]),"white")):
                cap={};expected,w=ec.render_page(p,preview=True,region_ids={r.region_id},capture_approval=cap);assert not w,w
                r.approved_patch=cap[r.region_id]
                assert canvas(win,"translated")==expected.tobytes();gui_export("empty-plaque",expected.tobytes())
                persist("plaque-project");gui_export("empty-plaque-reopened",expected.tobytes())
            print("Z empty approved plaque GUI/ZIP/PNG with isolated restore PASS")
            # Full ID with reordered pages and repeated pixels (same SHA, distinct names).
            ps=seed([a,b]);packet=ec.export_translation_rows(ps)
            packet[0]["text"]="Море";packet[1]["text"]="Лес"
            win.page_list.setCurrentRow(1);win.move_page(-1)
            do_import("stable.json",packet,True)
            assert not errors and not asks and [p.regions[0].text for p in win.pages]==["Лес","Море"]
            do_import("stable-repeat.json",packet,True)
            assert not errors and not asks
            win.approve_chapter();assert all(p.regions[0].approved for p in win.pages)
            first,second=[ec.render_page(p)[0].tobytes() for p in win.pages];assert first!=second
            gui_export("twins-approved",first,2)
            assert zip_pixels(root/"twins-approved.zip",2)==second
            bad=copy.deepcopy(packet);bad[0]["region_id"]=bad[1]["region_id"];bad[0]["text"]="Подмена"
            do_import("bad.json",bad,True);assert errors and not asks
            assert [ec.render_page(p)[0].tobytes() for p in win.pages]==[first,second]
            errors.clear();persist("twins-approved-project");gui_export("twins-reopened",first,2)
            assert zip_pixels(root/"twins-reopened.zip",2)==second
            # Both deletion directions and both file formats, including exact old boxes without IDs.
            for deleted in (0,1):
                for ext in ("json","csv"):
                    ps=seed([a,b]);packet=ec.export_translation_rows(ps);record=packet[deleted];record["text"]="Чужой"
                    win.remove_pages([deleted]); survivor=win.pages[0]
                    before=copy.deepcopy(ec.serialize(win.source,win.pages));undo=list(win.undo);dirty=win.dirty
                    do_import(f"id-{deleted}.{ext}",[record],True)
                    assert errors and not asks and ec.serialize(win.source,win.pages)==before
                    weak={k:v for k,v in record.items() if k not in ("region_id","region","original")}
                    do_import(f"pixel-{deleted}.{ext}",[weak],True)
                    assert errors and not asks and ec.serialize(win.source,win.pages)==before and win.undo==undo and win.dirty==dirty
                    assert not survivor.regions[0].text
            print("I pixel-twin deletion both directions JSON/CSV + strict conflicting IDs PASS")
            # Different source images sharing OCR/geometry: explicit actual destination or no mutation.
            for deleted in (0,1):
                for ext in ("json","csv"):
                    ps=seed([a,c]);record=dict(page=deleted+1,region=1,original="OK",box=ps[deleted].regions[0].box,text="Чужой")
                    win.remove_pages([deleted]);before=copy.deepcopy(ec.serialize(win.source,win.pages));undo=list(win.undo);dirty=win.dirty
                    do_import(f"ocr-{deleted}.{ext}",[record],False)
                    assert len(asks)==1 and win.pages[0].name in asks[0] and "Чужой" in asks[0] and not errors
                    assert ec.serialize(win.source,win.pages)==before and win.undo==undo and win.dirty==dirty
                    try:ec.import_translations([record],win.pages)
                    except ValueError:pass
                    else:raise AssertionError("Raw weak mapping accepted")
                    # An intentional manually confirmed legacy repair is still possible.
                    do_import(f"ocr-confirm-{deleted}.{ext}",[record],True)
                    assert len(asks)==1 and not errors and win.pages[0].regions[0].text=="Чужой" and not win.pages[0].regions[0].approved
            print("I different-page common OCR+box both directions JSON/CSV refuse/mapping-confirm PASS")
            # Same raster, no region ID, correct current name: ask before mapping.
            ps=seed([a,b]);record=ec.export_translation_rows(ps)[1];record.pop("region_id");record["text"]="Подтверждённое назначение"
            do_import("weak-valid.json",[record],False);assert asks and not errors and not ps[1].regions[0].text
            do_import("weak-confirmed.json",[record],True);assert asks and not errors and ps[1].regions[0].text==record["text"]
            # Separate TXT ledgers and exact retry on identical pages.
            ps=seed([a,b]);win.page_list.setCurrentRow(0);do_import("twins.txt","Текст",True);assert asks and not errors
            do_import("twins-copy.txt","Текст",True);assert errors and not asks
            win.page_list.setCurrentRow(1);do_import("twins.txt","Текст",True);assert asks and not errors and len(ps[0].txt_imports)==len(ps[1].txt_imports)==1
            persist("txt-twins");win.page_list.setCurrentRow(0);do_import("twins-replay.txt","Текст",True);assert errors and not asks
            assert source_hashes=={p:hashlib.sha256(p.read_bytes()).digest() for p in (a,b,c)}
            print("E+A full IDs, approved twins pixels, repeated TXT isolated/reopen, originals intact PASS")
    return 0
if __name__=="__main__":
    from manga_studio import Window
    app=QApplication([]);win=Window();win.show();app.processEvents();raise SystemExit(run(win))
