"""0.9.2 regression: one balloon, complete ink, horizontal ordering, protected work."""
from pathlib import Path
import tempfile,copy,json,zipfile,io,os,sys,hashlib
from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image,ImageDraw,ImageFont
import numpy as np
from PySide6.QtWidgets import QMessageBox
import editor_core as ec
from dialogue_detector import group_dialogue,reading_order,overlap
import chapter_tools as ct

def reference_ink(layer,scope,light=True):
    ax,ay,bx,by=scope
    a=np.array(layer.crop(scope).convert("RGBA"))
    mark=(a[:,:,3]>90)&((a[:,:,:3].max(2)<100) if light else (a[:,:,:3].min(2)>185))
    y,x=np.where(mark)
    return (x+ax,y+ay)
def coverage(ref,b):
    x,y=ref
    return float(np.mean((x>=b[0])&(x<b[2])&(y>=b[1])&(y<b[3]))) if len(x) else 0.

def real_korean(root):
    lab=Path(root)/"Stress_088_20261226"/"KR_32_Battlefield"
    src=lab/"original"/"002.jpg";layer=Image.open(lab/"text_layer"/"002.png")
    im=Image.open(src).convert("RGB")
    # Independent regions from the supplied two user screenshots and the
    # original transparent lettering/balloons layer. Three connected pairs
    # are manually separated at the actual whitespace between glyphs.
    scopes=[(116,90,330,467),(330,90,681,467),(740,420,1180,605),(740,605,1180,865),
        (1745,120,1935,360),(500,1290,870,1410),(500,1410,870,1650),(1690,1080,1970,1400),(1160,2559,1934,3173)]
    refs=[reference_ink(layer,b) for b in scopes]
    assert all(len(x)>0 for x,y in refs)
    rs=ec.suggest_regions(im,"bubble","paddle")
    matrix=[[coverage(ref,r.box) for r in rs] for ref in refs]
    best=[int(np.argmax(row)) for row in matrix];values=[row[k] for row,k in zip(matrix,best)]
    assert len(set(best))==9,(len(rs),best,values)
    assert min(values)>=.96,(values,[r.box for r in rs])
    assert len(rs)==9,[(r.box,r.kind) for r in rs]
    assert not any(sum(coverage(ref,r.box)>.2 for ref in refs)>1 for r in rs)
    assert all(not r.approved for r in rs)
    print("REAL KOREAN 002: 9/9 utterances one-to-one, >=96% ground-truth ink coverage, 0 merges, 0 extra",flush=True)
    dark=Image.open(lab/"original"/"006.jpg").convert("RGB")
    dark_layer=Image.open(lab/"text_layer"/"006.png")
    # Earlier independently recorded KR06-01/KR06-02 transcriptions establish
    # two distinct utterances, even though their dark balloons touch.
    dark_refs=[reference_ink(dark_layer,(1027,137,1532,265),False),reference_ink(dark_layer,(1027,265,1532,680),False)]
    dr=ec.suggest_regions(dark,"bubble","paddle")
    m=[[coverage(ref,r.box) for r in dr] for ref in dark_refs]
    best=[int(np.argmax(row)) for row in m]
    assert len(set(best))==2 and all(row[i]>=.96 for row,i in zip(m,best)),m
    assert all(dr[i].kind==ec.REVIEW_KIND for i in best),[(r.box,r.kind) for r in dr]
    print("REAL KOREAN 006: 2 distinct touching dark balloons, marked for review",flush=True)
    return im,rs,refs

