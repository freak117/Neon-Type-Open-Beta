from __future__ import annotations
import json,logging,os,platform,time,traceback,copy,zipfile,subprocess
from pathlib import Path
from logging.handlers import RotatingFileHandler
from datetime import datetime,timezone
from PIL import Image,ImageDraw,ImageFont
import numpy as np
from editor_core import fit_region_text, assess_background,choose_text,normalized_box,render_page,font_path,recognize_originals,panel_interior_mask,nameplate_mask,contrast_ratio

VERSION="0.1.0"
ROOT=Path(os.environ.get("LOCALAPPDATA",str(Path.home())))/"Neon Type 0.1.0 Open Beta"
LOG=ROOT/"diagnostics"
STYLES=ROOT/"styles.json"
FONTS=ROOT/"fonts"
_log=None
def event(stage,**fields):
    """Allowlisted structured fields only, never raw texts, paths or filenames."""
    global _log
    try:
        if _log is None:
            LOG.mkdir(parents=True,exist_ok=True)
            _log=logging.getLogger("manga.diagnostics");_log.setLevel(logging.INFO);_log.propagate=False
            h=RotatingFileHandler(LOG/"events.jsonl",maxBytes=512*1024,backupCount=3,encoding="utf-8")
            h.setFormatter(logging.Formatter("%(message)s"));_log.addHandler(h)
        allowed={"pages","regions","page","region","elapsed_ms","model","mask","expand","two_pass","status","error","count","gpu","os","version","operation","warning_count"}
        safe={k:v for k,v in fields.items() if k in allowed and isinstance(v,(str,int,float,bool))}
        # Error is exception class, never free-form exception message.
        _log.info(json.dumps({"time":datetime.now(timezone.utc).isoformat(),"version":VERSION,"stage":stage,**safe},ensure_ascii=False))
    except OSError:pass

def timed(stage):
    class Timer:
        def __enter__(self):self.t=time.monotonic();return self
        def __exit__(self,typ,val,tb):event(stage,elapsed_ms=round((time.monotonic()-self.t)*1000),status="error" if typ else "ok",error=typ.__name__ if typ else "")
    return Timer()

def gpu_summary():
    try:
        r=subprocess.run(["nvidia-smi","--query-gpu=name,driver_version,memory.total","--format=csv,noheader"],capture_output=True,timeout=4,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),text=True)
        if r.returncode==0:return r.stdout.strip()[:300]
    except (OSError,subprocess.SubprocessError):pass
    return "Not detected"

def diagnostics(target):
    target=Path(target)
    if target.exists():raise FileExistsError("Выберите новое имя")
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED) as z:
        z.writestr("system.json",json.dumps({"version":VERSION,"os":platform.system(),"release":platform.release(),"python":platform.python_version(),"gpu":gpu_summary(),"model_files":["Big-LaMa","Anime Manga Big-LaMa","Comic Text Detector","RT-DETR","RapidOCR","Hayai OCR","PaddleOCR-VL"]},ensure_ascii=False,indent=2))
        if LOG.is_dir():
            for f in sorted(LOG.glob("events.jsonl*")):
                if f.is_file() and f.stat().st_size<=600*1024:z.writestr(f.name,f.read_bytes())

def styles_read():
    try:return json.loads(STYLES.read_text(encoding="utf-8"))
    except (OSError,ValueError):return {}
def styles_write(presets):
    ROOT.mkdir(parents=True,exist_ok=True); t=STYLES.with_suffix(".tmp")
    t.write_text(json.dumps(presets,ensure_ascii=False,indent=2),encoding="utf-8");t.replace(STYLES)

STYLE_FIELDS=("font","size","color","align","valign","size_mode","bold","italic","underline","outline","glow","glow_color","glow_radius")
def get_style(reg):return {k:getattr(reg,k) for k in STYLE_FIELDS if hasattr(reg,k)}
def apply_style(reg,style):
    for k in STYLE_FIELDS:
        if k in style and hasattr(reg,k):setattr(reg,k,style[k])
