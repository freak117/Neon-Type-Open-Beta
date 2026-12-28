from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox
from pathlib import Path
import tempfile
from PIL import Image,ImageDraw,ImageFont
from manga_studio import Window
from editor_core import Page,Region,font_path
app=QApplication([])
with tempfile.TemporaryDirectory() as td:
    root=Path(td);source=root/'source.png';output=root/'copy.png'
    im=Image.new('RGB',(500,400),'white');ImageDraw.Draw(im).text((140,110),'HELLO',font=ImageFont.truetype(font_path(),30),fill='black');im.save(source)
    raw=source.read_bytes()
    w=Window();w.load(str(source),[Page('source.png',im,[Region([100,70,350,180],'Привет',approved=True)])])
    with patch.object(QFileDialog,'getSaveFileName',return_value=(str(output),'PNG')),patch.object(QMessageBox,'information'),patch.object(QMessageBox,'warning') as warning:
        w.export_page();assert output.exists();assert not warning.called
        before=output.read_bytes();w.export_page();assert warning.called
        assert output.read_bytes()==before
    assert raw==source.read_bytes()
    print('PNG export GUI verified: original unchanged and existing copy not overwritten')

