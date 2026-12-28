from pathlib import Path
from unittest.mock import patch
import tempfile,json,zipfile,io
from PIL import Image,ImageDraw,ImageFont
import numpy as np
from PySide6.QtWidgets import QApplication,QMessageBox
from editor_core import *
import editor_core as ec
import chapter_tools as ct

def run(win):
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); source=root/"banner.png"
        base=Image.new("RGB",(720,460),"#f0d7ca"); im=base.copy();d=ImageDraw.Draw(im)
        d.rectangle((15,170,310,242),fill="#0c3650")
        f=ImageFont.truetype(font_path(),22);d.text((28,177),"READ ONLINE",font=f,fill="white");d.text((28,208),"EXAMPLE.COM",font=f,fill="white")
        d.rounded_rectangle((350,100,688,230),radius=30,fill="white",outline="black",width=3);d.text((515,165),"HELLO WORLD",font=f,fill="black",anchor="mm")
        im.save(source);original_bytes=source.read_bytes();p=open_source(source)[0]
        # Deterministic scoring and actual OCR both exercise the detector.
        records=[([29,180,185,203],.98,"READ ONLINE"),([29,209,196,231],.99,"EXAMPLE.COM"),([438,154,600,178],.99,"HELLO WORLD"),([60,295,280,420],.38,"小心")]
        with patch.object(ec,"_ocr_lines",return_value=records),patch("ctd_adapter.detect_regions",return_value=[]):
            strict=suggest_regions(im);sensitive=suggest_regions(im,"rapid_sensitive")
        assert len(strict)==2,[(r.box,r.kind) for r in strict]
        assert len([r for r in sensitive if r.kind==REVIEW_KIND])==1
        banner=next(r for r in strict if r.kind==BLOCK_KIND)
        assert banner.box[0]<=15 and banner.box[1]<=170 and banner.box[2]>=310 and banner.box[3]>=242,banner.box
        # Real OCR must identify real text and the candidate on our test banner.
        actual=suggest_regions(im)
        assert any(r.kind==BLOCK_KIND for r in actual),[(r.box,r.kind) for r in actual]
        assert any(r.kind=="Реплика" for r in actual)
        p.regions=strict;assert render_page(p)[0].tobytes()==im.tobytes()
        assert render_page(p,preview=True)[0].tobytes()==im.tobytes()
        assert not banner.approved and any("Плашка" in msg for _,msg in ct.inspect_page(p))
        # Draft blocks never enter translation assignment or batch approval.
        assert import_translations([{"text":"Привет"}],[p],allow_positional=True)==1
        textreg=next(r for r in p.regions if is_translatable(r));assert textreg.text=="Привет" and not banner.text
        try:import_translations([{"region":p.regions.index(banner)+1,"text":"wrong"}],[p],allow_positional=True);raise AssertionError("block accepted translation")
        except ValueError:pass
        win.load(str(source),[p]);i=p.regions.index(banner);win.reg_list.setCurrentRow(i)
        win.mark_block();assert banner.kind==BLOCK_KIND and not banner.approved and win.view_mode=="mask"
        win.approve.setChecked(True)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.No):win.apply_region()
        assert not banner.approved
        win.approve.setChecked(True)
        # Approve the actual deterministic test raster before freeze; the real
        # model is exercised separately below. A later backend change must
        # never alter this inspected result.
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes),patch.object(ec,"restore_block",return_value=base.crop(banner.box)):win.apply_region()
        assert export_ready(banner) and banner.approved_patch
        # Mock reconstruction only for the GUI smoke: real model already separately tested.
        a=np.array(im);x1,y1,x2,y2=banner.box;mask=np.zeros(a.shape[:2],bool);mask[y1:y2,x1:x2]=True
        # Clearing inference caches must not discard the accepted image.
        p._restore_cache={}
        with patch.object(ec,"restore_block",side_effect=AssertionError("accepted block must not be re-inferred")):
            out,errs=render_page(p);assert not errs,errs
            b=np.array(out);assert np.array_equal(a[~mask],b[~mask]);assert np.array_equal(np.array(base)[mask],b[mask])
            z=root/"out.zip";export_zip([p],z)
            with zipfile.ZipFile(z) as ar:assert np.array_equal(np.array(Image.open(io.BytesIO(ar.read("001.png")))),b)
            pngdir=root/"png";pngdir.mkdir();assert len(export_png_batch([p],pngdir))==1
            # Overlap with another approved edit must halt export instead of erasing it.
            overlap=Region(banner.box.copy(),text="X",approved=True);p.regions.append(overlap)
            assert render_page(p)[1];p.regions.pop()
        project=root/"project.json";project.write_text(json.dumps(serialize(str(source),[p]),ensure_ascii=False),encoding="utf-8")
        _,loaded=load_project(project);assert any(export_ready(r) and r.kind==BLOCK_KIND for r in loaded[0].regions)
        win.preview_select.setCurrentIndex(0)
        p.regions.append(Region([30,300,280,410]));win.refresh()
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes),patch("manga_studio.suggest_regions",return_value=[]):win.rescan_drafts()
        assert banner in p.regions and textreg in p.regions and len(p.regions)==2
        win.undo_action();assert len(win.pages[0].regions)==3
        assert source.read_bytes()==original_bytes
    # Exercise actual contextual neural reconstruction through the packaged entry point.
    yy,xx=np.mgrid[:180,:420];rgb=np.stack([135+xx*.2,110+yy*.3,210-xx*.1],2).clip(0,255).astype(np.uint8)
    art=Image.fromarray(rgb);ImageDraw.Draw(art).rectangle((95,65,235,117),fill="#0c3650")
    box=[91,61,240,122];reg=Region(box,kind=BLOCK_KIND,approved=True,cleanup_model="anime_lama")
    page=Page("synthetic-gradient",art,[reg]);out,errors=render_page(page);assert not errors,errors
    before=np.array(art);after=np.array(out);mask=np.zeros(before.shape[:2],bool);mask[61:122,91:240]=True
    assert np.array_equal(before[~mask],after[~mask]) and np.any(before[mask]!=after[mask])
    return 0

if __name__=="__main__":
    from manga_studio import Window
    app=QApplication([]);w=Window();w.show();app.processEvents();run(w);print("v0.7.1 OCR, block proposals, approval, export, overlap, project, undo OK")
