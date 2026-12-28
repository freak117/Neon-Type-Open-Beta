from pathlib import Path
import tempfile
from PySide6.QtWidgets import QApplication
from PIL import Image,ImageDraw,ImageFont
from manga_studio import Window
from editor_core import font_path,open_source,export_zip
import zipfile
app=QApplication([])
with tempfile.TemporaryDirectory() as d:
    p=Path(d)/'page.png'
    i=Image.new('RGB',(720,4800),'#e7b5cf')
    dr=ImageDraw.Draw(i);dr.rounded_rectangle((100,2000,620,2300),radius=60,fill='white',outline='black',width=4)
    dr.text((250,2110),'TEXT',font=ImageFont.truetype(font_path(),35),fill='black');i.save(p)
    w=Window();w.load(str(p),open_source(p));w.auto_find()
    assert len(w.pages[0].regions)>=1, 'No proposed region'
    w.reg_list.setCurrentRow(0)
    w.text.setPlainText('Проверка длинной страницы.');w.approve.setChecked(True);w.apply_region()
    assert w.pages[0].regions[0].approved
    w.toggle_preview()
    assert not w.warnings.text(),w.warnings.text()
    out=Path(d)/'result.zip';export_zip(w.pages,out)
    with zipfile.ZipFile(out) as z:assert z.namelist()==['001.png'];assert z.testzip() is None
    w.undo_action();assert not w.pages[0].regions[0].text
    print('GUI workflow OK: open 720x4800 / auto regions / approve / preview / ZIP / undo')

