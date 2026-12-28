"""Offline regression for 0.9.3.2 acceptance pins and explicit recovery of old files."""
import copy,json,tempfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image,ImageDraw,ImageFont
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox
import editor_core as ec
def run(win):
    with tempfile.TemporaryDirectory(prefix="neon932-") as d,patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,"information",return_value=QMessageBox.StandardButton.Ok):
        d=Path(d);im=Image.new("RGB",(420,170),"white");ImageDraw.Draw(im).text((65,35),"WORDS",font=ImageFont.truetype("arialbd.ttf",38),fill="black")
        source=d/"ref.png";im.save(source);pg=ec.open_source(source)[0];r=ec.Region([44,20,255,124],"Принято",source_text="ЧЕРНОВИК OCR",background="white",size=24);pg.regions=[r]
        win.load(str(source),[pg]);win.reg_list.setCurrentRow(0);win.approve.setChecked(True);win.apply_region();assert r.approved_patch["v"]==2
        oldsig=ec._approved_state_sig(r,1);before=ec.render_page(pg)[0].tobytes();r.source_text="WORDS";r.ocr_model="paddle";new=d/"new.json";ec.save_project_file(new,str(source),[pg])
        _,pages=ec.load_project(new);assert ec.render_page(pages[0])[0].tobytes()==before
        old=json.loads(new.read_text(encoding="utf-8"));state=old["pages"][0]["regions"][0];state["ocr_model"]="rapid";state["approved_patch"].update(v=1,state_sha256=oldsig)
        broken=d/"old-0931-after-ocr.json";broken.write_text(json.dumps(old,ensure_ascii=False),encoding="utf-8");raw=broken.read_bytes()
        try:ec.load_project(broken)
        except ec.LegacyApprovalMismatch:pass
        else:raise AssertionError("invalid legacy pin accepted")
        with patch.object(win,"confirm_switch",return_value=True),patch.object(QFileDialog,"getOpenFileName",return_value=(str(broken),"")):win.open_project()
        assert win.dirty and win.pages[0].regions[0].text=="Принято" and not win.pages[0].regions[0].approved and not win.pages[0].regions[0].approved_patch
        try:ec.save_project_file(broken,str(source),win.pages)
        except ValueError:pass
        else:raise AssertionError("overwrote recovered source")
        assert broken.read_bytes()==raw
        recovered=d/"recovered.json";ec.save_project_file(recovered,str(source),win.pages);assert ec.load_project(recovered)[1][0].regions[0].text=="Принято"
        r.size=29;safe=new.read_bytes()
        try:ec.save_project_file(new,str(source),[pg])
        except ValueError:pass
        else:raise AssertionError("bad pin overwrite")
        assert safe==new.read_bytes()
        print("Pin v2: OCR metadata, legacy recovery, original protection, invalid-save preflight PASS")
    return 0
if __name__=="__main__":
    from manga_studio import Window
    app=QApplication.instance() or QApplication([]);raise SystemExit(run(Window()))