def _normmask(mask):
    y,x=np.where(mask)
    if not len(x):return None
    a=Image.fromarray((mask[y.min():y.max()+1,x.min():x.max()+1]*255).astype("uint8"))
    return np.array(a.resize((128,48),Image.Resampling.BILINEAR),dtype="float32")/255
def estimate_style(page,reg):
    """Local heuristic: match recognized Latin/cyrillic text silhouettes against common Cyrillic fonts.
    No downloads or license assumptions. For CJK, choose a readable style by type and flag as approximate."""
    crop=page.image.crop(normalized_box(reg.box,page.image));a=np.array(crop);bg,ratio=assess_background(crop)
    g=a.mean(2); light=np.mean(bg)<115
    mask=g>max(160,float(np.median(g))+35) if light else g<min(125,float(np.median(g))-35)
    target=_normmask(mask)
    text=reg.source_text.strip()
    wind=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"
    candidates=["comic.ttf","comicbd.ttf","arial.ttf","arialbd.ttf","ariali.ttf","times.ttf","timesbd.ttf","timesi.ttf","segoeui.ttf","segoeuib.ttf"]
    fallback="arialbd.ttf" if reg.kind=="Название" else ("arialn.ttf" if reg.kind=="Повествование" else "comic.ttf")
    best=wind/fallback;score=10.
    latin=bool(text) and not any("\u3000"<=c<="\ud7ff" for c in text) and len(text)<=180
    if target is not None and latin:
        for f in [wind/name for name in candidates]+list(FONTS.glob("*.ttf"))+list(FONTS.glob("*.otf")):
            name=f.name
            if not f.is_file():continue
            font=ImageFont.truetype(str(f),32);d=ImageDraw.Draw(Image.new("L",(1,1)))
            bb=d.multiline_textbbox((0,0),text,font=font,spacing=4,align="center")
            if bb[2]-bb[0]>3000 or bb[3]-bb[1]>3000:continue
            # Pillow may return fractional bounds for centered multiline text.
            # Round outward to retain the complete glyph silhouette.
            import math
            left,top=math.floor(bb[0]),math.floor(bb[1])
            right,bottom=math.ceil(bb[2]),math.ceil(bb[3])
            im=Image.new("L",(max(1,right-left+4),max(1,bottom-top+4)))
            ImageDraw.Draw(im).multiline_text((2-left,2-top),text,font=font,fill=255,spacing=4,align="center")
            other=_normmask(np.array(im)>128)
            if other is None:continue
            distance=float(np.mean(np.abs(target-other)))
            if distance<score:score=distance;best=f
    if not best.is_file():best=Path(font_path())
    # Choose only tested bundled OS font families, no copying/distribution.
    ys,xs=np.where(mask);h=crop.height
    line_count=max(1,len(text.splitlines()))
    size=max(8,min(160,round((ys.max()-ys.min()+1)/line_count*1.14))) if len(ys) else min(40,h)
    color="#ffffff" if light else "#151515"
    if mask.any():
        col=np.median(a[mask],axis=0).astype(int);color="#%02x%02x%02x"%tuple(col)
    # CJK original glyph height is not a suitable cap for Russian horizontal text.
    if reg.kind in ("Реплика","Мысли") and page.image.width>=500:
        size=max(size,min(160,round(page.image.width*22/770)))
    if reg.kind in ("Название","Повествование"):
        label=nameplate_mask(crop,reg)
        panel=label[:2] if label is not None else panel_interior_mask(crop)
        if panel is not None:
            clean_bg,pm=panel
            from PIL import ImageColor
            if label is not None:
                # Match original letter color inside the white interior, not the frame.
                ink=a[pm>0];strong=ink[np.max(np.abs(ink.astype(float)-np.asarray(clean_bg)),axis=1)>65]
                if len(strong):
                    col=np.rint(np.median(strong,axis=0)).astype(int);color="#%02x%02x%02x"%tuple(col)
            if contrast_ratio(ImageColor.getrgb(color),clean_bg)<3:
                color="#151515" if contrast_ratio((21,21,21),clean_bg)>=contrast_ratio((255,255,255),clean_bg) else "#ffffff"
    style={"font":str(best),"size":size,"color":color,"align":"center","bold":("bd." in best.name or best.name=="segoeuib.ttf"),"italic":best.name in ("ariali.ttf","timesi.ttf"),"outline":False}
    # Detect a faint tinted halo close to bright letters.
    if light and mask.any():
        from scipy.ndimage import binary_dilation
        ring=binary_dilation(mask,iterations=3)&~mask
        if ring.any():
            c=np.median(a[ring],axis=0); delta=c-np.asarray(bg)
            if np.max(delta)>18 and (c.max()-c.min())>10:
                glow=np.clip(c,0,255).astype(int);style.update(glow=True,glow_color="#%02x%02x%02x"%tuple(glow),glow_radius=3)
    return style,("Подобран ближайший локальный шрифт" if latin else "Приблизительный стиль; проверьте кириллицу")

