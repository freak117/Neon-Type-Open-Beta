import json
from pathlib import Path
from PIL import Image
from editor_core import *
from editor_core import _intersect
from PySide6.QtWidgets import QApplication,QPushButton
from manga_studio import Window
from PySide6.QtCore import QPoint
def run(win):
    for w,h in [(1440,900),(1080,680)]:
        page=Page('test.png',Image.new('RGB',(800,1300),'white'),[Region([20,20,500,60],'Hello')])
        win.resize(w,h);win.load('test',[page]);win.tabs.setCurrentIndex(1);QApplication.processEvents()
        for count in (0,1,14,50):
            win.set_warnings('\n'.join(f'{i+1}: A long warning with text that wraps' for i in range(count)))
            QApplication.processEvents()
            assert win.warning_button.text().endswith(f'({count})')
            assert win.warning_button.isEnabled()==bool(count)
            if count:
                win.show_warnings();QApplication.processEvents()
                assert win.warning_window.isVisible() and not win.warning_window.isModal()
                assert win.warning_window.width()<=500
                if count==50:assert win.warning_scroll.verticalScrollBar().maximum()>0
                old=win.warning_window.pos();win.warning_window.move(old+QPoint(30,40));QApplication.processEvents()
                assert win.warning_window.pos()!=old
                win.warning_window.close();QApplication.processEvents()
                assert not win.warning_window.isVisible()
            assert win.inspector_tabs.height()>100,(w,h,count,win.inspector_tabs.height())
            assert win.height()<=h
        print('Warning dialog',w,h,'OK')
    return 0
if __name__=='__main__':
    app=QApplication([]);win=Window();win.show();app.processEvents();raise SystemExit(run(win))
