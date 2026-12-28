from editor_core import *
from PIL import Image,ImageDraw,ImageFont
from PySide6.QtWidgets import QApplication
import tempfile
from pathlib import Path
import chapter_tools as ct

def run(win):
    # MS87-01: no donors in crop; use contextual source, or reject.
    im=Image.new("RGB",(480,220),"#e1f4ef")
    ImageDraw.Draw(im).text((90,81),"ORIGINAL",font=ImageFont.truetype("arialbd.ttf",54),fill="black")
    r=Region([70,68,410,158],"ПЕРЕВОД",approved=True,force=True,mask_model="manual",mask_strokes=[{"points":[[240,113]],"radius":200,"erase":False}])
    p=Page("context",im,[r]);before=np.array(im)
    clear,errors=render_page(p,mode="clean")
    assert not errors,errors
    a=np.asarray(clear);mask=np.zeros(a.shape[:2],bool);mask[68:158,70:410]=True
    assert np.array_equal(a[~mask],before[~mask])
    assert np.mean(np.abs(a[mask].astype(float)-np.array([225,244,239])))<4
    whole=Region([0,0,480,220],"ПЕРЕВОД",approved=True,force=True,mask_model="manual",mask_strokes=[{"points":[[240,110]],"radius":250,"erase":False},{"points":[[15,15],[465,205]],"radius":250,"erase":False}])
    q=Page("full",im,[whole]);got,err=render_page(q)
    assert err and got.tobytes()==im.tobytes(),err
    print("MS87-01 PASS")
    # MS87-02/03: colored frame, white interior. Keep the outline and use contrasting ink.
    im=Image.new("RGB",(320,180),"#f3c019");d=ImageDraw.Draw(im);d.rectangle((45,35,275,145),fill="#bf2029");d.rectangle((55,45,265,135),fill="white")
    d.text((82,67),"NAME!",font=ImageFont.truetype("arialbd.ttf",38),fill="#bf2029")
    r=Region([45,35,276,146],"Имя",kind="Повествование",approved=True,color="#ffffff",size=35)
    p=Page("panel",im,[r]);orig=np.array(im)
    c,e=render_page(p,mode="clean");assert not e,e
    assert np.all(np.asarray(c)[47:132,58:263]>245)
    assert np.array_equal(np.asarray(c)[35:45,45:276],orig[35:45,45:276])
    wrong,err=render_page(p);assert err and wrong.tobytes()==im.tobytes(),err
    r.color="#bf2029";out,e=render_page(p);assert not e,e
    # Real captions from independent QA, when the user's benchmark is available.
    bench=next(Path(".").glob("*/QA_087_QUALITY_20261226_044537/import.json"),None)
    if bench is not None:
        _,pg=load_project(bench)
        for i,j in [(14,5),(17,7),(14,7),(13,5)]:
            p=pg[i-1];rr=p.regions[j-1];cc=p.image.crop(rr.box)
            label=nameplate_mask(cc,rr);assert label is not None,(i,j)
            bg,mm,rect=label
            st,_=ct.estimate_style(p,rr);ct.apply_style(rr,st);rr.approved=True
            clean,err=render_page(p,mode="clean",region_ids={rr.region_id});assert not err,(i,j,err)
            orig=np.array(cc);after=np.array(clean.crop(rr.box));assert np.array_equal(after[mm==0],orig[mm==0])
            assert np.max(np.abs(after[mm>0].astype(int)-np.asarray(bg)))==0
            rendered,err=render_page(p,region_ids={rr.region_id});assert not err,(i,j,err)
        print("REAL RED/BLUE/CYAN NAMEPLATES PASS")
    print("MS87-02/03 PASS")
    # MS87-04: no tofu and actual fallback covers all symbols.
    r=Region([10,10,300,150],"Ё ☆ № ※",font=str(Path("C:/Windows/Fonts/comic.ttf")),size=40)
    fp,_,_=font_for_text(r,r.text)
    from fontTools.ttLib import TTFont
    with TTFont(fp,fontNumber=0) as f:assert all(ord(c) in f.getBestCmap() for c in r.text if not c.isspace())
    assert choose_text(r.text,290,140,r)
    print("MS87-04 PASS")
    # MS87-05: clipped vertical glyph, narrow safe ring; no expansion into neighbor.
    im=Image.new("RGB",(380,260),"white");d=ImageDraw.Draw(im);d.rectangle((95,65,108,100),fill="black")
    r=Region([80,75,140,130],"Клин",approved=True)
    p=Page("clip",im,[r]);b=clipped_glyph_box(p,r,tuple(r.box));assert b[1]<75,b
    c,e=render_page(p,mode="clean");assert not e,e
    assert np.all(np.asarray(c)[65:101,95:109]>245)
    p.protected_boxes=[[90,63,113,74]];assert clipped_glyph_box(p,r,tuple(r.box))==tuple(r.box)
    print("MS87-05 PASS")
    # MS87-06/07: preserve SFX even if manual mask intersects; no silent art claim.
    im=Image.new("RGB",(300,200),"white");d=ImageDraw.Draw(im);d.rectangle((50,50,80,74),fill="black");d.rectangle((111,50,130,80),fill="red")
    r=Region([30,30,160,100],"Тест",approved=True,mask_model="manual",mask_strokes=[{"points":[[65,65],[120,65]],"radius":20,"erase":False}])
    p=Page("sound",im,[r],protected_boxes=[[110,45,135,90]])
    out,err=render_page(p);assert err and out.tobytes()==im.tobytes()
    # MS87-08: source geometry and SFX persisted through importer/round-trip.
    with tempfile.TemporaryDirectory() as td:
        target=Path(td)/"p.png";im.save(target);q=open_source(target)[0]
        import_translations([{"page":1,"box":[30,30,100,100],"text":"Тест"},{"page":1,"box":[110,45,135,90],"kind":"Звук","text":"[Звук]"}],[q],allow_positional=True)
        assert q.protected_boxes==[[110,45,135,90]] and q.import_boxes[q.regions[0].region_id]==[30,30,100,100]
        f=Path(td)/"p.json";f.write_text(json.dumps(serialize(str(target),[q])),encoding="utf-8")
        _,pp=load_project(f);assert pp[0].protected_boxes==q.protected_boxes and pp[0].import_boxes==q.import_boxes
    print("MS87-06/07/08 PASS: source protection and geometry; visual model limitations remain")
    # MS87-09: explicit fill warning, despite algorithm selection.
    p.protected_boxes=[];r.mask_strokes=[];r.mask_model="ctd";r.background="white";r.color="#151515";notices=[]
    _,e=render_page(p,notices=notices);assert not e,e;assert any("всю рамку" in v for v in notices)
    print("MS87-09 PASS")
    # Adaptive text in a large verified bubble with source box narrow.
    im=Image.new("RGB",(770,600),"#ddabc2");d=ImageDraw.Draw(im);d.ellipse((100,100,380,500),fill="white",outline="black",width=4)
    for y in range(160,400,38):d.text((220,y),"X",font=ImageFont.truetype("arialbd.ttf",28),fill="black")
    r=Region([214,145,250,425],"Это длинная реплика, которую надо разложить по форме облачка.",size=40)
    p=Page("bubble",im,[r]);old=choose_text(r.text,36,280,r);layout=fit_region_text(p,r,tuple(r.box))
    assert layout and layout[1][0].size> (old[0].size if old else 0)
    print("BUBBLE PASS",layout[1][0].size)
    assert ct.VERSION in ("0.8.8","0.8.9","0.9.0","0.9.1","0.9.2","0.9.2.1","0.9.2.2","0.9.3","0.9.3.1","0.9.3.2","0.9.3.3","0.9.3.4","0.1.0")
    return 0
if __name__=="__main__":
    from manga_studio import Window
    app=QApplication([]);win=Window();win.show();app.processEvents();raise SystemExit(run(win))
