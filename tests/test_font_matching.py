from PIL import Image,ImageDraw,ImageFont
from editor_core import Page,Region
from pathlib import Path
import chapter_tools as ct
from PySide6.QtWidgets import QApplication
from manga_studio import Window

def run(win):
    for text in ("EL EDIFICIO 203\nDE ESTOS APARTAMENTOS", "Пример шрифта\nВторая строка", "S U U S H"):
        im=Image.new("RGB",(500,200),"#d9e3ed")
        ImageDraw.Draw(im).multiline_text((20,20),text,font=ImageFont.truetype("arialbd.ttf",28),fill="black")
        reg=Region([0,0,500,200],source_text=text)
        page=Page("test",im,[reg]);style,msg=ct.estimate_style(page,reg)
        assert Path(style["font"]).is_file() and isinstance(style["size"],int)
        win.load("test",[page]);win.reg_list.setCurrentRow(0)
        errors=[];win.error=lambda e:errors.append(str(e))
        win.auto_style();assert not errors,errors
        assert win.fontvalue==style["font"] and win.size.value()==style["size"]
    return 0

if __name__=="__main__":
    app=QApplication([]);win=Window();win.show();app.processEvents();raise SystemExit(run(win))
