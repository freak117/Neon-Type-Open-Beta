
from editor_core import *
from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
import tempfile,shutil,json
from unittest.mock import patch
import chapter_tools as ct

def run(win):
    assert ct.VERSION in ("0.8.9","0.9.0","0.9.1","0.9.2","0.9.2.1","0.9.2.2","0.9.3","0.9.3.1","0.9.3.2","0.9.3.3","0.9.3.4","0.1.0")
    assert win.detector.findData("ensemble")>=0
    # Colored curved speech edge, isolated black text and dot beside art.
    im=Image.new("RGB",(660,450),"#668b4c")
    draw=ImageDraw.Draw(im);draw.ellipse((35,35,625,405),fill="white")
    draw.text((120,140),"HELLO!",font=ImageFont.truetype("arialbd.ttf",72),fill="black")
    draw.polygon([(500,240),(580,224),(590,270)],fill="#ef9931")
    draw.ellipse((478,239,502,263),fill="black")
    reg=Region([70,95,594,282],"Привет!",approved=True)
    page=Page("curved",im,[reg]);a=np.asarray(im)
    clear,errors=render_page(page,mode="clean")
    assert not errors,errors
    b=np.asarray(clear)
    green=np.all(a==[102,139,76],axis=2);orange=np.all(a==[239,153,49],axis=2)
    assert np.array_equal(b[green|orange],a[green|orange])
    assert np.count_nonzero((a.max(2)<30)&(b.max(2)<30))==0
    print("CURVE + COLOR + PUNCTUATION PASS")
    # Open black/white border must not be erased even when included in OCR box.
    im=Image.new("RGB",(600,400),"white");dr=ImageDraw.Draw(im);dr.rectangle((30,30,570,370),outline="black",width=4)
    dr.text((100,100),"Hello!",font=ImageFont.truetype("arialbd.ttf",60),fill="black")
    reg=Region([88,86,400,372],"Привет!",approved=True)
    page=Page("border",im,[reg]);clear,e=render_page(page,mode="clean")
    assert not e,e;assert np.array_equal(np.asarray(clear)[367:371],np.asarray(im)[367:371])
    print("INKED PANEL BORDER PASS")
    # Collision check actual alpha, using distinct source geometry and mock
    # widened layers. This checks the renderer, not merely the helper.
    im=Image.new("RGB",(700,420),"white");dr=ImageDraw.Draw(im)
    dr.text((90,110),"ONE",font=ImageFont.truetype("arialbd.ttf",42),fill="black")
    dr.text((510,110),"TWO",font=ImageFont.truetype("arialbd.ttf",42),fill="black")
    a=Region([75,95,220,170],"Первый",approved=True);b=Region([500,95,660,170],"Второй",approved=True)
    page=Page("collide",im,[a,b])
    layer=Image.new("RGBA",(110,40),(15,15,15,255))
    f=ImageFont.truetype("arial.ttf",30)
    def fitted(p,reg,box):
        x=270 if reg is a else 310
        return ((x,180,x+110,220),(f,reg.text,(0,0),0,0,layer))
    with patch("editor_core.fit_region_text",fitted):
        got,errors=render_page(page)
        assert any("Русские надписи пересекаются" in x for x in errors),errors
        assert got.tobytes()==im.tobytes()
    print("RENDERED ALPHA COLLISION PASS")
    # Competing detector never silently promotes uncorroborated graphics.
    rapid=[Region([20,20,90,90]),Region([100,100,150,155],kind="Проверка")]
    mix=merge_detection_candidates(im,rapid,[[18,18,92,92],[350,200,400,255]])
    assert len(mix)==3 and mix[-1].kind=="Проверка" and mix[-1].mask_model=="ctd"
    print("DETECTOR REVIEW GATE PASS")
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);first=root/"a";second=root/"b";first.mkdir();second.mkdir()
        source=first/"source.png";im.save(source);pg=open_source(source)[0];pg.regions=[Region([20,20,90,90],"Привет")]
        pj=first/"work.json";pj.write_text(json.dumps(serialize(str(source),[pg])),encoding="utf-8")
        shutil.move(source,second/source.name);shutil.move(pj,second/pj.name)
        actual,ps=load_project(second/pj.name);assert Path(actual)==second/source.name
        assert page_identity(pg)==page_identity(ps[0]) and ps[0].regions[0].text=="Привет"
        Image.new("RGB",im.size,"black").save(second/source.name)
        try:load_project(second/pj.name)
        except ValueError:pass
        else:raise AssertionError("Wrong relocated source was accepted")
    print("PROJECT RELOCATION + SHA GATE PASS")
    im=Image.new("RGB",(770,320),"white");dr=ImageDraw.Draw(im);dr.rectangle((103,103,109,110),fill="black")
    reg=Region([100,100,116,114],"Ёж",kind="Повествование",approved=True)
    page=Page("tiny",im,[reg]);notes=[];render_page(page,notices=notes)
    assert any("Мелкий текст" in v for v in notes),notes
    assert requires_visual_review(notes),notes
    print("TINY CAPTION WARNING PASS")
    # The GUI batch approval must not mark a rendered but unverified result
    # "ready". Stub just the rendering response at the boundary, as the real
    # GT tests separately exercise neural reconstruction and its warnings.
    from PySide6.QtWidgets import QMessageBox
    im=Image.new("RGB",(300,200),"white")
    g=Region([30,30,260,150],"Проверка",cleanup_model="smart",mask_model="hybrid")
    pg=Page("review gate",im,[g]);win.load("review gate",[pg])
    def rendered(page,preview=False,notices=None,mode="translated",region_ids=None,rendered_ids=None,**kwargs):
        if notices is not None:notices.append("1: Требуется ручная проверка сложного фона")
        if rendered_ids is not None:rendered_ids.add(g.region_id)
        return page.image.copy(),[]
    import sys
    with patch.object(sys.modules[win.__class__.__module__],"render_page",rendered),patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes):
        win.approve_chapter()
    assert not g.approved and g.applied and g.region_id in win.apply_errors
    print("BATCH REVIEW GATE PASS")
    # Real previous benchmark regression: saturated Japanese heading on
    # a white page still needs to be removed without touching the artwork.
    from lama_bridge import project_root
    bench=Path(os.environ.get("NEON091_REAL_TEST", "__no_lab__"))/"UI_review_080"/"088_release"/"benchmark_088.json"
    if bench.is_file():
        _,ps=load_project(bench)
        for i in (12,16,18):
            page=ps[i];g=page.regions[0];ids=set();notes=[]
            actual,errors=render_page(page,preview=True,region_ids={g.region_id},rendered_ids=ids,notices=notes)
            assert not errors and g.region_id in ids and not requires_visual_review(notes),(i,errors,notes)
            clean,errors=render_page(page,preview=True,mode="clean",region_ids={g.region_id})
            assert not errors and not np.any(np.ptp(np.asarray(clean.crop(g.box),dtype=np.int16),axis=2)>55),(i,errors)
        print("REAL BLUE TITLES 13/17/19 PASS")
    return 0
if __name__=="__main__":
    from PySide6.QtWidgets import QApplication
    from manga_studio import Window
    app=QApplication([]);win=Window();raise SystemExit(run(win))
