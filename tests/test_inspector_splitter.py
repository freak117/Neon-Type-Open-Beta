from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPoint,Qt
from PySide6.QtTest import QTest
from PIL import Image
from editor_core import Page,Region
from manga_studio import Window

def run(win):
    page=Page("test.png",Image.new("RGB",(800,1300),"white"),[Region([20,20+i*50,500,60+i*50],text="Текст "+str(i)+" длинная строка для проверки") for i in range(20)])
    for width,height in [(1440,900),(1080,680)]:
        win.resize(width,height);win.load("test",[page]);win.refresh(5);win.tabs.setCurrentIndex(1);QApplication.processEvents()
        split=win.inspector_splitter;split.setSizes([80,1000]);QApplication.processEvents()
        before=win.reg_list.height();handle=split.handle(1);start=handle.rect().center()
        QTest.mousePress(handle,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,start)
        QTest.mouseMove(handle,start+QPoint(0,80),40)
        QTest.mouseRelease(handle,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,start+QPoint(0,80))
        QApplication.processEvents()
        after=win.reg_list.height()
        assert after>=before+30,(width,before,after,split.sizes())
        assert win.reg_list.currentRow()==5 and win.reg_list.count()==20
        assert win.text.toPlainText()==page.regions[5].text
        assert win.inspector_tabs.isVisible() and win.inspector_tabs.height()>100
        assert win.width()<=width and win.height()<=height
        print("Inspector drag:",width,height,before,after)
        split.setSizes([80,1000])
    return 0
if __name__=="__main__":
    app=QApplication([]);win=Window();win.show();app.processEvents();raise SystemExit(run(win))