def run(win):
    assert ct.VERSION in ("0.9.2","0.9.2.1","0.9.2.2","0.9.3","0.9.3.1","0.9.3.2","0.9.3.3","0.9.3.4","0.1.0")
    assert win.detector.currentData()=="bubble" and win.detector.findData("rapid")>=0 and win.detector.findData("bubble_rtl")>=0
    im=Image.new("RGB",(640,360),"#7899ad");d=ImageDraw.Draw(im);font=ImageFont.truetype("arialbd.ttf",22)
    d.rounded_rectangle((20,30,270,240),radius=40,fill="white",outline="black",width=3)
    d.rounded_rectangle((285,30,570,240),radius=40,fill="white",outline="black",width=3)
    raw=[]
    for x,words in ((65,["ONE","TWO","THREE"]),(330,["FOUR","FIVE","SIX"])):
        for y,word in zip((70,120,170),words):
            d.text((x,y),word,font=font,fill="black");b=list(d.textbbox((x,y),word,font=font));raw.append((b,.8,word))
    d.text((98,287),"BOOM",font=font,fill="black")
    layout=[{"kind":"bubble","score":.9,"box":[20,30,270,240]},{"kind":"bubble","score":.9,"box":[285,30,570,240]},
        {"kind":"text_bubble","score":.9,"box":[60,65,215,205]},{"kind":"text_bubble","score":.9,"box":[325,65,500,205]},
        {"kind":"text_free","score":.82,"box":[90,280,185,322]},{"kind":"text_free","score":.7,"box":[0,0,640,360],"edge":True}]
    rs=group_dialogue(im,raw,[],layout)
    dialogues=[r for r in rs if r.kind=="Реплика"];checks=[r for r in rs if r.kind==ec.REVIEW_KIND]
    assert len(dialogues)==2 and len(checks)==1,[(r.box,r.kind) for r in rs]
    assert all(not r.approved for r in rs)
    for x in (65,330):
        assert len([r for r in dialogues if all(r.box[0]<=x+10<=r.box[2] and r.box[1]<=y+15<=r.box[3] for y in (70,120,170))])==1
    print("Synthetic separate multiline balloons / free SFX review / no approvals PASS")
    def b(x,y,w=30,h=12):return np.array([[x,y],[x+w,y],[x+w,y+h],[x,y+h]])
    order=SimpleNamespace(txts=["셋","둘","첫","문장"],boxes=np.array([b(10,80),b(10,48),b(10,10),b(45,10)]))
    assert ec.rapid_reading_order(order)==["첫 문장","둘","셋"],ec.rapid_reading_order(order)
    vertical=SimpleNamespace(txts=["左","右","下"],boxes=np.array([b(15,10,14,55),b(80,10,14,55),b(82,68,14,30)]))
    assert ec.rapid_reading_order(vertical)==["右","下","左"]
    print("Horizontal row/fragments and vertical Japanese columns reading-order PASS")
    low=ec.Region([10,10,110,110]);low._detector="bubble"
    fixed=ec.Region([10,10,110,110],"Утверждено",approved=True);fixed._detector="bubble"
    fake=SimpleNamespace(txts=["mistaken text"],boxes=np.array([b(0,0)]),scores=np.array([.3]))
    with patch.object(ec,"_ocr_lines",return_value=[]),patch.object(ec,"_OCR",side_effect=lambda *a,**k:fake):
        ec.recognize_originals(im,[low,fixed],"rapid")
    assert low.kind==ec.REVIEW_KIND and low._ocr_warning and not low.approved
    assert fixed.approved and fixed.kind=="Реплика"
    print("Low-confidence OCR review flag; approved translation protected PASS")
    # Re-detect a copy of an existing approved project: discover B between A
    # and C and refuse a merged candidate touching both. Exact IDs/styles/masks
    # and exported approved pixels must stay unchanged.
    with tempfile.TemporaryDirectory(prefix="neon092-") as directory:
        root=Path(directory);f=root/"page.png"
        a=Image.new("RGB",(720,500),"white");dr=ImageDraw.Draw(a)
        for y in (85,235,385):dr.text((90,y),"ORIGINAL",font=font,fill="black")
        a.save(f);p=ec.open_source(f)[0]
        r1=ec.Region([55,55,320,135],"Первый",background="white",approved=True,applied=True,mask_expand=2)
        r2=ec.Region([55,355,320,435],"Третий",background="white",approved=True,applied=True,mask_expand=3)
        p.regions=[r1,r2];cap={};_,errs=ec.render_page(p,preview=True,region_ids={r1.region_id,r2.region_id},capture_approval=cap);assert not errs,errs
        for r in (r1,r2):r.approved_patch=cap[r.region_id]
        baseline=ec.render_page(p)[0].tobytes();state={r.region_id:asdict(r) for r in p.regions}
        win.load(str(f),[p])
        module=sys.modules[win.__class__.__module__]
        candidates=[ec.Region([58,58,317,132]),ec.Region([55,205,320,285]),ec.Region([52,350,330,440])]
        with patch.object(module,"suggest_regions",return_value=candidates):
            win.auto_find()
        assert len(p.regions)==3 and p.regions[1].region_id not in state
        assert all(asdict(r)==state[r.region_id] for r in p.regions if r.region_id in state)
        assert ec.render_page(p)[0].tobytes()==baseline
        with patch.object(module,"suggest_regions",return_value=[ec.Region([50,50,330,440])]),patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes):
            win.rescan_drafts()
        assert len(p.regions)==2 and {r.region_id:asdict(r) for r in p.regions}==state
        proj=root/"project.json";proj.write_text(json.dumps(ec.serialize(str(f),[p])),encoding="utf-8")
        _,pp=ec.load_project(proj);assert {r.region_id:asdict(r) for r in pp[0].regions}==state
        z=root/"approved.zip";ec.export_zip(pp,z)
        with zipfile.ZipFile(z) as archive:
            with Image.open(io.BytesIO(archive.read("001.png"))) as result:assert result.convert("RGB").tobytes()==baseline
    print("Redetect approved A/C with inserted B; conflicting merged draft refused; reopen and same ZIP pixels PASS")
    if os.environ.get("NEON092_LAB"):
        real_korean(os.environ["NEON092_LAB"])
    print("0.9.2 dialogue suite PASS")
    return 0

if __name__=="__main__":
    from manga_studio import Window
    from PySide6.QtWidgets import QApplication
    app=QApplication.instance() or QApplication([]);raise SystemExit(run(Window()))