def inspect_page(page,deep=False):
    """Return region-specific actionable issues; no inferred approvals."""
    issues=[]
    for i,r in enumerate(page.regions):
        if r.kind=="Звук":continue
        if getattr(r,"_ocr_warning",""):issues.append((i,r._ocr_warning))
        if r.kind=="Проверка":issues.append((i,"Спорная область: подтвердите тип или удалите"));continue
        if r.kind=="Плашка":
            if not r.approved:issues.append((i,"Плашка: проверьте границы и подтвердите отдельно"))
            if deep:
                _,errors=render_page(page,preview=True,mode="clean",region_ids={r.region_id})
                for msg in errors:issues.append((i,msg.split(": ",1)[-1]))
            continue
        if not r.text.strip():issues.append((i,"Нет перевода"));continue
        b=normalized_box(r.box,page.image)
        try:layout=fit_region_text(page,r,b)
        except ValueError as exc:issues.append((i,str(exc)));continue
        if layout is None:issues.append((i,"Текст не помещается"));continue
        if page.image.width>=500 and layout[1][0].size*770/page.image.width<12:
            issues.append((i,"Мелкий текст при ширине 770 px; расширьте область набора"))
        old=page.import_boxes.get(r.region_id)
        if old is not None and list(r.box)!=old:
            issues.append((i,f"Уточнена рамка: исходная {old}, текущая {list(r.box)}"))
        if not r.approved:issues.append((i,"Не утверждено"))
        if deep:
            notices=[]
            im,errors=render_page(page,preview=True,notices=notices,mode="clean",region_ids={r.region_id})
            for msg in errors+notices:issues.append((i,msg.split(": ",1)[-1]))
            if not errors:
                try:
                    crop=im.crop(b);check=copy.deepcopy(r);check.box=[0,0,crop.width,crop.height];check.polygon=[[x-b[0],y-b[1]] for x,y in check.polygon]
                    residual=recognize_originals(crop,[check],"rapid")[0].strip()
                    if sum(x.isalpha() for x in residual)>=2:issues.append((i,"Возможно, остались исходные буквы"))
                except Exception:issues.append((i,"Остатки текста не проверены"))
    if not page.regions:issues.append((-1,"Нет обнаруженных областей"))
    if deep:
        # Validate all approved regions together, in addition to the per-box
        # clean/OCR check. This detects overlapping Russian alpha layers.
        _,errors=render_page(page)
        for msg in errors:
            prefix,_,detail=msg.partition(": ")
            idx=int(prefix)-1 if prefix.isdigit() else -1
            issues.append((idx,detail or msg))
    return list(dict.fromkeys(issues))

def import_font(path):
    from fontTools.ttLib import TTFont
    import hashlib,shutil
    source=Path(path)
    if source.suffix.lower() not in (".ttf",".otf"):raise ValueError("Нужен TTF/OTF")
    if source.stat().st_size>30*1024*1024:raise ValueError("Слишком большой файл")
    font=TTFont(source,lazy=True)
    try:
        cmap=font.getBestCmap() or {}
        if any(ord(ch) not in cmap for ch in "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя"):raise ValueError("Шрифт не содержит полной русской кириллицы")
    finally:font.close()
    h=hashlib.sha256(source.read_bytes()).hexdigest()[:12];FONTS.mkdir(parents=True,exist_ok=True)
    target=FONTS/(h+"_"+source.name)
    if not target.exists():shutil.copyfile(source,target)
    return target
