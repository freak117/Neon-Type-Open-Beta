from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from manga_studio import Window
from editor_core import Page,Region
from PIL import Image
app=QApplication([])
w=Window();w.show();app.processEvents()
p=Page('synthetic.png',Image.new('RGB',(500,400),'white'),[Region([100,100,250,180],'Привет',approved=True,bold=True)])
w.load('synthetic', [p]);w.fit_width();w.refresh(0);app.processEvents()
assert len(w.overlay_items)==9
v=w.view;start=v.mapFromScene(QPointF(250,180));end=v.mapFromScene(QPointF(310,220))
QTest.mousePress(v.viewport(),Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,start)
QTest.mouseMove(v.viewport(),end,40)
QTest.mouseRelease(v.viewport(),Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,end)
app.processEvents()
r=p.regions[0];print('After drag:',r.box,r.text,r.bold,r.approved)
assert len(p.regions)==1
assert abs(r.box[2]-310)<=2 and abs(r.box[3]-220)<=2
assert r.text=='Привет' and r.bold and not r.approved
w.undo_action();assert p.regions[0].box==[100,100,250,180] and p.regions[0].approved
print('Resize GUI: real drag handle, old style/text preserved, reapproval required, undo works')


# Move without holding Shift; unchanged dimensions and identity, undo restores.
w.refresh(0);app.processEvents();r=p.regions[0];rid=r.region_id
start=v.mapFromScene(QPointF(175,140));end=v.mapFromScene(QPointF(215,160))
QTest.mousePress(v.viewport(),Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,start)
QTest.mouseMove(v.viewport(),end,40)
QTest.mouseRelease(v.viewport(),Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,end)
app.processEvents();r=p.regions[0]
assert len(p.regions)==1 and r.region_id==rid and r.text=='Привет'
assert abs(r.box[0]-140)<=2 and abs(r.box[1]-120)<=2 and r.box[2]-r.box[0]==150 and r.box[3]-r.box[1]==80
assert not r.approved and not r.applied
w.undo_action();assert p.regions[0].box==[100,100,250,180] and p.regions[0].region_id==rid
print("Move GUI: drag inside selected area, identity and dimensions preserved")
