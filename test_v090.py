from pathlib import Path
import tempfile,hashlib,io,os,json
from threading import Event
import model_manager as m
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from model_dialog import ModelDialog
from manga_studio import Window

def test_manager():
    assert m.recommended({"gpu":None,"ram":8})=="lite"
    assert m.recommended({"gpu":{"cuda":False,"vram":24576},"ram":64})=="lite"
    assert m.recommended({"gpu":{"cuda":True,"vram":4096},"ram":16})=="lite"
    assert m.recommended({"gpu":{"cuda":True,"vram":6144},"ram":16})=="standard"
    assert m.recommended({"gpu":{"cuda":True,"vram":8192},"ram":16})=="standard"
    assert m.recommended({"gpu":{"cuda":True,"vram":12288},"ram":32})=="pro"
    assert m.recommended({"gpu":{"cuda":True,"vram":24576},"ram":64})=="ultra"
    assert m.recommended({"gpu":{"cuda":True,"vram":24576},"ram":8})=="lite"
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);target=root/"model.bin";content=b"q"*700000;h=hashlib.sha256(content).hexdigest()
        class Response(io.BytesIO):
            def __init__(self,b,status=200,headers=None):super().__init__(b);self.status=status;self.headers=headers or {}
            def geturl(self):return "https://example.test/model"
        def opener(request,timeout):
            n=int(request.get_header("Range","bytes=0-")[6:-1]);return Response(content[n:],206 if n else 200,{"Content-Range":f"bytes {n}-{len(content)-1}/{len(content)}"})
        m.fetch("https://example.test/model",target,len(content),h,Event(),opener=opener)
        assert target.read_bytes()==content
        target.unlink();part=target.with_name("model.bin.part");part.write_bytes(content[:5232])
        m.fetch("https://example.test/model",target,len(content),h,Event(),opener=opener)
        assert target.read_bytes()==content and not part.exists()
        target.unlink();part.write_bytes(content[:5232])
        m.fetch("https://example.test/model",target,len(content),h,Event(),opener=lambda req,timeout:Response(content))
        assert target.read_bytes()==content
        target.unlink();e=Event();e.set()
        try:m.fetch("https://example.test/model",target,len(content),h,e,opener=opener)
        except m.Cancelled:pass
        else:raise AssertionError("Cancellation not respected")
        try:m.fetch("https://example.test/model",target,len(content),"0"*64,Event(),opener=opener)
        except RuntimeError:pass
        else:raise AssertionError("Corruption accepted")
        assert not target.exists() and not part.exists()
        try:m.validate_target(root,"../evil")
        except ValueError:pass
        else:raise AssertionError("Path traversal")
    app=QApplication.instance() or QApplication([])
    win=Window();win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True)
    assert "Neon Type" in win.windowTitle()
    hw={"gpu":{"cuda":True,"vram":24576,"name":"NVIDIA GeForce RTX 4090"},"ram":64}
    d=ModelDialog(win,hw=hw);d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True)
    d.show();app.processEvents()
    assert d.keys()==list(m.PROFILES["ultra"])
    d.manual.setChecked(True);app.processEvents()
    assert d.checks["ctd"].isEnabled() and not d.checks["rapid"].isEnabled()
    d.checks["paddle"].setChecked(False)
    assert "paddle" not in d.keys()
    d.auto.setChecked(True);d.profile.setCurrentIndex(d.profile.findData("lite"))
    assert d.keys()==list(m.PROFILES["lite"])
    d.grab().save(str(Path(__file__).resolve().parents[1] / "wizard_final.png"))
    print("Manager: 8 hardware cases, download, resume, ignored Range, cancellation, hash, path guard, GUI auto/manual OK")
    return 0
if __name__=="__main__":raise SystemExit(test_manager())

