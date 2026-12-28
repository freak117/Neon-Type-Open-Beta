from editor_core import *
from PIL import Image,ImageDraw
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtGui import QFontMetrics
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import io,tempfile,zipfile,hashlib,copy,warnings
import chapter_tools as ct

def fail(fn):
    try:fn()
    except (ValueError,TypeError):return
    raise AssertionError("Operation unexpectedly accepted")

def png(color):
    b=io.BytesIO();Image.new("RGB",(300,200),color).save(b,format="PNG");return b.getvalue()

def run(win):
    im=Image.new("RGB",(300,200),"white")
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);archive=root/"duplicate.zip";project=root/"project.json"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with zipfile.ZipFile(archive,"w") as z:
                z.writestr("folder/a.png",png("white"));z.writestr("folder/a.png",png("yellow"))
        h=hashlib.sha256(archive.read_bytes()).digest()
        pages=open_source(archive);assert len(pages)==2 and pages[0].entry_index!=pages[1].entry_index
        pages[1].regions.append(Region([20,20,180,90],"Вторая"))
        project.write_text(json.dumps(serialize(str(archive),pages)),encoding="utf-8")
        _,loaded=load_project(project)
        assert [p.image.getpixel((0,0)) for p in loaded]==[(255,255,255),(255,255,0)]
        assert loaded[1].regions[0].text=="Вторая"
        out=root/"result.zip";export_zip(loaded,out)
        with zipfile.ZipFile(out) as z:assert decode(z.read("002.png")).getpixel((0,0))==(255,255,0)
        assert hashlib.sha256(archive.read_bytes()).digest()==h
        # Older files with ambiguous ZIP names cannot be safely re-opened.
        old=serialize(str(archive),pages)
        for row in old["pages"]:row.pop("entry_index");row.pop("pixel_sha256")
        project.write_text(json.dumps(old),encoding="utf-8");fail(lambda:load_project(project))
        print("MS01 PASS")
        source=root/"source.png";source.write_bytes(png("white"))
        p=open_source(source)[0];p.regions=[Region([10,10,140,110],"Old",approved=True,applied=True)]
        data=serialize(str(source),[p]);project.write_text(json.dumps(data),encoding="utf-8")
        assert load_project(project)[1][0].regions[0].approved
        source.write_bytes(png("orange"));fail(lambda:load_project(project))
        data["pages"][0].pop("pixel_sha256");project.write_text(json.dumps(data),encoding="utf-8")
        lp=load_project(project)[1][0];assert not lp.regions[0].approved and not lp.regions[0].applied and lp._legacy_unverified
        print("MS02 PASS")
        source.write_bytes(png("white"));p=open_source(source)[0];p.regions=[Region([10,10,140,100],source_text="日本語 · 한국어"),Region([160,10,290,100])]
        win.load(str(source),[p]);win.reg_list.setCurrentRow(0)
        QTest.keyClicks(win.text,"draft123");QApplication.processEvents()
        win.reg_list.setCurrentRow(1);win.reg_list.setCurrentRow(0)
        assert win.text.toPlainText()=="draft123" and p.regions[0].text=="draft123" and win.dirty
        win.reg_list.setCurrentRow(1);win.reg_list.setCurrentRow(0)
        assert win.text.toPlainText()=="draft123"
        print("MS03 PASS")
        rows=export_translation_rows([p]);before=copy.deepcopy([asdict(r) for r in p.regions])
        fail(lambda:import_translations([dict(rows[0],text="A"),dict(rows[0],text="B")],[p]))
        assert [asdict(r) for r in p.regions]==before
        print("MS04 PASS")
        data=serialize(str(source),[p]);data["pages"][0]["regions"][1]["region_id"]=p.regions[0].region_id
        project.write_text(json.dumps(data),encoding="utf-8");fail(lambda:load_project(project))
        q=Page("duplicate",im,[Region([10,10,140,100],"A",approved=True,region_id="same"),Region([160,10,290,100],"B",approved=True,region_id="same")])
        outim,err=render_page(q,region_ids={"same"});assert err and outim.tobytes()==im.tobytes()
        print("MS05 PASS")
        f=root/"translation.JSON";f.write_text(json.dumps([dict(rows[0],text="А")]),encoding="utf-8")
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(f),"JSON")):win.import_text()
        assert p.regions[0].text=="А"
        print("MS06 PASS")
        before=[asdict(r) for r in p.regions]
        fail(lambda:import_translations([dict(rows[0],text=None)],[p]))
        assert [asdict(r) for r in p.regions]==before
        print("MS07 PASS")
        fail(lambda:import_translations([dict(rows[0],text="new"),{"page":1,"region":99,"text":"invalid"}],[p]))
        assert [asdict(r) for r in p.regions]==before
        print("MS08 PASS")
        empty=root/"empty.zip";fail(lambda:export_zip([],empty));assert not empty.exists()
        print("MS09 PASS")
        base=Image.new("RGB",(200,180),"white");ImageDraw.Draw(base).rectangle((50,50,100,100),fill="red")
        c0,m0=restore_text_background(base,(255,255,255),mask_expand=0);c4,m4=restore_text_background(base,(255,255,255),mask_expand=4)
        assert np.count_nonzero(m4)>np.count_nonzero(m0)
        assert np.array_equal(np.asarray(c4)[m4==0],np.asarray(base)[m4==0])
        print("MS10 PASS")
        p.regions[0].approved=p.regions[0].applied=True;win.refresh(0)
        win.set_region_filter("ready");win.select_at(180,30);QApplication.processEvents()
        assert win.reg_list.currentRow()==1 and not win.reg_list.item(1).isHidden() and win.editor_region_id==p.regions[1].region_id
        print("MS11 PASS")
        win.reg_list.setCurrentRow(0);assert win.source_text.toPlainText()=="日本語 · 한국어"
        fm=QFontMetrics(win.source_text.font());assert all(fm.inFontUcs4(n) for n in (0x65e5,0xd55c,0xad6d,0xc5b4))
        print("MS12 PASS")
        win.resize(1080,680);QApplication.processEvents()
        assert win.width()==1080
        for b in win.preview_buttons.values():assert b.width()>=b.fontMetrics().horizontalAdvance(b.text())+12,(b.text(),b.width())
        print("MS13 PASS")
        assert ct.VERSION in win.windowTitle()
        print("MS14 PASS")
        # OCR: exact expected order for vertical columns and for horizontal mixed text.
        def rect(x,y,w,h):return [[x,y],[x+w,y],[x+w,y+h],[x,y+h]]
        a=SimpleNamespace(txts=["左列","中央","右列"],boxes=[rect(0,0,20,100),rect(22,0,20,90),rect(44,0,20,100)])
        assert rapid_reading_order(a)==["右列","中央","左列"]
        h=SimpleNamespace(txts=["日本","語です"],boxes=[rect(0,0,50,22),rect(55,0,60,22)])
        assert rapid_reading_order(h)==h.txts
        z=SimpleNamespace(txts=["い","ホ","い","シ","加","ノ","減に起きて","先輩","!"],boxes=[rect(0,0,22,17),rect(23,0,20,20),rect(0,17,23,21),rect(22,15,21,23),rect(0,33,22,29),rect(24,34,18,22),rect(0,48,27,105),rect(20,50,23,49),rect(23,90,19,24)])
        assert "".join(rapid_reading_order(z))=="ホシノ先輩!いい加減に起きて"
        print("MS15 PASS")
    print("0.8.7: 15/15 targeted regression cases passed")
    return 0
if __name__=="__main__":
    from manga_studio import Window
    app=QApplication([]);w=Window();w.show();app.processEvents();raise SystemExit(run(w))
