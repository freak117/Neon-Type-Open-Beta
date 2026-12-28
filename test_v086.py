from editor_core import Page,Region
from PIL import Image,ImageDraw
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

def run(win):
    im=Image.new("RGB",(460,600),"white")
    d=ImageDraw.Draw(im);d.rectangle((45,45,65,58),fill="black")
    a=Region([25,25,180,90],text="Первый",approved=True,applied=True)
    b=Region([200,150,420,290],text="Второй",source_text="日本語",approved=False)
    page=Page("01.png",im,[a,b])
    win.load("Graphite QA",[page,Page("02.png",im.copy(),[])])
    win.tabs.setCurrentIndex(1);win.refresh(0);QApplication.processEvents()
    from chapter_tools import VERSION
    assert VERSION in win.windowTitle()
    assert win.page_list.count()==2 and win.page_count.text()=="2"
    assert win.region_count.text()=="2"
    def click(w):
        QTest.mouseClick(w,Qt.MouseButton.LeftButton)
        QApplication.processEvents()
    click(win.filter_buttons["ready"])
    assert not win.reg_list.item(0).isHidden() and win.reg_list.item(1).isHidden()
    assert win.reg_list.currentRow()==0
    click(win.filter_buttons["review"])
    assert win.reg_list.item(0).isHidden() and not win.reg_list.item(1).isHidden()
    assert win.reg_list.currentRow()==1 and win.editor_region_id==b.region_id
    click(win.filter_buttons["all"])
    assert all(not win.reg_list.item(i).isHidden() for i in range(2))
    click(win.preview_buttons["translated"])
    assert win.view_mode=="translated" and win.preview_buttons["translated"].isChecked()
    click(win.preview_buttons["original"])
    assert not win.preview and win.preview_buttons["original"].isChecked()
    click(win.rail_buttons["polygon"])
    assert win.tool_combo.currentData()=="polygon" and win.finish_contour.isEnabled()
    click(win.rail_buttons["brush"])
    assert win.tool_combo.currentData()=="brush" and not win.finish_contour.isEnabled()
    click(win.rail_buttons["rect"])
    assert win.tool_combo.currentData()=="rect"
    win.resize(1080,680);QApplication.processEvents()
    assert win.width()==1080 and win.height()==680
    for w in (win.page_list,win.reg_list,win.inspector_tabs,win.rail_buttons["rect"],win.preview_buttons["mask"]):
        assert w.isVisible() and w.width()>20 and w.height()>10
    assert [r.region_id for r in page.regions]==[a.region_id,b.region_id]
    print("0.8.6: real toolbar and filter clicks, correct identities, preview modes, compact layout OK")
    return 0

if __name__=="__main__":
    from manga_studio import Window
    app=QApplication([]);win=Window();win.show();app.processEvents();raise SystemExit(run(win))
