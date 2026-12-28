from pathlib import Path
import copy,json,os
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from PySide6.QtWidgets import QApplication,QGraphicsPixmapItem
from PySide6.QtGui import QImage
from editor_core import *

def scene_rgb(win):
    pix=next(i for i in win.view.scene().items() if isinstance(i,QGraphicsPixmapItem))
    q=pix.pixmap().toImage().convertToFormat(QImage.Format.Format_RGB888)
    return np.frombuffer(q.constBits(),dtype=np.uint8,count=q.sizeInBytes()).reshape(q.height(),q.bytesPerLine())[:,:q.width()*3].reshape(q.height(),q.width(),3).copy()

def apply(win,i,approved=True):
    win.reg_list.setCurrentRow(i)
    win.approve.setChecked(approved)
    win.apply_region()
    QApplication.processEvents()

def run(win):
    # Dense colored title and narrow text box in a white speech bubble.
    im=Image.new("RGB",(420,380),"#e5bac6")
    d=ImageDraw.Draw(im);d.rectangle((5,5,414,80),fill="white")
    f=ImageFont.truetype(font_path(),31)
    d.text((25,20),"TITLE",font=f,fill="#0077ee")
    d.text((230,20),"!",font=f,fill="#0077ee")
    d.ellipse((100,100,310,345),fill="white",outline="black",width=4)
    for y in range(145,285,30):d.text((196,y),"X",font=f,fill="black")
    rr=[Region([15,12,270,66],text="Заголовок"),Region([185,135,228,310],text="Проверяем перевод внутри облачка"),Region([10,100,30,125],text="Слишкомдлинноесловобезпробелов")]
    page=Page("synthetic",im,rr);orig=np.asarray(im).copy()
    win.load("synthetic",[page]);apply(win,1)
    assert rr[1].approved and rr[1].applied,win.warnings.text()
    assert "Готово" in win.reg_list.item(1).text()
    assert not rr[0].applied and not rr[0].approved
    result=scene_rgb(win); assert np.any(result!=orig)
    assert np.array_equal(result[12:66,15:270],orig[12:66,15:270]),"unselected imported draft changed"
    apply(win,2)
    assert not rr[2].approved and not rr[2].applied and "Ошибка" in win.reg_list.item(2).text()
    assert "3:" in win.warnings.text()
    assert np.array_equal(scene_rgb(win),result)
    apply(win,0,False)
    assert not rr[0].approved and rr[0].applied
    assert "Применено" in win.reg_list.item(0).text()
    clean,errors=render_page(page,preview=True,mode="clean",region_ids={rr[0].region_id})
    assert not errors,errors
    title=np.asarray(clean.crop(rr[0].box));assert not np.any((title[:,:,2]>title[:,:,0].astype(int)+30))
    assert np.array_equal(np.array(page.image),orig)
    # Intersecting rectangles with disjoint actual glyphs must not restore
    # already removed pixels; ambiguous overlap must not touch the neighbor.
    im2=Image.new("RGB",(280,100),"white")
    d=ImageDraw.Draw(im2);d.text((20,30),"A",font=f,fill="black");d.text((220,30),"B",font=f,fill="black")
    a=Region([10,15,155,85],"А",approved=True);b=Region([130,15,270,85],"Б",approved=True)
    s=Page("overlap",im2,[a,b]);out,err=render_page(s,mode="clean");assert not err,err
    s.regions.reverse();out2,err=render_page(s,mode="clean");assert not err and out.tobytes()==out2.tobytes()
    assert np.min(np.asarray(out))>=252
    b.box=[10,20,270,85];orig2=im2.tobytes();out,err=render_page(s,mode="clean",region_ids={b.region_id})
    assert err and out.tobytes()==orig2
    # Regression on the real user's Blue Archive first-page fixture.
    root=Path(os.environ["NEON092_LAB"])/"Benchmark Blue Archive" if os.environ.get("NEON092_LAB") else next(Path(".").glob("*/Benchmark Blue Archive"),None)
    if root is not None:
        p=open_source(root/"4-Koma_EP1.webp")[0];rows=[r for r in json.loads((root/"blue_archive_ru_draft.json").read_text(encoding="utf-8")) if int(r["page"])==1]
        assert import_translations(rows,[p],refine_boxes=True,allow_positional=True)==15
        source=np.asarray(p.image).copy();win.load("benchmark",[p])
        apply(win,2)
        assert p.regions[2].approved and p.regions[2].applied,win.warnings.text()
        b1=p.regions[0].box;assert np.array_equal(scene_rgb(win)[b1[1]:b1[3],b1[0]:b1[2]],source[b1[1]:b1[3],b1[0]:b1[2]])
        apply(win,6);assert p.regions[6].approved and p.regions[6].applied,win.warnings.text()
        apply(win,0);assert p.regions[0].approved and p.regions[0].applied,win.warnings.text()
        for i in (0,2,6):
            r=p.regions[i];clean,err=render_page(p,preview=True,mode="clean",region_ids={r.region_id})
            assert not err,err
            crop=np.asarray(clean.crop(r.box));assert np.min(crop)>225,(i,crop.min())
        assert np.array_equal(np.asarray(p.image),source)
        assert "Готово" in win.reg_list.item(0).text() and "Готово" in win.reg_list.item(2).text() and "Готово" in win.reg_list.item(6).text()
        print("Blue Archive: regions 1, 3, 7 processed independently; no blue/original glyph residual.")
    print("Selected application, truthful status, draft preview, color punctuation, overlap safety OK")
    return 0

if __name__=="__main__":
    from manga_studio import Window
    app=QApplication([]);win=Window();win.show();app.processEvents();raise SystemExit(run(win))
