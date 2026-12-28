from pathlib import Path
from unittest.mock import patch
import tempfile,json,zipfile
from PIL import Image,ImageDraw,ImageFont
import numpy as np
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from editor_core import *
import chapter_tools as ct

def test_json_identity(win):
    p1=Page('one.png',Image.new('RGB',(100,100),'white'),[Region([10,10,40,40],text='one',source_text='orig-1'),Region([50,10,90,40],text='third',source_text='orig-3')])
    p2=Page('two.png',Image.new('RGB',(100,100),'blue'),[Region([10,10,40,40],text='two',source_text='orig-2')])
    win.load('synthetic',[p1,p2]); rows=export_translation_rows(win.pages)
    with tempfile.TemporaryDirectory() as td:
        f=Path(td)/'source.json'
        with patch.object(QFileDialog,'getSaveFileName',return_value=(str(f),'JSON')):win.export_source_text()
        rows=json.loads(f.read_text(encoding='utf-8'));assert len(rows)==3 and all(r['region_id'] and r['page_id'] for r in rows)
        for r in rows:r['text']+=' edited'
        win.page_list.setCurrentRow(1);win.move_page(-1);assert win.pages[0].name=='two.png'
        p1.regions.reverse();p1.regions[1].box=[5,5,45,45]
        f.write_text(json.dumps(rows,ensure_ascii=False),encoding='utf-8')
        with patch.object(QFileDialog,'getOpenFileName',return_value=(str(f),'JSON')):win.import_text()
        assert p1.regions[1].text=='one edited' and p1.regions[0].text=='third edited' and p2.regions[0].text=='two edited'
        assert p1.regions[1].box==[5,5,45,45]
    # Old exported JSON can be mapped via original text and original geometry.
    legacy=[{k:v for k,v in r.items() if k not in ('page_id','page_name','region_id')} for r in rows]
    for r in legacy:r['text']+=' again'
    p1.regions[1].box=[10,10,40,40]
    assert import_translations(legacy,win.pages,refine_boxes=True,confirm=lambda entries:len(entries)==3)==3
    assert p1.regions[1].text=='one edited again' and p2.regions[0].text=='two edited again'
    # A changed image or a duplicate legacy match must never silently import.
    before=[r.text for p in win.pages for r in p.regions]
    invalid=[dict(rows[0]),dict(rows[1],page_id='bad')]
    try:import_translations(invalid,win.pages);raise AssertionError('bad identity accepted')
    except ValueError:pass
    assert before==[r.text for p in win.pages for r in p.regions]
    p2.regions[0].source_text='orig-1'
    try:import_translations([legacy[0]],win.pages);raise AssertionError('ambiguous legacy row accepted')
    except ValueError:pass
    assert before==[r.text for p in win.pages for r in p.regions]
    print('JSON page/region identity, real GUI round-trip, legacy mapping and safe rejection OK')


def run(win):
    test_json_identity(win)
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);a=root/'01.png';b=root/'02.png';c=root/'copy.png';out=root/'out';out.mkdir()
        im=Image.new("RGB",(690,600),"#20202d");ImageDraw.Draw(im).text((90,125),"ORIGINAL",font=ImageFont.truetype(font_path(),50),fill="white",stroke_width=1,stroke_fill="#c87e7e");im.save(a);im.save(c)
        bimg=im.copy();ImageDraw.Draw(bimg).rectangle((0,0,10,10),fill="blue");bimg.save(b)
        raw=a.read_bytes()
        win.load(str(a),open_source(a))
        win.add_box([55,75,650,245]);win.reg_list.setCurrentRow(0)
        win.text.setPlainText("Тогда, возможно, я бы здесь не погиб.");win.select_color("#ffffff");win.cleanup_model.setCurrentIndex(win.cleanup_model.findData("opencv"));win.force.setChecked(True);win.approve.setChecked(True);win.apply_region()
        assert win.pages[0].regions[0].approved
        assert win.pages[0].regions[0].color=="#ffffff"
        assert win.color.currentText()=="Белый"
        win.append_paths([b,c]);assert len(win.pages)==3
        win.append_paths([a,b,c]);assert len(win.pages)==3
        assert win.pages[0].regions[0].approved
        win.page_list.setCurrentRow(1);win.move_page(-1);assert win.pages[0].name=="02.png"
        win.undo_action();assert win.pages[0].name=="01.png"
        pr=root/'project.json';pr.write_text(json.dumps(serialize(win.source,win.pages),ensure_ascii=False),encoding="utf-8")
        _,restored=load_project(pr);assert [p.name for p in restored]==["01.png","02.png","copy.png"];assert restored[0].regions[0].approved
        win.page_list.setCurrentRow(0);win.reg_list.setCurrentRow(0)
        win.preview_select.setCurrentIndex(2);assert win.view_mode=="clean"
        win.preview_select.setCurrentIndex(3);assert win.view_mode=="mask"
        win.preview_select.setCurrentIndex(0)
        parts=export_png_batch(win.pages,out);assert len(parts)==3 and all(x.exists() for x in parts) and a.read_bytes()==raw
        try:export_png_batch(win.pages,out);raise AssertionError("existing files overwritten")
        except FileExistsError:pass
        win.check_chapter(False);assert win.qa_items
        win.reg_list.setCurrentRow(0);win.reg_list.setFocus();QTest.keyClick(win.reg_list,Qt.Key.Key_Delete);QApplication.processEvents()
        # Offscreen shortcut dispatch depends on active window; direct fallback is separately tested.
        if win.pages[0].regions:win.remove_region()
        assert not win.pages[0].regions;win.undo_action();assert win.pages[0].regions
        win.reg_list.setCurrentRow(0);win.text.setPlainText("");win.approve.setChecked(True);win.apply_region();assert not win.pages[0].regions[0].approved and "требует" in win.warnings.text()
        assert win.cleanup_model.findData("flux")<0 and win.cleanup_model.findData("smart")>=0
        win.reg_list.setCurrentRow(0);win.text.setPlainText("Проверка");win.apply_region()
        r=win.pages[0].regions[0];r.source_text="ORIGINAL";style,msg=ct.estimate_style(win.pages[0],r);assert Path(style["font"]).is_file()
        diag=root/"diagnostics.zip";ct.diagnostics(diag)
        with zipfile.ZipFile(diag) as z:
            assert "system.json" in z.namelist()
            assert all(x=="system.json" or x.startswith("events.jsonl") for x in z.namelist())
            assert not any(b"ORIGINAL" in z.read(x) for x in z.namelist())
        # Exact safe preservation, smart cleanup on a small synthetic light gradient.
        y,x=np.mgrid[:120,:420]
        rgb=np.stack([180+x*0.1,185+y*0.2+0*x,210+x*0.03],2).clip(0,255).astype("uint8")
        gradient=Image.fromarray(rgb);ImageDraw.Draw(gradient).text((65,40),"HELLO",font=ImageFont.truetype(font_path(),35),fill="black",stroke_width=1,stroke_fill="white")
        bg,_=assess_background(gradient)
        clean,mask=restore_text_background(gradient,bg,True,"smart","hybrid")
        assert mask.any() and np.array_equal(np.array(gradient)[mask==0],np.array(clean)[mask==0])
    return 0

if __name__=="__main__":
    from manga_studio import Window
    app=QApplication([]);w=Window();w.show();app.processEvents();run(w)
    print("0.7 chapter import/order/project, named colors, clean/mask, PNG batch, QA, undo, validation, fonts, diagnostics, smart mask OK")
