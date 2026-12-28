
from editor_core import *
from PIL import Image,ImageDraw
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPointF,Qt
from PySide6.QtTest import QTest
import tempfile
from pathlib import Path

def run(win):
    im=Image.new("RGB",(400,320),"white");d=ImageDraw.Draw(im)
    d.rectangle((95,80,115,98),fill="#0066ff")
    d.rectangle((205,205,225,230),fill="#ff0000")
    # Concave contour excludes the lower-right neighbor.
    pts=[[30,30],[280,30],[280,150],[150,150],[150,280],[30,280]]
    pts,b=validate_polygon(pts,im)
    a=Region(b,text="Тест",approved=True,polygon=pts,mask_model="manual",mask_strokes=[{"points":[[96,90],[115,90]],"radius":14,"erase":False}])
    neighbor=Region([190,190,250,250],"Сосед",approved=False)
    page=Page("synthetic",im,[a,neighbor])
    orig=np.asarray(im).copy()
    out,err=render_page(page,mode="clean",region_ids={a.region_id})
    assert not err,err
    mask=stroke_mask(a.mask_strokes,b);mask[shape_mask(a,b)==0]=0
    full=np.zeros(orig.shape[:2],bool);full[b[1]:b[3],b[0]:b[2]]=mask>0
    assert np.array_equal(np.asarray(out)[~full],orig[~full])
    assert np.min(np.asarray(out)[80:99,95:116])>240
    assert np.array_equal(np.asarray(out)[205:231,205:226],orig[205:231,205:226])
    assert np.array_equal(np.asarray(page.image),orig)
    translated,err=render_page(page,region_ids={a.region_id})
    assert not err,err
    changed=np.any(np.asarray(translated)!=orig,axis=2)
    boundary=np.zeros(orig.shape[:2],bool);boundary[b[1]:b[3],b[0]:b[2]]=shape_mask(a,b)>0
    assert not changed[~boundary].any()
    # Eraser removes exact pixels, independently of geometry.
    a.mask_strokes.append({"points":[[105,90]],"radius":3,"erase":True})
    out,err=render_page(page,mode="clean",region_ids={a.region_id})
    assert not err,err
    assert np.array_equal(np.asarray(out)[90,105],orig[90,105])
    assert serialize("synthetic",[page])["version"]==3
    with tempfile.TemporaryDirectory() as td:
        target=Path(td)/"page.png";im.save(target)
        page.name=target.name;page.source=str(target)
        proj=Path(td)/"project.json";proj.write_text(json.dumps(serialize(str(target),[page])),encoding="utf-8")
        _,pages=load_project(proj);r=pages[0].regions[0]
        assert r.region_id==a.region_id and r.polygon==a.polygon and r.mask_strokes==a.mask_strokes
    try:validate_polygon([[10,10],[100,100],[10,100],[100,10]],im)
    except ValueError:pass
    else:raise AssertionError("self-intersection accepted")
    win.load("synthetic",[page]);win.fit_width();win.refresh(0);QApplication.processEvents()
    win.tool_combo.setCurrentIndex(win.tool_combo.findData("vertices"))
    v=win.view;rid=a.region_id;start=v.mapFromScene(QPointF(30,30));end=v.mapFromScene(QPointF(42,40))
    QTest.mousePress(v.viewport(),Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,start)
    QTest.mouseMove(v.viewport(),end,40)
    QTest.mouseRelease(v.viewport(),Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,end)
    QApplication.processEvents()
    r=page.regions[0]
    assert r.region_id==rid and abs(r.polygon[0][0]-42)<=2 and r.text=="Тест"
    assert not r.approved and r.mask_strokes==a.mask_strokes
    win.undo_action();assert page.regions[0].polygon==pts and page.regions[0].approved
    win.refresh(0);win.tool_combo.setCurrentIndex(win.tool_combo.findData("brush"))
    start=v.mapFromScene(QPointF(80,100));end=v.mapFromScene(QPointF(90,110))
    before=len(page.regions[0].mask_strokes)
    QTest.mousePress(v.viewport(),Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,start)
    QTest.mouseMove(v.viewport(),end,30)
    QTest.mouseRelease(v.viewport(),Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,end)
    QApplication.processEvents()
    assert len(page.regions[0].mask_strokes)==before+1
    assert page.regions[0].polygon==pts and page.regions[0].region_id==rid
    assert win.view_mode=="mask"
    win.undo_action();assert len(page.regions[0].mask_strokes)==before
    win.refresh(0);win.tool_combo.setCurrentIndex(win.tool_combo.findData("polygon"))
    for point in [(300,35),(375,40),(370,115),(305,130)]:
        QTest.mouseClick(v.viewport(),Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,v.mapFromScene(QPointF(*point)))
    win.view.finish_polygon();QApplication.processEvents()
    assert len(page.regions)==3 and len(page.regions[-1].polygon)==4
    assert page.regions[0].region_id==rid
    print("0.8.5: concave contour, collision, exact pixel preservation, manual mask, eraser, save/reopen, real GUI point drag and brush, undo, new contour OK")
    return 0
if __name__=="__main__":
    from manga_studio import Window
    app=QApplication([]);win=Window();win.show();app.processEvents();raise SystemExit(run(win))
