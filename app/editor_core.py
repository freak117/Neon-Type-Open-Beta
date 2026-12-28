from __future__ import annotations
import io, json, os, re, zipfile, math, hashlib, uuid, copy, base64
from contextvars import ContextVar
from dataclasses import dataclass, asdict, field
from pathlib import Path
from functools import lru_cache
from PIL import ImageColor
from PIL import Image, ImageDraw, ImageFont
import numpy as np
from scipy import ndimage as ndi

MAX_BYTES=250*1024*1024
MAX_PAGES=200
MAX_PIXELS=40_000_000
EXT={'.png','.jpg','.jpeg','.webp','.bmp'}
BLOCK_KIND="Плашка"
REVIEW_KIND="Проверка"
NON_TRANSLATION={"Звук",BLOCK_KIND,REVIEW_KIND}

def is_translatable(reg):
    return reg.kind not in NON_TRANSLATION

def export_ready(reg):
    return reg.approved and (reg.kind==BLOCK_KIND or (is_translatable(reg) and bool(reg.text.strip()) and not reg.text.lstrip().startswith("[Звук]")))

def requires_visual_review(notices):
    return any("Требуется ручная проверка" in str(n) for n in notices)


def natural(s):
    return [int(x) if x.isdigit() else x.casefold() for x in re.split(r'(\d+)',str(s))]

def decode(data):
    with Image.open(io.BytesIO(data)) as im:
        if im.width*im.height>MAX_PIXELS: raise ValueError('Изображение слишком большое')
        return im.convert('RGB')

@dataclass
class Page:
    name:str
    image:Image.Image
    regions:list
    source:str=""
    entry:str=""
    entry_index:int|None=None  # exact ZIP member ordinal, not merely its name
    protected_boxes:list=field(default_factory=list)  # untranslated SFX, never paint over them
    import_boxes:dict=field(default_factory=dict)  # original JSON geometry for review
    txt_imports:list=field(default_factory=list)  # committed TXT fingerprints; undo and project persistence

@dataclass
class Region:
    box:list
    text:str=''
    kind:str='Реплика'
    approved:bool=False
    align:str='center'
    font:str=''
    size:int=40
    color:str='#151515'
    background:str='auto'
    outline:bool=False
    force:bool=False
    bold:bool=False
    italic:bool=False
    underline:bool=False
    cleanup_model:str="opencv"
    mask_model:str="legacy"
    ocr_model:str="rapid"
    source_text:str=""
    mask_expand:int=0
    two_pass:bool=False
    glow:bool=False
    glow_color:str="#ae667a"
    glow_radius:int=3
    region_id:str=field(default_factory=lambda:uuid.uuid4().hex)
    applied:bool=False
    polygon:list=field(default_factory=list)
    mask_strokes:list=field(default_factory=list)
    valign:str='center'
    size_mode:str='fit_max'
    saved_approved:dict|None=None  # independent last accepted state while a draft is edited
    approved_patch:dict|None=None  # exact frozen RGBA compositing patch approved by the user

def remember_approved(reg):
    if export_ready(reg):
        state=asdict(reg);state.pop("saved_approved",None)
        reg.saved_approved=state
    reg.approved_patch=None

def saved_result(reg):
    if reg.saved_approved is None:return None
    state=copy.deepcopy(reg.saved_approved)
    if not isinstance(state,dict) or "saved_approved" in state or state.get("region_id")!=reg.region_id:
        raise ValueError("Недействительное сохранённое состояние области")
    item=Region(**state)
    if not export_ready(item):raise ValueError("Сохранённое состояние не утверждено")
    return item

def has_export_result(reg):
    return export_ready(reg) or reg.saved_approved is not None

def pending_legacy_approval(page,reg):
    if not getattr(page,"_approval_manifest_required",False) or not has_export_result(reg):return False
    return not bool(reg.approved_patch if export_ready(reg) else (reg.saved_approved or {}).get("approved_patch"))

def open_source(path):
    path=Path(path)
    if path.is_dir():
        files=sorted([p for p in path.iterdir() if p.is_file() and p.suffix.lower() in EXT],key=lambda p:natural(p.name))
        if not files:raise ValueError('Нет изображений')
        if len(files)>MAX_PAGES or sum(p.stat().st_size for p in files)>MAX_BYTES:raise ValueError('Слишком много данных')
        return [Page(p.name,decode(p.read_bytes()),[],str(p.resolve())) for p in files]
    if path.suffix.lower()=='.zip':
        with zipfile.ZipFile(path) as z:
            entries=[x for x in z.infolist() if not x.is_dir() and Path(x.filename).suffix.lower() in EXT]
            if not entries:raise ValueError('В ZIP нет изображений')
            if len(entries)>MAX_PAGES or sum(x.file_size for x in entries)>MAX_BYTES:raise ValueError('Архив слишком большой')
            for x in entries:
                norm=x.filename.replace('\\','/')
                if norm.startswith('/') or ':' in norm or '..' in norm.split('/'):raise ValueError('Небезопасный путь в архиве')
            ordinals={id(x):i for i,x in enumerate(z.infolist())}
            return [Page(x.filename,decode(z.read(x)),[],str(path.resolve()),x.filename,ordinals[id(x)]) for x in sorted(entries,key=lambda x:natural(x.filename))]
    if path.suffix.lower() not in EXT:raise ValueError("Неподдерживаемый тип файла")
    if path.stat().st_size>MAX_BYTES:raise ValueError("Файл слишком большой")
    return [Page(path.name,decode(path.read_bytes()),[],str(path.resolve()))]

def font_path(path=''):
    if path and Path(path).is_file(): return path
    wind=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    for p in (wind/'comic.ttf',wind/'arial.ttf',wind/'segoeui.ttf',Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')):
        if p.is_file():return str(p)
    raise RuntimeError('Не найден шрифт с кириллицей')

def normalized_box(box, im):
    x1,y1,x2,y2=[int(round(x)) for x in box]
    x1,x2=sorted((max(0,min(im.width,x1)),max(0,min(im.width,x2))))
    y1,y2=sorted((max(0,min(im.height,y1)),max(0,min(im.height,y2))))
    if x2-x1<12 or y2-y1<12:raise ValueError('Область слишком маленькая')
    return x1,y1,x2,y2

def region_points(reg):
    if reg.polygon:return [list(v) for v in reg.polygon]
    x,y,r,d=reg.box
    return [[x,y],[r,y],[r,d],[x,d]]

def validate_polygon(points,im):
    if not 3<=len(points)<=128:raise ValueError("Контур: от 3 до 128 точек")
    points=[[round(float(x)),round(float(y))] for x,y in points]
    if any(not (0<=x<=im.width and 0<=y<=im.height) for x,y in points):
        raise ValueError("Контур выходит за страницу")
    if len(set(map(tuple,points)))!=len(points):raise ValueError("Совпадающие точки контура")
    def orient(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    def crosses(a,b,c,d):
        def between(a,b,c):return min(a[0],b[0])<=c[0]<=max(a[0],b[0]) and min(a[1],b[1])<=c[1]<=max(a[1],b[1])
        o1,o2,o3,o4=orient(a,b,c),orient(a,b,d),orient(c,d,a),orient(c,d,b)
        return (o1*o2<0 and o3*o4<0) or (o1==0 and between(a,b,c)) or (o2==0 and between(a,b,d)) or (o3==0 and between(c,d,a)) or (o4==0 and between(c,d,b))
    n=len(points)
    for i in range(n):
        for j in range(i+2,n):
            if i==0 and j==n-1:continue
            if crosses(points[i],points[(i+1)%n],points[j],points[(j+1)%n]):raise ValueError("Контур пересекает сам себя")
    area=abs(sum(points[i][0]*points[(i+1)%n][1]-points[i][1]*points[(i+1)%n][0] for i in range(n)))/2
    if area<144:raise ValueError("Контур слишком маленький")
    b=list(normalized_box([min(v[0] for v in points),min(v[1] for v in points),max(v[0] for v in points),max(v[1] for v in points)],im))
    return points,b

def shape_mask(reg,b):
    x,y,r,d=b
    if not reg.polygon:
        a=np.zeros((d-y,r-x),np.uint8)
        l,t=max(x,reg.box[0]),max(y,reg.box[1]);rr,dd=min(r,reg.box[2]),min(d,reg.box[3])
        if l<rr and t<dd:a[t-y:dd-y,l-x:rr-x]=255
        return a
    canvas=Image.new("L",(r-x,d-y))
    ImageDraw.Draw(canvas).polygon([(px-x,py-y) for px,py in reg.polygon],fill=255)
    return np.array(canvas)

def stroke_mask(strokes,b,base=None):
    import cv2
    x,y,r,d=b
    result=np.zeros((d-y,r-x),np.uint8) if base is None else base.copy()
    for stroke in strokes:
        points=stroke.get("points",[]);radius=max(1,min(250,int(stroke.get("radius",5))))
        color=0 if stroke.get("erase") else 255
        if not points:continue
        coords=[(round(px)-x,round(py)-y) for px,py in points]
        cv2.circle(result,coords[0],radius,color,-1)
        for a,z in zip(coords,coords[1:]):
            cv2.line(result,a,z,color,2*radius+1);cv2.circle(result,z,radius,color,-1)
    return result

def region_contains(reg,x,y):
    if not (reg.box[0]<=x<=reg.box[2] and reg.box[1]<=y<=reg.box[3]):return False
    if not reg.polygon:return True
    import cv2
    return cv2.pointPolygonTest(np.asarray(reg.polygon,np.float32),(float(x),float(y)),False)>=0

def mask_hits_region(mask,b,other):
    l,t=max(b[0],other.box[0]),max(b[1],other.box[1]);r,d=min(b[2],other.box[2]),min(b[3],other.box[3])
    return l<r and t<d and bool(np.any((mask[t-b[1]:d-b[1],l-b[0]:r-b[0]]>0)&(shape_mask(other,(l,t,r,d))>0)))

def format_lines(text,font,draw,w):
    out=[]
    for para in text.splitlines():
        # Empty explicit lines are kept; wrapping uses entire words.
        words=para.split()
        if not words: out.append('');continue
        line=''
        for word in words:
            if draw.textlength(word,font=font)>w:return None
            candidate=f'{line} {word}'.strip()
            if draw.textlength(candidate,font=font)>w:
                out.append(line);line=word
            else:line=candidate
        out.append(line)
    return '\n'.join(out)

def style_font(reg):
    fp=Path(font_path(reg.font))
    sets=[
        ('comic.ttf','comicbd.ttf','comici.ttf','comicz.ttf'),
        ('arial.ttf','arialbd.ttf','ariali.ttf','arialbi.ttf'),
        ('arialn.ttf','arialnb.ttf','arialni.ttf','arialnbi.ttf'),
        ('segoeui.ttf','segoeuib.ttf','segoeuii.ttf','segoeuiz.ttf'),
        ('times.ttf','timesbd.ttf','timesi.ttf','timesbi.ttf'),
        ('DejaVuSans.ttf','DejaVuSans-Bold.ttf','DejaVuSans-Oblique.ttf','DejaVuSans-BoldOblique.ttf'),
    ]
    n=fp.name.casefold()
    for family in sets:
        names=[v.casefold() for v in family]
        if n in names:
            idx=names.index(n);target=(1 if reg.bold or idx&1 else 0)+(2 if reg.italic or idx&2 else 0)
            v=fp.with_name(family[target])
            if v.is_file():return str(v),False,False
    try:style=ImageFont.truetype(str(fp),12).getname()[1].casefold()
    except Exception:style=''
    return str(fp),bool(reg.bold and 'bold' not in style),bool(reg.italic and not any(x in style for x in ('italic','oblique')))

def styled_layer(text,f,gap,reg,fake_bold=False,fake_italic=False):
    d=ImageDraw.Draw(Image.new('RGBA',(1,1)))
    thick=max(1,f.size//22) if fake_bold else 0
    edge=1 if reg.outline else 0
    stroke=thick+edge
    bb=d.multiline_textbbox((0,0),text,font=f,spacing=gap,align=reg.align,stroke_width=stroke)
    reserve=f.size//3+3 if reg.underline else 0
    w=max(1,math.ceil(bb[2]-bb[0]+4));h=max(1,math.ceil(bb[3]-bb[1]+4+reserve))
    layer=Image.new('RGBA',(w,h),(0,0,0,0));draw=ImageDraw.Draw(layer)
    x,y=2-bb[0],2-bb[1]
    opposite='white' if reg.color.lower() not in ('#ffffff','white') else 'black'
    if edge:draw.multiline_text((x,y),text,font=f,fill=reg.color,spacing=gap,align=reg.align,stroke_width=stroke,stroke_fill=opposite)
    draw.multiline_text((x,y),text,font=f,fill=reg.color,spacing=gap,align=reg.align,stroke_width=thick,stroke_fill=reg.color)
    if reg.underline:
        lines=text.splitlines()
        lengths=[draw.textlength(line,font=f) for line in lines]
        max_len=max(lengths,default=0)
        stride=draw.textbbox((0,0),'A',font=f,stroke_width=stroke)[3]+gap+stroke
        ascent,descent=f.getmetrics()
        for i,(line,width) in enumerate(zip(lines,lengths)):
            if not line:continue
            offset=(max_len-width)/2 if reg.align=='center' else (max_len-width if reg.align=='right' else 0)
            line_y=y+i*stride+ascent+max(1,f.size//13)
            start=x+offset
            draw.line((start,line_y,start+width,line_y),fill=reg.color,width=max(1,f.size//16))
    if fake_italic:
        shear=.20;extra=int(h*shear)+2
        layer=layer.transform((w+extra,h),Image.Transform.AFFINE,(1,shear,-shear*h,0,1,0),resample=Image.Resampling.BICUBIC)
    if reg.glow:
        from PIL import ImageFilter
        radius=max(1,min(12,int(reg.glow_radius)));pad=radius*3
        padded=Image.new("RGBA",(layer.width+2*pad,layer.height+2*pad));padded.paste(layer,(pad,pad))
        alpha=padded.getchannel("A").filter(ImageFilter.GaussianBlur(radius));halo=Image.new("RGBA",padded.size,reg.glow_color);halo.putalpha(alpha)
        halo.alpha_composite(padded);layer=halo
    bounds=layer.getbbox()
    return layer.crop(bounds) if bounds else layer

@lru_cache(maxsize=128)
def _font_cmap(path):
    from fontTools.ttLib import TTFont
    font=TTFont(path,fontNumber=0,lazy=True)
    try:return frozenset((font.getBestCmap() or {}).keys())
    finally:font.close()


def font_for_text(reg,text):
    fp,fb,fi=style_font(reg)
    needed={ord(c) for c in text if not c.isspace()}
    def supports(path):
        try:return needed<=_font_cmap(str(path))
        except Exception:return False
    if supports(fp):return fp,fb,fi
    wind=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"
    for name in ("segoeui.ttf","arial.ttf","arialn.ttf","seguisym.ttf","meiryo.ttc","msgothic.ttc","malgun.ttf"):
        candidate=wind/name
        if not candidate.is_file():continue
        alt=copy.copy(reg);alt.font=str(candidate)
        path,bold,italic=style_font(alt)
        if supports(path):return path,bold,italic
    raise ValueError("Шрифт не содержит всех символов перевода; выберите другой шрифт")


def choose_text(text,w,h,reg):
    draw=ImageDraw.Draw(Image.new('RGB',(1,1)))
    margin=min(9,max(2,min(w,h)//12))
    maxw=w-2*margin;maxh=h-2*margin
    if maxw<=0 or maxh<=0:return None
    fp,fake_bold,fake_italic=font_for_text(reg,text)
    mode=reg.size_mode
    requested=min(max(8,int(reg.size)),160)
    maximum=160 if mode=='auto' else requested
    minimum=maximum if mode=='fixed' else (min(12,maximum) if mode=='auto' else 8)
    for sz in range(maximum,minimum-1,-1):
        f=ImageFont.truetype(fp,sz)
        allowance=max(2,sz//5) if fake_italic else 0
        wrapped=format_lines(text,f,draw,maxw-allowance-2)
        if wrapped is None:continue
        gap=max(1,sz//3 if reg.underline else sz//5)
        layer=styled_layer(wrapped,f,gap,reg,fake_bold,fake_italic)
        if layer.width<=maxw and layer.height<=maxh:
            x=margin if reg.align=='left' else (w-layer.width)//2
            if reg.align=='right':x=w-margin-layer.width
            y=margin if reg.valign=='top' else (h-margin-layer.height if reg.valign=='bottom' else (h-layer.height)//2)
            return f,wrapped,(int(x),int(y)),gap,1 if reg.outline else 0,layer
    return None


def fit_region_text(page, reg, b):
    """Fit translated text to its source box, or a verified enclosed white bubble.
    The original glyph box is never enlarged for cleanup.
    """
    import cv2
    x1,y1,x2,y2=b; w=x2-x1; h=y2-y1
    if not reg.polygon and not reg.mask_strokes and reg.mask_model!="manual" and reg.background=="auto":
        label=nameplate_mask(page.image.crop(b),reg)
        if label is not None:
            _,_,(l,t,r,d)=label
            fitted=choose_text(reg.text,r-l,d-t,reg)
            if fitted:return ((x1+l,y1+t,x1+r,y1+d),fitted)
    if reg.polygon:
        safe=ndi.binary_erosion(shape_mask(reg,b)>0,iterations=2)
        best=None
        # Find usable interior rectangles at several vertical positions and
        # heights. Keep all translated pixels within the user-defined contour.
        for center in (.5,.35,.65):
            for frac in (.95,.8,.65,.5,.35,.2):
                hh=max(12,round(h*frac));t=max(0,min(h-hh,round(h*center-hh/2)));d=t+hh
                if hh>h:continue
                columns=np.all(safe[t:d],axis=0)
                changes=np.flatnonzero(np.diff(np.r_[False,columns,False]))
                for l,r in zip(changes[::2],changes[1::2]):
                    if r-l<12:continue
                    trial=choose_text(reg.text,int(r-l),hh,reg)
                    if trial:
                        placed_y=t+trial[2][1]; placed_h=trial[-1].height
                        rank=(trial[0].size,-abs((placed_y+placed_h/2)-h/2)) if reg.valign=='center' else (trial[0].size,-placed_y if reg.valign=='top' else placed_y+placed_h)
                        if best is None or rank>best_rank:
                            best=((x1+int(l),y1+t,x1+int(r),y1+d),trial);best_rank=rank
        return best
    fitted=choose_text(reg.text,w,h,reg)
    best=(b,fitted) if fitted else None
    if reg.kind not in ("Реплика","Мысль","Мысли") or (fitted and fitted[0].size>=min(reg.size,max(20,round(page.image.width*15/770)))):
        return best
    pad=max(24,min(450,round(max(w,h)*1.4)))
    ex=max(0,x1-pad);ey=max(0,y1-pad);fx=min(page.image.width,x2+pad);fy=min(page.image.height,y2+pad)
    a=np.asarray(page.image.crop((ex,ey,fx,fy)),dtype=np.int16)
    white=((a.min(axis=2)>=235)&(a.max(axis=2)-a.min(axis=2)<=18)).astype(np.uint8)
    n,labels,stats,_=cv2.connectedComponentsWithStats(white,8)
    sub=labels[y1-ey:y2-ey,x1-ex:x2-ex]
    hits=np.bincount(sub.ravel(),minlength=n);hits[0]=0
    k=int(hits.argmax())
    if not hits[k] or hits[k]<.30*w*h:return best
    x,y,bw,bh,area=map(int,stats[k])
    if (x==0 and ex>0) or (y==0 and ey>0) or (x+bw==white.shape[1] and fx<page.image.width) or (y+bh==white.shape[0] and fy<page.image.height) or area>20*w*h:return best
    # Fill glyph-shaped holes only inside the original text box. Other
    # lettering and artwork remain obstacles, as do all neighboring boxes.
    comp=(labels==k)
    filled=ndi.binary_fill_holes(comp)
    comp[y1-ey:y2-ey,x1-ex:x2-ex]=filled[y1-ey:y2-ey,x1-ex:x2-ex]
    for other in [q for q in page.regions if q is not reg]+[Region(box,kind="Звук") for box in page.protected_boxes]:
        ox1,oy1,ox2,oy2=other.box
        l,t=max(0,ox1-ex),max(0,oy1-ey);r,d=min(fx-ex,ox2-ex),min(fy-ey,oy2-ey)
        if l<r and t<d:comp[t:d,l:r]=False
    safe=ndi.binary_erosion(comp,iterations=3)
    # Search centered rectangles of several aspect ratios; verify every pixel
    # against the enclosed component before fitting the text.
    cx=x+bw//2;cy=y+bh//2
    centers={(cx,cy),((x1+x2)//2-ex,(y1+y2)//2-ey)}
    for cx,cy in sorted(centers):
        for f_h in (.90,.80,.70,.60,.50,.40,.30):
            hh=max(12,round(bh*f_h));t=cy-hh//2;d=t+hh
            if t<0 or d>safe.shape[0] or not 0<=cx<safe.shape[1]:continue
            columns=np.all(safe[t:d],axis=0)
            if not columns[cx]:continue
            left=cx;right=cx+1
            while left>0 and columns[left-1]:left-=1
            while right<len(columns) and columns[right]:right+=1
            ww=right-left
            if ww<12:continue
            if best and ww<=w and hh<=h:continue
            trial=choose_text(reg.text,ww,hh,reg)
            if trial and (best is None or trial[0].size>best[1][0].size):
                best=((ex+left,ey+t,ex+right,ey+d),trial)
    return best


def _flat_color_mask(rgb,bg):
    """Safe exact chromatic glyph mask for an enclosed flat light/dark crop.
    Distinct colors and isolated punctuation don't depend on OCR line boxes.
    """
    a=rgb.astype(np.int16); delta=np.max(np.abs(a-np.asarray(bg,dtype=np.int16)),axis=2)
    if not (min(bg)>=235 or max(bg)<=22):return None
    edge=np.concatenate((delta[0],delta[-1],delta[:,0],delta[:,-1]))
    if np.mean(edge<=5)<.995 or np.mean(delta<=5)<.40:return None
    mask=(delta>3).astype(np.uint8)*255
    # A nonuniform extreme border may mean a clipped letter or panel contour.
    if mask[0].any() or mask[-1].any() or mask[:,0].any() or mask[:,-1].any():return None
    return mask


def assess_background(crop):
    a=np.asarray(crop,dtype=np.int16)
    n=max(1,min(4,a.shape[0]//5,a.shape[1]//5))
    edge=np.concatenate((a[:n].reshape(-1,3),a[-n:].reshape(-1,3),a[:,:n].reshape(-1,3),a[:,-n:].reshape(-1,3)),axis=0)
    # Dominant background should occupy most boundary; text should not touch edge.
    med=np.median(edge,axis=0)
    ratio=float(np.mean(np.max(np.abs(edge-med),axis=1)<30))
    return tuple(int(v) for v in med),ratio

def _clean_pixels(rgb,mask,bg,complex_background,cleanup_model,radius=2,context=None):
    import cv2
    result=rgb.copy()
    if cleanup_model=="flux":
        from ai_bridge import restore_flux
        if context is not None:
            extended,offset=context
            x,y=offset;h,w=mask.shape
            full=np.array(extended.convert("RGB"));m=np.zeros(full.shape[:2],np.uint8)
            m[y:y+h,x:x+w]=mask
            result=restore_flux(full,m)[y:y+h,x:x+w].copy();_record_neural("flux");return result
        result=restore_flux(rgb,mask);_record_neural("flux");return result
    if cleanup_model!="opencv":
        from lama_bridge import restore
        if context is not None:
            extended,offset=context; x,y=offset; h,w=mask.shape
            full=np.array(extended.convert("RGB")); m=np.zeros(full.shape[:2],np.uint8)
            m[y:y+h,x:x+w]=mask
            result[mask>0]=restore(full,m,cleanup_model)[y:y+h,x:x+w][mask>0]
            _record_neural(cleanup_model);return result
        result[mask>0]=restore(rgb,mask,cleanup_model)[mask>0]
        _record_neural(cleanup_model);return result
    if complex_background:
        # OpenCV cannot reconstruct a fully masked crop from itself.
        # Use actual surrounding source pixels, then paste strictly through mask.
        if np.mean(mask>0)>.85 and context is not None:
            extended,(x,y)=context;h,w=mask.shape
            full=np.array(extended.convert("RGB"));m=np.zeros(full.shape[:2],np.uint8)
            m[y:y+h,x:x+w]=mask
            if np.count_nonzero(m==0)<32:raise ValueError("Недостаточно исходного фона для восстановления")
            reconstructed=cv2.inpaint(full,m,max(2,radius+1),cv2.INPAINT_TELEA)[y:y+h,x:x+w]
        else:
            if np.count_nonzero(mask==0)<32:raise ValueError("Недостаточно исходного фона для восстановления; уточните маску")
            reconstructed=cv2.inpaint(rgb,mask,max(2,radius+1),cv2.INPAINT_TELEA)
        result[mask>0]=reconstructed[mask>0]
    else:result[mask>0]=bg
    return result

def _finish_cleanup(rgb,mask,bg,complex_background,cleanup_model,radius,context,mask_expand,two_pass):
    """Expand only within the selected crop; optional cleanup + neural refinement."""
    import cv2
    base=mask.copy()
    extra=max(0,min(16,int(mask_expand)))
    if extra:
        mask=cv2.dilate(base,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*extra+1,2*extra+1)))
        mask[0,:]=mask[-1,:]=mask[:,0]=mask[:,-1]=0
        # Large expanded masks are advisory; the pre-expansion safety checks remain.
    if not two_pass or not mask.any():
        restored=_clean_pixels(rgb,mask,bg,complex_background,cleanup_model,radius,context)
        restored[mask==0]=rgb[mask==0]
        return Image.fromarray(restored),mask
    # Stage 1: erase the complete glyph and outline using the wider mask.
    first=_clean_pixels(rgb,mask,bg,True,"opencv",radius+extra,context)
    # Stage 2: refine the inner region, using the newly cleaned perimeter as context.
    inner=base.copy() if extra else cv2.erode(base,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(3,3)))
    if not inner.any():inner=base
    inner[mask==0]=0
    neural=cleanup_model if cleanup_model!="opencv" else "lama"
    stage2_context=None
    if neural!="opencv" and context is not None:
        extended,offset=context
        extended=extended.copy()
        extended.paste(Image.fromarray(first),offset)
        stage2_context=(extended,offset)
    final=_clean_pixels(first,inner,bg,True,neural,radius,stage2_context)
    final[mask==0]=rgb[mask==0]
    return Image.fromarray(final),mask

def restore_text_background(crop,bg,complex_background=False,cleanup_model="opencv",mask_model="legacy",context=None,mask_expand=0,two_pass=False):
    """Remove glyph pixels only; preserve all other pixels exactly."""
    import cv2
    rgb=np.array(crop.convert('RGB'))
    h,w=rgb.shape[:2]
    if cleanup_model in ("adaptive","smart_adaptive"):
        if two_pass:raise ValueError("Адаптивный клинер: отключите ручной двухпроходный режим")
        from adaptive_cleaner import execute
        if cleanup_model=="smart_adaptive":from smart_cleaner import execute
        tile,mask,_=execute(crop,context,expand=mask_expand)
        return tile,mask
    if cleanup_model=="smart":
        import time
        start=time.monotonic()
        # Classify using pixels OUTSIDE the proposed glyph mask rather than
        # edge uniformity alone: pale facades and dark textured backgrounds
        # can otherwise look deceptively flat at the perimeter.
        mode="lama";extra=max(mask_expand,2)
        if two_pass:
            # Honor explicit two-pass selection. The second pass is restricted
            # to the inner glyph mask and never expands into adjacent artwork.
            first,first_mask=restore_text_background(crop,bg,True,"lama",mask_model,context,extra,True)
            return first,first_mask
        try:
            cheap,cheap_mask=restore_text_background(crop,bg,True,"opencv",mask_model,None,extra,False)
            samples=rgb[cheap_mask==0].astype(float)
            coverage=float(np.mean(cheap_mask>0))
            if len(samples)>32:
                middle=np.median(samples,axis=0)
                spread=float(np.percentile(np.max(np.abs(samples-middle),axis=1),95))
                # Truly flat speech bubble: fill only masked pixels.
                if spread<=3.5:
                    flat=rgb.copy();flat[cheap_mask>0]=np.rint(middle).astype(np.uint8)
                    first,first_mask=Image.fromarray(flat),cheap_mask;mode="opencv"
                else:
                    # Lightweight gradient recovery only for a small mask on a
                    # well-approximated planar RGB surface.
                    ys,xs=np.where(cheap_mask==0);stride=max(1,len(xs)//4000)
                    design=np.column_stack([np.ones(len(xs[::stride])),xs[::stride]/max(w,1),ys[::stride]/max(h,1)])
                    vals=rgb[ys[::stride],xs[::stride]].astype(float)
                    coef=np.linalg.lstsq(design,vals,rcond=None)[0]
                    residual=np.max(np.abs(vals-design@coef),axis=1)
                    if coverage<.22 and float(np.percentile(residual,95))<3:
                        first,first_mask=cheap,cheap_mask;mode="opencv"
                    else:
                        first,first_mask=restore_text_background(crop,bg,True,"lama",mask_model,context,extra,two_pass)
            else:
                first,first_mask=restore_text_background(crop,bg,True,"lama",mask_model,context,extra,two_pass)
        except (ValueError,RuntimeError):
            first,first_mask=restore_text_background(crop,bg,True,"lama","hybrid",context,extra,False)
        # Verify not just OCR hits inside the chosen mask: an unchanged
        # source string at the same place is a strong residual signal even
        # when the original mask missed the letters.
        import unicodedata
        def normalized(t):return "".join(ch for ch in unicodedata.normalize("NFC",str(t)).casefold() if ch.isalnum())
        try:before=_ocr_lines(crop,min_score=.55,details=True)
        except Exception:before=[]
        def residues(im,m):
            try:
                after=_ocr_lines(im,min_score=.55,details=True)
                persistent=0
                for box,score,txt in after:
                    word=normalized(txt)
                    if len(word)<2:continue
                    if any(normalized(t)==word and _intersect(box,ob)>=.45*min(_area(box),_area(ob)) for ob,sc,t in before):
                        persistent+=1
                inside=sum(1 for (x1,y1,x2,y2),score,txt in after if np.mean(m[y1:y2,x1:x2]>0)>.12)
                return persistent,inside
            except Exception:return None
        r1=residues(first,first_mask)
        result,mask=first,first_mask;best=r1
        if r1 and any(r1):
            try:
                second,second_mask=restore_text_background(crop,bg,True,"lama" if mode=="opencv" else "anime_lama",mask_model,context,min(16,extra+2),False)
                r2=residues(second,second_mask)
                # Fewer OCR hits alone cannot authorize a larger erase.
                added=int(np.count_nonzero((second_mask>0)&(first_mask==0)))
                budget=max(12,min(round(w*h*.025),round(np.count_nonzero(first_mask)*.35)))
                if r2 is not None and r2<r1 and np.mean(second_mask>0)<.85 and added<=budget:
                    result,mask=second,second_mask;best=r2
            except Exception:pass
        if best and best[0]:
            raise ValueError("Smart: исходный текст сохранился после восстановления; требуется уточнить маску")
        try:
            import chapter_tools as ct
            ct.event("smart_clean",model=mode,mask=mask_model,expand=extra,two_pass=two_pass,elapsed_ms=round((time.monotonic()-start)*1000),warning_count=int(sum(r1 or (0,0))))
        except Exception:pass
        return result,mask
    if cleanup_model=="flux":raise ValueError("FLUX удалён; выберите Big-LaMa")
    if mask_model=="hybrid":
        # CTD is a better first candidate on patterned/colored art, while the
        # exact chromatic mask wins on enclosed flat backgrounds.
        exact=_flat_color_mask(rgb,bg)
        order=("legacy","ctd") if exact is not None or not complex_background else ("ctd","legacy")
        last=None
        for method in order:
            try:return restore_text_background(crop,bg,complex_background,cleanup_model,method,context,mask_expand,two_pass)
            except (ValueError,RuntimeError) as err:last=err
        raise last
    if mask_model=="ctd":
        from ctd_adapter import glyph_mask
        mask=glyph_mask(crop)
        mask[0,:]=0;mask[-1,:]=0;mask[:,0]=0;mask[:,-1]=0
        if not mask.any():raise ValueError("CTD: текст не найден в выбранной области")
        if np.mean(mask>0)>.65:raise ValueError("CTD: слишком широкая маска, уточните область")
        return _finish_cleanup(rgb,mask,bg,complex_background,cleanup_model,2,context,mask_expand,two_pass)
    if mask_model!="legacy":raise ValueError("Unknown mask model")
    # Uniform enclosed black/white typography can be removed exactly by color
    # difference, including colored punctuation and antialiasing. Do not rely
    # on OCR boxes or heuristic dilation for this verified flat case.
    if cleanup_model=="opencv" and not two_pass:
        mask=_flat_color_mask(rgb,bg)
        if mask is not None:
            return _finish_cleanup(rgb,mask,bg,False,cleanup_model,2,context,mask_expand,False)
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    # OCR lines restrict the glyph search to actual typography. Small
    # hand-selected crops may be too small; in that case use geometry only.
    padded=Image.new('RGB',(max(w,100)+24,max(h,70)+24),bg)
    padded.paste(crop,(12,12))
    lines=_ocr_lines(padded)
    local=[]
    for b in lines:
        x1,y1,x2,y2=b
        x1=max(0,x1-12);y1=max(0,y1-12);x2=min(w,x2-12);y2=min(h,y2-12)
        if x2>x1 and y2>y1:local.append((x1,y1,x2,y2))
    if not local:local=[(1,1,w-1,h-1)]
    mask=np.zeros((h,w),np.uint8)
    for x1,y1,x2,y2 in local:
        if x2-x1<5 or y2-y1<5:continue
        g=gray[y1:y2,x1:x2]
        lh=max(8,y2-y1)
        # Background polarity: original dark lettering on light panels,
        # or bright lettering on dark panels. Contrast is measured locally.
        sm=cv2.GaussianBlur(g,(0,0),max(2,lh/8))
        dark=(g<np.clip(float(np.median(g))-38,55,145)) & (g.astype(float)<sm.astype(float)+12)
        light=(g>np.clip(float(np.median(g))+38,135,230)) & (g.astype(float)>sm.astype(float)-12)
        chosen=light if np.mean(bg)<115 else dark
        binary=(chosen.astype(np.uint8)*255)
        n,labels,stats,_=cv2.connectedComponentsWithStats(binary,8)
        keep=np.zeros_like(binary)
        for k in range(1,n):
            x,y,cw,ch,area=stats[k]
            if area<2 or cw>max(12,lh*2.0) or ch>max(6,lh*.98):continue
            if (cw>lh*.95 and ch<=2) or (ch>lh*.90 and cw<=2):continue
            keep[labels==k]=255
        mask[y1:y2,x1:x2]|=keep
    if not mask.any():
        if not lines and np.max(np.ptp(rgb.astype(np.int16),axis=(0,1)))<24:
            return crop.copy(),mask
        raise ValueError('Не удалось выделить исходные буквы; уточните область')
    if float(np.mean(mask>0))>.50:raise ValueError('Слишком много деталей фона; уменьшите область')
    # Include antialiased edges and thin white outlines around dark lettering.
    line_h=np.median([y2-y1 for x1,y1,x2,y2 in local])
    radius=max(1,min(4,int(round(line_h/13))))
    mask=cv2.dilate(mask,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*radius+1,2*radius+1)))
    if cleanup_model != "opencv":
        expanded=cv2.dilate(mask,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(3,3)))
        if np.mean(expanded>0)<.65:mask=expanded
    # Never erase any pixel outside the rectangle and keep its extreme border.
    mask[0,:]=0;mask[-1,:]=0;mask[:,0]=0;mask[:,-1]=0
    if float(np.mean(mask>0))>.65:raise ValueError('Маска слишком широкая; уточните область')
    return _finish_cleanup(rgb,mask,bg,complex_background,cleanup_model,radius,context,mask_expand,two_pass)


def _colored_caption(reg):
    if reg.kind=="Название":return True
    if reg.kind!="Повествование" or not 1<=len(reg.source_text.strip())<=30:return False
    rgb=ImageColor.getrgb(reg.color)[:3]
    return max(rgb)-min(rgb)>=65

def _coherent_color_title(crop,reg):
    """Recognized single-color header on a virtually white rectangular
    background, including a glyph clipped by the outer image edge.
    Do not use for dialogue or any mixed-color illustration.
    """
    import cv2
    if reg.kind!="Название" or not reg.source_text.strip() or crop.width<2*crop.height:return None
    color=np.asarray(ImageColor.getrgb(reg.color)[:3],dtype=np.int16)
    if np.ptp(color)<65:return None
    a=np.asarray(crop,dtype=np.int16);delta=np.max(255-a,axis=2);chroma=np.ptp(a,axis=2)
    if np.mean(delta<=8)<.35:return None
    core=delta>45
    if np.count_nonzero(core)<8 or core.mean()>.62:return None
    hue=(np.argmax(a,axis=2)==int(np.argmax(color)))&(np.argmin(a,axis=2)==int(np.argmin(color)))
    ink=core&hue&(chroma>=30)
    # Almost every high-contrast pixel must be the same hue. This is what
    # excludes artwork/textures and preserves arbitrary other-color details.
    if np.count_nonzero(ink)<.97*np.count_nonzero(core):return None
    near=cv2.dilate(ink.astype(np.uint8),cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(7,7)))>0
    mask=(delta>4)&((hue&(chroma>=3))|near)
    return (255,255,255),mask.astype(np.uint8)*255

def _colored_residual(src,dst,reg):
    if not _colored_caption(reg):return False
    color=np.asarray(ImageColor.getrgb(reg.color)[:3],dtype=np.int16)
    if np.ptp(color)<65:return False
    a=np.asarray(src,dtype=np.int16);b=np.asarray(dst,dtype=np.int16)
    hue=(np.argmax(a,axis=2)==int(np.argmax(color)))&(np.argmin(a,axis=2)==int(np.argmin(color)))
    strong=(np.ptp(a,axis=2)>=55)&hue
    unchanged=np.max(np.abs(a-b),axis=2)<=12
    return np.count_nonzero(strong&unchanged)>=max(8,round(strong.size*.001))

def contextual_flat_glyphs(page, b, preferred=None, allow_color=False):
    """Recover isolated neutral ink in a truly flat connected panel.
    A rectangular crop perimeter is never proof that every dark pixel is ink.
    Analyze a larger neighborhood, fill enclosed holes only, and protect
    saturated artwork, long lines and non-enclosed edges. Return a mask in b.
    """
    import cv2
    x,y,r,d=b;w=r-x;h=d-y
    if min(w,h)<8 or w*h>1_000_000:return None
    pad=max(16,min(80,round(min(w,h)*.45)))
    ex,ey=max(0,x-pad),max(0,y-pad);er,ed=min(page.image.width,r+pad),min(page.image.height,d+pad)
    a=np.asarray(page.image.crop((ex,ey,er,ed)),dtype=np.int16)
    sl=np.s_[y-ey:d-ey,x-ex:r-ex];c=a[sl]
    white=(c.min(2)>=232)&(np.ptp(c,axis=2)<=20);black=c.max(2)<=30
    if preferred=="white":select=white
    elif preferred=="black":select=black
    else:select=white if white.mean()>=black.mean() else black
    neutral=select.mean()>=.45
    if neutral:
        bg=np.median(c[select],axis=0).round().astype(np.int16)
        if not (min(bg)>=235 or max(bg)<=22):return None
    else:
        if preferred in ("white","black"):return None
        # A pale or dark solid-tinted caption may have subtle texture. Require
        # one dominant color and a connected interior; never use solid fill
        # on this class (render_page uses contextual inpainting).
        flat=c.reshape(-1,3)
        q=(flat.astype(np.int32)//12);keys=q[:,0]*484+q[:,1]*22+q[:,2]
        counts=np.bincount(keys);key=int(counts.argmax())
        if counts[key]<len(flat)*.25:return None
        bg=np.median(flat[keys==key],axis=0).round().astype(np.int16)
        if 65<=float(bg.mean())<=110:return None
    delta=np.max(np.abs(a-bg),axis=2);near=delta<=(8 if neutral else 16)
    n,labels,stats,_=cv2.connectedComponentsWithStats(near.astype(np.uint8),8)
    hits=np.bincount(labels[sl].ravel(),minlength=n);hits[0]=0
    k=int(hits.argmax())
    if hits[k]<.37*w*h:return None
    comp=labels==k
    filled=ndi.binary_fill_holes(comp)
    holes=filled&~comp
    n,lab,stat,_=cv2.connectedComponentsWithStats(holes.astype(np.uint8),8)
    keep=np.zeros_like(holes); risk=np.zeros_like(holes); chroma=np.ptp(a,axis=2)
    color_lines=[]
    if allow_color and neutral:
        try:color_lines=_ocr_lines(page.image.crop(b),min_score=.30,details=True)
        except Exception:pass
    for j,(xx,yy,ww,hh,area) in enumerate(stat[1:],1):
        if not (xx<r-ex and yy<d-ey and xx+ww>x-ex and yy+hh>y-ey):continue
        if area<1 or area>.22*w*h or ww>max(12,.93*w) or hh>max(12,.93*h):continue
        if (ww>max(12,.55*w) and hh<=max(3,ww*.055)) or (hh>max(12,.55*h) and ww<=max(3,hh*.055)):continue
        sub=np.s_[yy:yy+hh,xx:xx+ww];component=lab[sub]==j
        core=component&(delta[sub]>44)
        if not core.any():continue
        # Colored illustration fragments are not neutral speech ink. Keep them
        # untouched; colored glyphs need a dedicated color/CTD mask or manual force.
        # A black period may touch a colored ornament. Isolate compact,
        # near-neutral dark/bright punctuation conservatively rather than
        # fill the whole mixed-color connected component.
        if float(np.mean(chroma[sub][core]<=32))<.70:
            # A colored heading is a separate verified use case: accept
            # chromatically coherent enclosed glyph components only when a
            # recognized source text line also supports their geometry.
            if color_lines:
                cb=(xx-(x-ex),yy-(y-ey),xx+ww-(x-ex),yy+hh-(y-ey))
                supported=any(_intersect(cb,line)>=.45*_area(cb) for line,score,txt in color_lines if txt.strip())
                pixels=a[sub][core];dominant=np.argmax(pixels,axis=1);low=np.argmin(pixels,axis=1)
                coherent=(np.bincount(dominant,minlength=3).max()/len(pixels)>=.78 and np.bincount(low,minlength=3).max()/len(pixels)>=.65)
                if supported and coherent:
                    keep[sub]|=component;continue
            neutral_core=core&(chroma[sub]<=24)
            nn,ll,ss,_=cv2.connectedComponentsWithStats(neutral_core.astype(np.uint8),8)
            for u,(ux,uy,uw,uh,ua) in enumerate(ss[1:],1):
                cc=ll==u
                if ua<3:continue
                risk[sub]|=cc
                if (uw<=max(12,min(42,.16*w)) and uh<=max(12,min(42,.22*h)) and
                    .43<=uw/max(1,uh)<=2.30 and ua>=.42*uw*uh):
                    dil=cv2.dilate(cc.astype(np.uint8),np.ones((3,3),np.uint8))>0
                    keep[sub]|=dil&component&(chroma[sub]<=32)
            continue
        keep[sub]|=component
    return tuple(map(int,bg)),keep[sl].astype(np.uint8)*255,risk[sl]

def restore_region_mask(page,reg,b,crop,bg,complex_background,mask_only=False):
    """Use one final pixel mask for all backends; corrections apply before reconstruction."""
    rgb=np.array(crop);h,w=rgb.shape[:2]
    allowed=shape_mask(reg,b)
    if reg.mask_model=="manual":
        base=np.zeros((h,w),np.uint8)
    elif reg.background in ("white","black"):
        base=allowed.copy()
    else:
        # Only derive a glyph mask here. Model selection comes after clipping.
        _,base=restore_text_background(crop,bg,True,"opencv",reg.mask_model,None,reg.mask_expand,False)
    mask=stroke_mask(reg.mask_strokes,b,base)
    mask[allowed==0]=0
    # In a flat panel the brush can graze its outline; do not silently erase
    # the drawing. Explicit force is the escape hatch for intentional retouching.
    if reg.background=="auto" and not reg.force and not reg.polygon and reg.kind in ("Реплика","Мысли","Мысль","Повествование","Название"):
        guard=contextual_flat_glyphs(page,b,reg.background,allow_color=_colored_caption(reg))
        if guard is not None:
            _,safe,risk=guard
            dropped=(mask>0)&risk&(safe==0)
            if np.count_nonzero(dropped)>=8:
                raise ValueError("Маска касается неоднозначного штриха у рисунка; уточните кисть")
            mask[safe==0]=0
    if not mask.any():raise ValueError("Маска пуста или выходит за безопасный контур: уточните область")
    if reg.mask_model!="manual" and np.mean(mask>0)>.85 and reg.background=="auto":raise ValueError("Маска слишком широкая; уточните контур")
    for other in protected_regions(page,reg):
        if mask_hits_region(mask,b,other):
            raise ValueError("Маска пересекает соседнюю область; уточните контур или используйте ластик")
    if mask_only:return crop.copy(),mask
    if reg.background in ("white","black"):
        output=rgb.copy();output[mask>0]=bg;return Image.fromarray(output),mask
    context=None
    model=reg.cleanup_model
    if model=="smart":model="lama" if complex_background else "opencv"
    if model in ("adaptive","smart_adaptive"):
        # Explicit brush/polygon stays in control. No automatic mask replaces manual edits.
        from model_manager import model_path
        model="anime_lama" if model_path("anime-manga-big-lama.pt").is_file() else "lama" if model_path("big-lama.pt").is_file() else "opencv"
        if model=="opencv" and complex_background:raise ValueError("Установите LaMa для ручного восстановления сложного фона")
    if model!="opencv" or reg.two_pass or np.mean(mask>0)>.85:
        x,y,r,d=b;pad=max(40,min(160,max(w,h)//2))
        ex=max(0,x-pad);ey=max(0,y-pad)
        context=(page.image.crop((ex,ey,min(page.image.width,r+pad),min(page.image.height,d+pad))),(x-ex,y-ey))
    # In manual mode use the actual unmasked surroundings to decide between
    # flat fill and inpainting, never an assumed color from the removed letters.
    outside=rgb[mask==0]
    if len(outside)>32:
        med=np.median(outside,axis=0)
        if np.percentile(np.max(np.abs(outside.astype(float)-med),axis=1),95)<=3:
            bg=tuple(np.rint(med).astype(int));complex_background=False
        else:complex_background=True
    return _finish_cleanup(rgb,mask,bg,complex_background,model,2,context,0,reg.two_pass)

def contrast_ratio(a,b):
    def luminance(rgb):
        q=np.asarray(rgb,dtype=float)/255
        return float(np.sum(np.where(q<=.04045,q/12.92,((q+.055)/1.055)**2.4)*[.2126,.7152,.0722]))
    x,y=sorted((luminance(a),luminance(b)))
    return (y+.05)/(x+.05)


def nameplate_mask(crop,reg):
    """Recognize only short horizontal labels with an almost rectangular,
    connected pale interior; preserve the colored frame and corner fastener.
    """
    if reg.kind!="Повествование" or len(reg.source_text.strip() or reg.text.strip())>12 or len(reg.text)>32:return None
    a=np.asarray(crop.convert("RGB"),dtype=np.int16);h,w=a.shape[:2]
    if h<14 or w/h<1.35:return None
    pale=(a.min(2)>=215)&(a.max(2)-a.min(2)<=32)
    lab,n=ndi.label(pale,structure=np.ones((3,3)));counts=np.bincount(lab.ravel());counts[0]=0
    k=int(counts.argmax())
    if not k:return None
    comp=lab==k
    if comp.mean()<.35:return None
    filled=ndi.binary_fill_holes(comp|ndi.binary_closing(comp,iterations=2));yy,xx=np.where(comp)
    l,t,r,d=int(xx.min()),int(yy.min()),int(xx.max()+1),int(yy.max()+1)
    if (r-l)<.65*w or (d-t)<.55*h or filled.sum()/((r-l)*(d-t))<.85:return None
    holes=filled&~comp
    if not .022<=holes.mean()<=.38:return None
    # The central interior has a solid white background even if the border
    # accounts for the crop's median color.
    bg=np.rint(np.median(a[comp],axis=0)).astype(np.int16)
    safe=ndi.binary_erosion(filled,iterations=1)
    strong=(np.max(np.abs(a-bg),axis=2)>5)
    mask=safe&strong
    if np.count_nonzero(holes&~mask)>max(3,round(holes.sum()*.04)):return None
    if mask.mean()>.46:return None
    hh=max(10,round((d-t)*.72));top=t+(d-t-hh)//2;bottom=top+hh
    if bottom>h:return None
    columns=np.all(safe[top:bottom],axis=0)
    cx=(l+r)//2
    if not columns[cx]:return None
    left=cx;right=cx+1
    while left>0 and columns[left-1]:left-=1
    while right<w and columns[right]:right+=1
    if right-left<12 or bottom-top<10:return None
    return tuple(int(v) for v in bg),mask.astype(np.uint8)*255,(left,top,right,bottom)


def panel_interior_mask(crop):
    """Only deterministic enclosed, flat interiors: never select the frame.
    Holes in a connected uniform background identify enclosed lettering.
    Reject textured or poorly supported cases; no arbitrary threshold expansion.
    """
    import cv2
    rgb=np.array(crop.convert("RGB"));h,w=rgb.shape[:2]
    if min(h,w)<20:return None
    inner=rgb[3:-3,3:-3].reshape(-1,3)
    # Choose dominant near-flat color, not the median of a colored perimeter.
    quant=(inner.astype(np.int32)//12);keys=quant[:,0]*484+quant[:,1]*22+quant[:,2]
    counts=np.bincount(keys);idx=int(counts.argmax())
    if counts[idx]<len(inner)*.40:return None
    bg=np.median(inner[keys==idx],axis=0).round().astype(np.uint8)
    delta=np.max(np.abs(rgb.astype(np.int16)-bg.astype(np.int16)),axis=2)
    flat=(delta<=5).astype(np.uint8)
    n,labels,stats,_=cv2.connectedComponentsWithStats(flat,8)
    if n<=1:return None
    k=1+int(np.argmax(stats[1:,cv2.CC_STAT_AREA]));comp=labels==k
    if comp.mean()<.37:return None
    filled=ndi.binary_fill_holes(comp)
    mask=filled&~comp
    if not .003<=mask.mean()<=.48:return None
    # Require sufficient local background and forbid large non-glyph holes.
    n,lab,stat,_=cv2.connectedComponentsWithStats(mask.astype(np.uint8),8)
    if any(v[4]>.18*w*h or v[2]>.85*w or v[3]>.85*h for v in stat[1:]):return None
    if np.any(mask[0]) or np.any(mask[-1]) or np.any(mask[:,0]) or np.any(mask[:,-1]):return None
    return tuple(int(v) for v in bg),mask.astype(np.uint8)*255


def protected_regions(page,reg):
    others=[q for q in page.regions if q.region_id!=reg.region_id]
    others += [saved_result(q) for q in others if q.saved_approved is not None and not q.approved]
    return others+[Region(list(b),kind="Звук") for b in page.protected_boxes]


def clipped_glyph_box(page,reg,b):
    """Conservative repair of connected ink crossing an automatic box edge.
    Only use a small bounded white-panel neighborhood; never absorb a neighbor,
    a long border, colored drawing, or change manual contours.
    """
    import cv2
    if reg.polygon or reg.mask_strokes or reg.mask_model=="manual" or reg.background!="auto" or reg.kind not in ("Реплика","Мысли"):return b
    x,y,r,d=b;w,h=r-x,d-y;pad=max(4,min(24,round(min(w,h)*.25)))
    ex,ey=max(0,x-pad),max(0,y-pad);er,ed=min(page.image.width,r+pad),min(page.image.height,d+pad)
    a=np.asarray(page.image.crop((ex,ey,er,ed)))
    white=(a.min(2)>235)&(a.max(2).astype(int)-a.min(2)<18)
    # Only ordinary white bubbles: all strips close to the box predominantly white.
    if min(float(white[:pad].mean()),float(white[-pad:].mean()),float(white[:,:pad].mean()),float(white[:,-pad:].mean()))<.62:return b
    dark=(a.max(2)<125).astype(np.uint8)
    n,labels,stats,_=cv2.connectedComponentsWithStats(dark,8)
    local=(x-ex,y-ey,r-ex,d-ey);l,t,rr,dd=local
    hits=set(np.unique(labels[t:dd,l:rr]))-{0}
    out=list(b)
    for k in hits:
        a0,a1,ww,hh,area=map(int,stats[k])
        if area<3 or ww>max(12,w*.75) or hh>max(12,min(h*.8,w*1.25)):continue
        if a0==0 or a1==0 or a0+ww==dark.shape[1] or a1+hh==dark.shape[0]:continue
        if l<=a0 and t<=a1 and a0+ww<=rr and a1+hh<=dd:continue
        q=[max(ex,ex+a0-2),max(ey,ey+a1-2),min(er,ex+a0+ww+2),min(ed,ey+a1+hh+2)]
        candidate=_union([out,q])
        if any(_intersect(candidate,other.box)>_intersect(b,other.box) for other in protected_regions(page,reg)):continue
        out=candidate
    return tuple(out)


def block_mask(reg,b):
    boundary=shape_mask(reg,b)
    base=np.zeros_like(boundary) if reg.mask_model=="manual" else boundary
    mask=stroke_mask(reg.mask_strokes,b,base)
    mask[boundary==0]=0
    if not mask.any():raise ValueError("Маска плашки пуста")
    return mask

def restore_block(page,reg,b):
    """Explicit entire-block mask, contextual reconstruction and exact outside preservation."""
    x1,y1,x2,y2=b;w=x2-x1;h=y2-y1
    if w*h>1_000_000:raise ValueError("Плашка слишком велика; разделите её на меньшие области")
    pad=max(60,min(180,max(w,h)//2))
    ext=(max(0,x1-pad),max(0,y1-pad),min(page.image.width,x2+pad),min(page.image.height,y2+pad))
    xx,yy=x1-ext[0],y1-ext[1]
    full=np.array(page.image.crop(ext));mask=np.zeros(full.shape[:2],np.uint8)
    mask[yy:yy+h,xx:xx+w]=block_mask(reg,b)
    context=full[mask==0]
    if len(context)<64:raise ValueError("Недостаточно исходного фона вокруг плашки")
    # Flat backdrop can be safely restored without inference; otherwise use LaMa.
    median=np.median(context,axis=0)
    if np.percentile(np.max(np.abs(context.astype(float)-median),axis=1),95)<=3:
        return Image.new("RGB",(w,h),tuple(round(float(v)) for v in median))
    from lama_bridge import restore
    model=reg.cleanup_model if reg.cleanup_model in ("lama","anime_lama") else "lama"
    result=restore(full,mask,model);_record_neural(model)
    return Image.fromarray(result[yy:yy+h,xx:xx+w].copy())

def _guarded_residual(page_crop, restored, mask, color):
    """Spot strong glyph-shaped neutral islands that remained outside the
    verified clean mask, e.g. a clipped kana or isolated punctuation near
    the balloon edge. Never erase the ambiguous island automatically.
    """
    import cv2
    src=np.asarray(page_crop,dtype=np.int16);dst=np.asarray(restored,dtype=np.int16)
    h,w=dst.shape[:2];delta=np.max(np.abs(dst-np.asarray(color)),axis=2)
    same=np.max(np.abs(src-dst),axis=2)<=12
    neutral=np.ptp(dst,axis=2)<=32
    ink=((dst.max(2)<125) if np.mean(color)>120 else (dst.min(2)>140))
    residual=(delta>55)&same&neutral&ink&(mask==0)
    n,labels,stat,_=cv2.connectedComponentsWithStats(residual.astype(np.uint8),8)
    candidates=[]
    for x,y,ww,hh,area in stat[1:]:
        if area<8 or (ww<=2 and hh<=2) or ww>.80*w or hh>.80*h:continue
        if not .13<=ww/max(1,hh)<=7.5 or area<.10*ww*hh:continue
        # A long straight panel frame is intentionally retained.
        if (ww>max(12,.45*w) and hh<max(4,ww*.07)) or (hh>max(12,.45*h) and ww<max(4,hh*.07)):continue
        candidates.append([int(x),int(y),int(x+ww),int(y+hh)])
    if not candidates:return False
    try:lines=_ocr_lines(page_crop,min_score=.30,details=True)
    except Exception:lines=[]
    for box in candidates:
        if any(_intersect(box,line)>=.45*_area(box) for line,score,txt in lines if txt.strip()):return True
    # In a white bubble with no usable OCR, preserve ambiguous strong
    # compact ink near the region center rather than approving silently.
    if not lines:
        inside=(round(w*.15),round(h*.15),round(w*.85),round(h*.85))
        if any(_intersect(box,inside)>=.65*_area(box) for box in candidates):return True
    return False

def _safe_panel_layout(page,reg,original_box,b,tile,mask,color,initial):
    """Check actual translated glyph support after cleaning. Refit to a
    connected flat interior if the original rectangle crosses the artwork.
    No extra cleaning is performed to make translated text fit.
    """
    import cv2
    x,y,r,d=original_box;ww=r-x;hh=d-y
    tb,(_,_,pos,_,_,layer)=initial
    tx,ty=tb[0]+pos[0],tb[1]+pos[1]
    # Fast path: actual pixels under glyphs are the verified color. No need
    # to segment the whole neighborhood.
    under=page.image.crop((tx,ty,tx+layer.width,ty+layer.height))
    under.paste(tile,(b[0]-tx,b[1]-ty),Image.fromarray(mask))
    alpha=np.asarray(layer.getchannel("A"))
    rgb=np.asarray(under,dtype=np.int16)
    tolerance=26 if min(color)>=235 or max(color)<=22 else 38
    delta=np.max(np.abs(rgb-np.asarray(color)),axis=2)
    if not np.any((alpha>=32)&(delta>tolerance)):return initial
    pad=max(24,min(450,round(max(ww,hh)*1.1)))
    ex=max(0,min(x,tx)-pad);ey=max(0,min(y,ty)-pad)
    er=min(page.image.width,max(r,tx+layer.width)+pad);ed=min(page.image.height,max(d,ty+layer.height)+pad)
    if (er-ex)*(ed-ey)>2_000_000:return None
    local=page.image.crop((ex,ey,er,ed));local.paste(tile,(b[0]-ex,b[1]-ey),Image.fromarray(mask))
    rgb=np.asarray(local,dtype=np.int16);close=(np.max(np.abs(rgb-np.asarray(color)),axis=2)<=tolerance)
    n,labels,stat,_=cv2.connectedComponentsWithStats(close.astype(np.uint8),8)
    sl=np.s_[y-ey:d-ey,x-ex:r-ex];hits=np.bincount(labels[sl].ravel(),minlength=n);hits[0]=0;k=int(hits.argmax())
    if hits[k]<.30*ww*hh:return None
    safe=(labels==k)
    for other in protected_regions(page,reg):
        ox,oy,orr,odd=other.box;l,t=max(ex,ox),max(ey,oy);rr,dd=min(er,orr),min(ed,odd)
        if l<rr and t<dd:
            region=safe[t-ey:dd-ey,l-ex:rr-ex]
            region[shape_mask(other,(l,t,rr,dd))>0]=False
    safe=ndi.binary_erosion(safe,iterations=2)
    # Search only near the original bubble; component may be a page margin.
    sx,sy,sw,sh,_=map(int,stat[k]);cx=(x+r)//2-ex;cy=(y+d)//2-ey
    centers=[(cx,cy)]
    if not (sx==0 or sy==0 or sx+sw==safe.shape[1] or sy+sh==safe.shape[0]):
        centers.append((sx+sw//2,sy+sh//2))
    best=None;maxheight=min(sh,max(round(hh*1.6),tb[3]-tb[1],12))
    for mx,my in centers:
        for dy in (0,-.15,.15,-.3,.3):
            yy=round(my+dy*maxheight)
            for frac in (.95,.8,.65,.5,.35,.25):
                h=max(12,round(maxheight*frac));t=yy-h//2;bot=t+h
                if t<0 or bot>safe.shape[0] or not 0<=mx<safe.shape[1]:continue
                cols=np.all(safe[t:bot],axis=0)
                if not cols[mx]:continue
                l=mx;rr=mx+1
                while l>0 and cols[l-1]:l-=1
                while rr<len(cols) and cols[rr]:rr+=1
                if rr-l<12:continue
                if rr-l>max(ww*2.7,tb[2]-tb[0]):
                    limit=max(round(ww*2.7),tb[2]-tb[0]);l=max(l,mx-limit//2);rr=min(rr,l+limit)
                fit=choose_text(reg.text,rr-l,h,reg)
                if fit:
                    placed_y=t+fit[2][1];placed_h=fit[-1].height
                    rank=(fit[0].size,-abs(placed_y+placed_h/2-cy)) if reg.valign=="center" else (fit[0].size,-placed_y if reg.valign=="top" else placed_y+placed_h)
                    if best is None or rank>best_rank:best=((ex+l,ey+t,ex+rr,ey+bot),fit);best_rank=rank
    return best

def _alpha_overlap(first,fx,fy,second,sx,sy):
    left=max(fx,sx);top=max(fy,sy);right=min(fx+first.shape[1],sx+second.shape[1]);bottom=min(fy+first.shape[0],sy+second.shape[0])
    if left>=right or top>=bottom:return False
    return bool(np.any((first[top-fy:bottom-fy,left-fx:right-fx]>=16)&(second[top-sy:bottom-sy,left-sx:right-sx]>=16)))

def _neighbor_layout_collision(page,reg,layer,tx,ty,cache):
    # Compare actual rendered alpha, not source rectangles. A widened text
    # box for one balloon must not collide with another approved translation.
    alpha=np.asarray(layer.getchannel("A"))
    extent=(tx,ty,tx+layer.width,ty+layer.height)
    for other in protected_regions(page,reg):
        if not export_ready(other) or other.kind==BLOCK_KIND:continue
        ob=normalized_box(other.box,page.image)
        if not _intersect(extent,(ob[0]-450,ob[1]-450,ob[2]+450,ob[3]+450)):continue
        if other.region_id not in cache:cache[other.region_id]=fit_region_text(page,other,ob)
        plan=cache[other.region_id]
        if plan is None:continue
        b,(_,_,pos,_,_,olayer)=plan
        sx,sy=b[0]+pos[0],b[1]+pos[1]
        if _alpha_overlap(alpha,tx,ty,np.asarray(olayer.getchannel("A")),sx,sy):return True
    return False

_NEURAL_TRACE=ContextVar("neon_cleanup_trace",default=None)

def _record_neural(mode):
    trace=_NEURAL_TRACE.get()
    if trace is not None:trace.append(str(mode))

def _tracked_neural(fn,*args,**kwargs):
    trace=[];token=_NEURAL_TRACE.set(trace)
    try:return fn(*args,**kwargs),tuple(trace)
    finally:_NEURAL_TRACE.reset(token)

def _ambiguous_erased_ink(src,dst,written,lines,source_text):
    """Review candidates, never enlarge a mask. OCR line rectangles aren't glyph labels.

    Inspect actual strongly changed ink, not dilated mask components. For a minority
    color on an otherwise coherent line use bounded counterfactual OCR: when removing
    just that component leaves the original reading, its erasure is not supported.
    Unknowns go to individual preview; homogeneous normal lettering needs no extra OCR.
    """
    import cv2,unicodedata
    def norm(text):return "".join(unicodedata.normalize("NFKC",str(text)).casefold().split())
    if written.size>1_500_000:return True  # bounded CPU and memory: ask for individual review on giant candidates
    # A confident OCR reading may explicitly include an icon ("GO★"). The OCR
    # rectangle and high score establish *where* it is, not permission to erase
    # pictorial content. Preserve normal punctuation; leave icons to review even
    # if copied into original-text metadata by the same OCR.
    from collections import Counter
    seen_text="".join(norm(t) for _,_,t in lines)
    if any(unicodedata.category(ch)=="So" for ch in seen_text):return True
    # Multi-box reading order may differ (e.g. NOW then GO). Check inventory,
    # not concatenation, for extra apparent letters/digits absent from the source.
    known=Counter(ch for ch in norm(source_text) if ch.isalnum())
    seen=Counter(ch for ch in seen_text if ch.isalnum())
    if known and not (known-seen) and seen-known:return True
    ink=written&(np.max(np.abs(src-dst),axis=2)>42)
    if not ink.any():return False
    # Chromatic hue bins relative to restored background preserve black/white as one
    # neutral class, tolerate antialiasing and work for colorful letters on a panel.
    delta=src.astype(np.float32)-dst
    chroma=np.ptp(delta,axis=2)
    hue=np.arctan2(np.sqrt(3.)*(delta[:,:,1]-delta[:,:,2]),2*delta[:,:,0]-delta[:,:,1]-delta[:,:,2])
    palette=np.where(chroma>np.maximum(12,.26*np.max(np.abs(delta),axis=2)),1+(np.floor((hue+np.pi+np.pi/6)/(np.pi/3)).astype(np.int32)%6),0)
    active=[(int(c),int((ink&(palette==c)).sum())) for c in np.unique(palette[ink])]
    active.sort(key=lambda t:-t[1])
    colors=[c for c,n in active if n>=8]
    if not colors:return False
    def glyphs(binary):
        count,lab,stats,_=cv2.connectedComponentsWithStats(binary.astype("uint8"),8)
        return lab,[(j,tuple(map(int,stats[j]))) for j in range(1,count) if stats[j,4]>=7]
    lab,all_parts=glyphs(ink)
    # Word boxes can overlap or omit a one-character detection. For an otherwise
    # matched Latin/Cyrillic transcript a page-local principal glyph inventory can
    # still reveal an additional large mark lying between those boxes.
    wanted=norm(source_text)
    if 3<=len(wanted)<=80 and seen==known and known and all(
        "a"<=ch<="z" or "а"<=ch<="я" or ch=="ё" or "0"<=ch<="9" or unicodedata.category(ch).startswith("P") for ch in wanted
    ):
        main=[st for _,st in all_parts if st[3]>=6 and st[4]>=12]
        if len(main)>=4:
            h0=float(np.percentile([st[3] for st in main],65))
            if sum(st[3]>=.68*h0 and st[4]>=max(12,.045*h0*h0) for st in main)>len(wanted):return True
    checks=[]
    for box,score,reading in lines:
        x,y,r,d=box
        if not reading or r<=x or d<=y:continue
        # Compare with principal letter heights in this line, excluding dots/accents.
        members=[s for j,s in all_parts if x-3<=s[0]+s[2]/2<=r+3 and y-3<=s[1]+s[3]/2<=d+3]
        heights=[v[3] for v in members if v[3]>=.40*(d-y)]
        if len(heights)<2:continue
        typical=float(np.median(heights))
        # Same-colour artwork is not captured by hue outliers. For known alphabets
        # an extra full-sized component cannot be explained by the recognised word.
        # Count only principal bodies (not dots/accents); complex scripts retain
        # the ordinary conservative geometry/OCR gates, not this glyph-count rule.
        letters=norm(reading)
        alphabet=letters and all(("a"<=ch<="z" or "а"<=ch<="я" or ch=="ё" or "0"<=ch<="9") for ch in letters)
        bodies=[v for v in members if v[3]>=.62*typical and v[4]>=max(12,.045*typical**2)]
        if alphabet and len(bodies)>len(letters):return True
        if alphabet and len(bodies)>=3:
            width=float(np.median([v[2] for v in bodies]))
            top=float(np.median([v[1] for v in bodies]));bottom=float(np.median([v[1]+v[3] for v in bodies]))
            # A flourish can be attached to a real glyph. Look for an outsize
            # body extending beyond the local baseline or cap line; do not erase it.
            if any(ww>1.52*width and (yy<top-.16*typical or yy+hh>bottom+.16*typical) for xx,yy,ww,hh,area in bodies):return True
        for c in colors:
            li,parts=(lab,all_parts) if len(colors)==1 else glyphs(ink&(palette==c))
            for j,(xx,yy,ww,hh,area) in parts:
                # The actual cleaning ROI can extend beyond the detected line.
                if xx>r+5 or xx+ww<x-5 or yy>d+5 or yy+hh<y-5:continue
                minority=len(colors)>1 and c!=colors[0] and (ink&(palette==c)).sum()>=8
                odd=(hh<.61*typical and area>=max(14,.05*typical**2)) or (ww>1.8*typical and hh<.42*typical)
                if minority or odd:
                    checks.append((li,j,(xx,yy,ww,hh),reading,typical,odd))
                    if len(checks)>4:return True
    if not checks:return False
    if len(checks)>4:return True  # bounded latency; no unverifiable auto approval
    source=norm(source_text);before="".join(norm(t) for _,_,t in lines)
    if not before or before!=source:return True
    for li,j,(xx,yy,ww,hh),reading,typical,odd in checks:
        # Strong geometric outlier: absence of positive glyph evidence is enough.
        if odd:return True
        part=(li==j).astype("uint8")
        part=cv2.dilate(part,np.ones((3,3),np.uint8),iterations=1).astype(bool)
        counter=np.array(src,dtype="uint8");counter[part]=dst[part].clip(0,255).astype("uint8")
        try:after="".join(norm(t) for _,_,t in _ocr_lines(Image.fromarray(counter),min_score=.25,details=True))
        except Exception:return True
        # Require a positive, localized loss of at least one source character. A
        # failed OCR pass or unrelated spelling change is not positive evidence.
        if not after or len(after)>=len(before) or not any(before[:i]+before[i+len(before)-len(after):]==after for i in range(len(after)+1)):return True
    return False

def _approval_risk(crop,tile,mask,reg,bg,panel=None,adaptive_info=None):
    """Conservative content check for new automatic approvals on simple
    backgrounds. Do NOT expand/erase more pixels when evidence is ambiguous."""
    if reg.background!="auto" or reg.mask_model=="manual" or reg.mask_strokes or reg.polygon:
        return []
    import cv2
    src=np.asarray(crop,dtype=np.int16);dst=np.asarray(tile,dtype=np.int16)
    h,w=src.shape[:2];written=mask>0
    if not written.any():return []
    white=(dst.min(2)>=235)&(np.ptp(dst,axis=2)<=18)
    black=dst.max(2)<=24
    simple=panel is not None or white.mean()>=.55 or black.mean()>=.65 or (adaptive_info and adaptive_info.get("route") in ("flat","plane"))
    if not simple:return []
    flags=[]
    try:lines=_ocr_lines(crop,min_score=.25,details=True)
    except Exception:lines=[]
    supported=np.zeros((h,w),bool)
    for (x,y,r,d),score,txt in lines:
        if not str(txt).strip():continue
        pad=max(2,min(6,round(min(r-x,d-y)*.06)))
        supported[max(0,y-pad):min(h,d+pad),max(0,x-pad):min(w,r+pad)]=True
    if not supported.any():
        flags.append("не удалось подтвердить буквы распознаванием; возможен рисунок или растр")
    else:
        outside=written&~supported
        # A separate erased component away from the recognised line is not
        # automatically a glyph. Ignore just a couple of antialias pixels.
        _,labels,stats,_=cv2.connectedComponentsWithStats(written.astype(np.uint8),8)
        suspicious=False
        for n,(x,y,ww,hh,area) in enumerate(stats[1:],1):
            if area<8:continue
            co=labels[y:y+hh,x:x+ww]==n
            overlap=int((co&supported[y:y+hh,x:x+ww]).sum())
            if overlap<.2*area and area>=max(10,.012*written.sum()):suspicious=True;break
        if suspicious or outside.sum()>max(18,.12*written.sum()):
            flags.append("маска задевает компоненты за пределами распознанной надписи")
    if not flags and _ambiguous_erased_ink(src,dst,written,lines,reg.source_text):
        flags.append("отдельный цветной или нетипичный штрих не подтверждён как буква; возможен декор")
    # On a homogeneous backdrop, check strong unchanged islands over the
    # whole rectangle, including edges missed by OCR. Never grow the mask.
    target=None
    if white.mean()>=.55:target=np.array([255,255,255])
    elif black.mean()>=.65:target=np.array([0,0,0])
    elif panel is not None:target=np.asarray(panel[0])
    if target is not None and not (adaptive_info and adaptive_info.get("route")=="plane"):
        remain=(np.max(np.abs(dst-target),axis=2)>55)&(np.max(np.abs(src-dst),axis=2)<=12)&~written
        _,labels,stats,_=cv2.connectedComponentsWithStats(remain.astype(np.uint8),8)
        count=0
        for n,(x,y,ww,hh,area) in enumerate(stats[1:],1):
            if area<7 or min(ww,hh)<2:continue
            if (ww>max(12,.6*w) and hh<max(4,ww*.06)) or (hh>max(12,.6*h) and ww<max(4,hh*.06)):continue
            if ww>=.98*w and hh>=.98*h:continue
            # Keep compact letters, punctuation and ambiguous illustrated
            # islands; a later human decides whether they are part of text.
            count+=int(area)
        if count>=max(9,round(w*h*.003)):
            flags.append("на простом фоне остались контрастные исходные штрихи")
    return flags

def _approved_state_sig(reg,version=2):
    # Approved/applied flags are workflow state, not the actual displayed result.
    state=asdict(reg)
    for k in ("approved_patch","saved_approved","approved","applied"):state.pop(k,None)
    if version==2:
        # OCR metadata cannot change a frozen raster; all drawing and identity fields remain bound.
        state.pop("source_text",None);state.pop("ocr_model",None)
    return hashlib.sha256(json.dumps(state,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")).hexdigest()

def _capture_patch(page,reg,b,tile,mask,layer=None,tx=0,ty=0,page_sha=None):
    W,H=page.image.size
    x,y,r,d=b
    if layer is not None:x,y,r,d=min(x,tx),min(y,ty),max(r,tx+layer.width),max(d,ty+layer.height)
    x,y,r,d=max(0,x),max(0,y),min(W,r),min(H,d)
    if x>=r or y>=d:raise ValueError("Пустой утверждённый результат")
    if (r-x)*(d-y)>8_000_000:raise ValueError("Слишком большая область для утверждения; разделите рамку")
    box=(x,y,r,d);base=page.image.crop(box).convert("RGB");coverage=Image.new("L",base.size)
    m=Image.fromarray(mask).convert("L")
    base.paste(tile,(b[0]-x,b[1]-y),m)
    coverage.paste(Image.fromarray((np.asarray(m)>0).astype(np.uint8)*255),(b[0]-x,b[1]-y))
    if layer is not None:
        base.paste(layer,(tx-x,ty-y),layer)
        alpha=np.asarray(layer.getchannel("A"))
        cover=Image.fromarray((alpha>0).astype(np.uint8)*255)
        coverage.paste(Image.new("L",cover.size,255),(tx-x,ty-y),cover)
    cm=np.asarray(coverage)>0
    if not cm.any():raise ValueError("Нет пикселей утверждённого результата")
    # Keep only actually written pixels; all unmodified pixels remain transparent.
    arr=np.array(base);arr[~cm]=0
    img=Image.fromarray(arr);img.putalpha(coverage)
    stream=io.BytesIO();img.save(stream,format="PNG")
    payload=stream.getvalue()
    return {"v":2,"box":list(box),"page_sha256":page_sha or page_identity(page),"state_sha256":_approved_state_sig(reg),"png_sha256":hashlib.sha256(payload).hexdigest(),"png":base64.b64encode(payload).decode("ascii")}

class LegacyApprovalMismatch(ValueError):
    """An intact v1 payload whose editor state no longer matches."""

def _validate_patch(page,reg,patch,page_sha=None):
    if not isinstance(patch,dict) or patch.get("v") not in (1,2):raise ValueError("Недействительный утверждённый слой; утвердите область заново")
    if patch.get("page_sha256")!=(page_sha or page_identity(page)):
        raise ValueError("Утверждённая редакция или исходник изменились; утвердите область заново")
    box=patch.get("box");payload=patch.get("png")
    if not isinstance(box,list) or len(box)!=4 or any(type(v) is not int for v in box):raise ValueError("Недействительные границы утверждённого слоя")
    x,y,r,d=box
    if not (0<=x<r<=page.image.width and 0<=y<d<=page.image.height and (r-x)*(d-y)<=8_000_000):raise ValueError("Утверждённый слой выходит за пределы страницы")
    if not isinstance(payload,str) or len(payload)>48_000_000:raise ValueError("Слишком большой утверждённый слой")
    raw=base64.b64decode(payload,validate=True)
    if hashlib.sha256(raw).hexdigest()!=patch.get("png_sha256"):raise ValueError("Утверждённый слой повреждён; утвердите область заново")
    with Image.open(io.BytesIO(raw)) as im:
        if im.format!="PNG" or im.mode!="RGBA" or im.size!=(r-x,d-y):raise ValueError("Неверный формат утверждённого слоя")
        layer=im.copy()
    m=np.asarray(layer.getchannel("A"))
    if not m.any() or ((m!=0)&(m!=255)).any():raise ValueError("Недействительная маска утверждённого слоя")
    if patch.get("state_sha256")!=_approved_state_sig(reg,patch["v"]):
        cls=LegacyApprovalMismatch if patch["v"]==1 else ValueError
        raise cls("Утверждённая редакция изменилась; утвердите область заново")
    return box,layer,m

def _pin_collision(page,reg,box,mask,written):
    for other in protected_regions(page,reg):
        if mask_hits_region(mask,box,other):raise ValueError("Утверждённый слой пересекает соседнюю/защищённую область; проверьте границы")
    for previous,m in written:
        if _alpha_overlap(mask,box[0],box[1],m,previous[0],previous[1]):
            raise ValueError("Утверждённые слои пересекаются; требуется повторная проверка")

def render_page(page,preview=False,notices=None,mode="translated",region_ids=None,rendered_ids=None,use_saved=None,capture_approval=None,approval_checks=False,capture_clean=None):
    """mode=clean shows erased text only; mask highlights the actual removal area."""
    out=page.image.copy(); warnings=[]; layout_cache={}; written=[]; page_sha=None
    try:validate_region_ids([page])
    except ValueError as exc:return out,[str(exc)]
    if use_saved is None:use_saved=not preview
    if use_saved and mode=="translated" and any(r.saved_approved is not None for r in page.regions):
        # Render the accepted revision for exports; the interactive draft preview
        # can explicitly request the candidate instead.
        effective=copy.copy(page)
        effective.regions=[saved_result(r) if r.saved_approved is not None and not export_ready(r) else r for r in page.regions]
        page=effective
    for idx,reg in enumerate(page.regions):
        if region_ids is not None and reg.region_id not in region_ids:continue
        if not reg.approved and not preview:continue
        if reg.kind in ("Звук",REVIEW_KIND) or reg.text.lstrip().startswith("[Звук]"):continue
        # Approved exports always use the exact retained layer, including the
        # previously accepted edition of a currently edited region.
        if mode=="translated":
            pinned=reg.approved_patch if use_saved and export_ready(reg) else getattr(reg,"_candidate_patch",None) if preview and not use_saved and capture_approval is None else None
            if pinned is not None:
                try:
                    if page_sha is None:page_sha=page_identity(page)
                    pbox,pl,pm=_validate_patch(page,reg,pinned,page_sha)
                    _pin_collision(page,reg,pbox,pm,written)
                    out.paste(pl.convert("RGB"),pbox[:2],Image.fromarray(pm))
                    written.append((pbox,pm))
                    if rendered_ids is not None:rendered_ids.add(reg.region_id)
                except Exception as e:warnings.append(f"{idx+1}: {e}")
                continue
            if use_saved and export_ready(reg) and getattr(page,"_approval_manifest_required",False):
                warnings.append(f"{idx+1}: Старое утверждение без сохранённого растра; проверьте и утвердите область в текущей версии")
                continue
        if reg.kind==BLOCK_KIND:
            if not reg.approved and mode=="translated":continue
            try:
                b=normalized_box(reg.box,page.image)
                bm=block_mask(reg,b);neural_trace=()
                if any(mask_hits_region(bm,b,other) for other in protected_regions(page,reg) if export_ready(other) or other.kind=="Звук"):
                    raise ValueError("Плашка пересекает утверждённую область; уточните границы")
                if mode=="mask":
                    a=np.array(page.image.crop(b));tile=Image.fromarray((a.astype(np.int16)//2+np.array([115,30,100])).clip(0,255).astype(np.uint8))
                else:
                    cache=getattr(page,"_restore_cache",None)
                    if cache is None:cache={};page._restore_cache=cache
                    from adaptive_cleaner import model_signature
                    key=("block0931",tuple(b),reg.cleanup_model,reg.mask_model,json.dumps(reg.polygon),json.dumps(reg.mask_strokes),model_signature())
                    if key not in cache:
                        if len(cache)>=32:cache.pop(next(iter(cache)))
                        cache[key]=_tracked_neural(restore_block,page,reg,b)
                    tile,neural_trace=cache[key]
                if mode=="translated" and neural_trace and notices is not None:
                    notices.append(f"{idx+1}: Требуется ручная проверка: фактически использовано нейросетевое восстановление.")
                if mode=="translated" and (capture_approval is not None or any(q.approved_patch for q in page.regions)):
                    if page_sha is None:page_sha=page_identity(page)
                    patch=_capture_patch(page,reg,b,tile,bm,page_sha=page_sha)
                    pbox,pl,pm=_validate_patch(page,reg,patch,page_sha);_pin_collision(page,reg,pbox,pm,written)
                    out.paste(pl.convert("RGB"),pbox[:2],Image.fromarray(pm))
                    if capture_approval is not None:capture_approval[reg.region_id]=patch
                    written.append((pbox,pm))
                else:out.paste(tile,b[:2],Image.fromarray(bm))
                if rendered_ids is not None:rendered_ids.add(reg.region_id)
                if notices is not None:notices.append(f"{idx+1}: Плашка — вся выделенная область; проверьте восстановление рисунка.")
            except Exception as e:warnings.append(f"{idx+1}: {e}")
            continue
        if mode=="translated" and not reg.text.strip():continue
        try:
            original_box=normalized_box(reg.box,out)
            b=clipped_glyph_box(page,reg,original_box)
            if b!=original_box and notices is not None:notices.append(f"{idx+1}: Уточнена граница клина по продолжению штриха; проверьте маску.")
            crop=page.image.crop(b); w,h=crop.size
            bg,ratio=assess_background(crop)
            panel=None; guarded=False; guard_risk=None; adaptive_info=None; neural_trace=()
            if reg.kind in ("Повествование","Реплика","Мысли") and reg.background=="auto" and reg.mask_model in ("legacy","hybrid") and reg.cleanup_model=="opencv" and not reg.force and not reg.polygon and not reg.mask_strokes and not reg.two_pass:
                label=nameplate_mask(crop,reg)
                panel=label[:2] if label is not None else (panel_interior_mask(crop) if _flat_color_mask(np.array(crop),bg) is None else None)
                if panel is not None and reg.kind in ("Реплика","Мысли"):
                    color,pm=panel
                    a=np.asarray(crop,dtype=np.int16)
                    flat=(np.max(np.abs(a-np.asarray(color)),axis=2)<=5)
                    # Only use this fast path for a convincingly light, flat bubble,
                    # and enough isolated ink. Other backgrounds retain precautions.
                    if ratio>=.88 or min(color)<235 or flat.mean()<.55 or pm.mean()<.02:panel=None
            # For normal white/black bubbles, use the contextual connected
            # interior, not the rectangular OCR crop. Never force it on artwork
            # or explicit user contours. Nameplates keep their verified path.
            if (reg.kind in ("Реплика","Мысли","Мысль","Повествование","Название")
                    and reg.background=="auto" and not reg.force and not reg.polygon
                    and not reg.mask_strokes and reg.mask_model in ("legacy","hybrid")
                    and reg.cleanup_model in ("opencv","smart","adaptive","smart_adaptive") and not reg.two_pass):
                exact=_flat_color_mask(np.array(crop),bg)
                label=nameplate_mask(crop,reg)
                title=_coherent_color_title(crop,reg) if label is None and exact is None else None
                if title is not None:
                    panel=title;guarded=True;guard_risk=np.zeros((h,w),bool)
                elif label is None and exact is None:
                    guard=contextual_flat_glyphs(page,b,allow_color=_colored_caption(reg))
                    if guard is not None:
                        color,safe,guard_risk=guard
                        if safe.any():
                            # Very small ambiguous border overlap can belong to
                            # the neighbor. Clip it, rather than erase even a
                            # single neighboring pixel. Larger overlaps still
                            # reject below and require user confirmation.
                            clipped=safe.copy()
                            for other in protected_regions(page,reg):
                                x=max(b[0],other.box[0]);y=max(b[1],other.box[1]);r=min(b[2],other.box[2]);d=min(b[3],other.box[3])
                                if x>=r or y>=d:continue
                                overlap=clipped[y-b[1]:d-b[1],x-b[0]:r-b[0]]
                                overlap[shape_mask(other,(x,y,r,d))>0]=0
                            removed=np.count_nonzero(safe)-np.count_nonzero(clipped)
                            if 0<removed<=min(128,max(8,round(np.count_nonzero(safe)*.01))):
                                safe=clipped
                                if notices is not None:notices.append(f"{idx+1}: Защищены {removed} пикселей соседней области; проверьте границу.")
                            panel=(color,safe);guarded=True
                        elif ratio>=.88:
                            raise ValueError("Не выделены безопасные буквы внутри облачка; уточните маску")
            if reg.background=='white':bg=(255,255,255)
            elif reg.background=='black':bg=(0,0,0)
            complex_background=ratio<.88
            if complex_background and panel is None and not (reg.force or reg.cleanup_model != "opencv" or reg.two_pass or reg.mask_model=="manual" or reg.mask_strokes):
                raise ValueError('сложный фон: включите восстановление фона или уточните область')
            layout=fit_region_text(page,reg,original_box) if mode=="translated" else None
            if mode=="translated":
                if not layout:raise ValueError("Текст не помещается при фиксированном размере; уменьшите кегль или расширьте область" if reg.size_mode=='fixed' else "Текст не помещается; расширьте рамку внутри облачка или добавьте переносы")
                text_box,fitted=layout
                f,wrapped,pos,gap,stroke,layer=fitted
                layout_cache[reg.region_id]=layout
            # Explicit white/black modes remain a fill choice, but auto mode
            # removes only the detected glyph pixels, never the rectangle.
            if reg.polygon or reg.mask_strokes or reg.mask_model=="manual":
                cache=getattr(page,"_restore_cache",None)
                if cache is None:cache={};page._restore_cache=cache
                from adaptive_cleaner import model_signature
                key=("shape0931",mode=="mask",tuple(b),json.dumps(reg.polygon),json.dumps(reg.mask_strokes),bg,reg.background,reg.mask_model,reg.cleanup_model,reg.mask_expand,reg.two_pass,reg.force,reg.region_id,tuple((q.region_id,tuple(q.box),json.dumps(q.polygon)) for q in protected_regions(page,reg)),model_signature())
                if key not in cache:
                    if len(cache)>=32:cache.pop(next(iter(cache)))
                    cache[key]=_tracked_neural(restore_region_mask,page,reg,b,crop,bg,complex_background or reg.force,mode=="mask")
                (tile,used_mask),neural_trace=cache[key]
            elif reg.background in ("white","black"):
                tile=Image.new("RGB",(w,h),bg);used_mask=np.full((h,w),255,np.uint8)
                if notices is not None:notices.append(f"{idx+1}: Явная заливка заменяет всю рамку ({w*h} px); автоматическая маска не используется.")
            elif panel is not None:
                color,used_mask=panel
                if reg.mask_expand:
                    # Do not dilate into the surrounding colored frame.
                    if notices is not None:notices.append(f"{idx+1}: Маска плоской плашки ограничена буквами; расширение не применяется.")
                a=np.array(crop)
                if guarded and not (min(color)>=235 or max(color)<=22):
                    # preserve the tinted caption's subtle background texture
                    import cv2
                    rebuilt=cv2.inpaint(a,used_mask,3,cv2.INPAINT_TELEA)
                    a[used_mask>0]=rebuilt[used_mask>0]
                else:a[used_mask>0]=color
                tile=Image.fromarray(a)
            elif reg.cleanup_model in ("adaptive","smart_adaptive"):
                if reg.two_pass:raise ValueError("Адаптивный клинер: отключите двухпроходный режим или выберите прежнюю модель очистки")
                from adaptive_cleaner import execute,model_signature
                is_smart=reg.cleanup_model=="smart_adaptive"
                if is_smart:from smart_cleaner import execute
                cache=getattr(page,"_restore_cache",None)
                if cache is None:cache={};page._restore_cache=cache
                x,y,r,d=b;pad=max(40,min(160,max(w,h)//2))
                ex,ey=max(0,x-pad),max(0,y-pad)
                eb=(ex,ey,min(page.image.width,r+pad),min(page.image.height,d+pad))
                extended=page.image.crop(eb);protect=np.zeros((extended.height,extended.width),bool)
                peers=protected_regions(page,reg)
                for other in peers:
                    l,t=max(ex,other.box[0]),max(ey,other.box[1]);rr,dd=min(eb[2],other.box[2]),min(eb[3],other.box[3])
                    if l<rr and t<dd:
                        # Conservative full rectangles for both SFX and neighbors.
                        protect[t-ey:dd-ey,l-ex:rr-ex]=True
                key=("smart0933" if is_smart else "adaptive093",False if is_smart else mode=="mask",tuple(b),reg.mask_expand,hashlib.sha256(protect.tobytes()).hexdigest(),model_signature())
                if is_smart:
                    # Unique region identity separates retries for coincident or
                    # identical boxes; dependencies still include model identity
                    # and the full protection bitmap. Never render a clean tile
                    # or capture an approval from the preliminary entry.
                    key=key+(reg.region_id,)
                    pre=(key[0],True)+key[2:]
                    if key in cache:result=cache[key]
                    elif mode=="mask" and pre in cache:result=cache[pre]
                    else:
                        result=execute(crop,(extended,(x-ex,y-ey)),protect,reg.mask_expand,allow_preliminary=mode=="mask")
                        preliminary=result[2].get("preliminary",False)
                        if preliminary and mode!="mask":raise ValueError("Предварительная маска не является восстановлением")
                        # Do not keep transient worker failures, even in mask mode.
                        if not preliminary or result[2].get("preliminary_reason")=="no_backend":
                            if len(cache)>=32:cache.pop(next(iter(cache)))
                            cache[pre if preliminary else key]=result
                            if not preliminary:cache.pop(pre,None)
                    tile,used_mask,adaptive_info=result
                else:
                    if key not in cache:
                        if len(cache)>=32:cache.pop(next(iter(cache)))
                        cache[key]=execute(crop,(extended,(x-ex,y-ey)),protect,reg.mask_expand,mode=="mask")
                    tile,used_mask,adaptive_info=cache[key]
                if adaptive_info.get("route")=="neural" and mode!="mask":neural_trace=(adaptive_info.get("backend","LaMa"),)
                if notices is not None:
                    route=adaptive_info["route"]
                    label="план маски, без дорисовки" if adaptive_info.get("preliminary") else {"flat":"однородный фон","plane":"градиент","neural":"нейросетевое восстановление"}[route]
                    notices.append(f"{idx+1}: Адаптивный клинер: {label}; модели {', '.join(adaptive_info['models']) or 'не нужны'}.")
                    if is_smart and adaptive_info.get("preliminary"):
                        notices.append(f"{idx+1}: Предварительная базовая маска. Восстановление недоступно; это не итог и не разрешение на экспорт.")
                    elif is_smart:
                        chosen=adaptive_info.get("selected",route)
                        if adaptive_info.get("vetoes"):
                            notices.append(f"{idx+1}: Расширение маски отклонено: добавленные пиксели недостаточно подтверждены независимыми детекторами.")
                        decision={"fast_path":"простой фон","alternate":"выбран лучший по проверкам кандидат","baseline":"нет уверенного выигрыша; сохранён адаптивный вариант","fallback_model":"резервная модель"}.get(adaptive_info.get("decision"),"проверка")
                        notices.append(f"{idx+1}: Умный подбор: {adaptive_info.get('attempt_count',1)} попыток; {chosen}; {decision}.")
                    if route=="neural" and not adaptive_info.get("preliminary"):
                        notices.append(f"{idx+1}: Требуется ручная проверка: нейросетевое восстановление не гарантирует точность рисунка.")
                    if adaptive_info.get("fallback") or adaptive_info.get("protected_clip") or adaptive_info.get("residual_proxy"):
                        notices.append(f"{idx+1}: Требуется ручная проверка: ограниченная маска, защищённые пиксели или возможные остатки текста.")
            else:
                cache=getattr(page,'_restore_cache',None)
                if cache is None:cache={};page._restore_cache=cache
                from adaptive_cleaner import model_signature
                key=("legacy0931",tuple(b),bg,bool(complex_background or reg.force),reg.cleanup_model,reg.mask_model,reg.mask_expand,reg.two_pass,model_signature() if reg.cleanup_model!="opencv" or reg.mask_model!="legacy" or reg.two_pass else None)
                if key not in cache:
                    context=None
                    if reg.cleanup_model in ("smart","lama","anime_lama"):
                        x1,y1,x2,y2=b;pad=max(40,min(160,max(w,h)//2))
                        ex=max(0,x1-pad);ey=max(0,y1-pad)
                        eb=(ex,ey,min(page.image.width,x2+pad),min(page.image.height,y2+pad))
                        context=(page.image.crop(eb),(x1-ex,y1-ey))
                    actual_complex=complex_background or reg.force
                    if reg.background=="auto" and not reg.force and not actual_complex and reg.cleanup_model=="opencv":
                        if _flat_color_mask(np.array(crop),bg) is None:
                            # Neither a flat enclosed glyph mask nor a verified
                            # panel. Edge color alone cannot authorize solid fill.
                            raise ValueError("Не подтверждён безопасный фон; выберите Smart или уточните маску")
                    (clean,used_mask),trace=_tracked_neural(restore_text_background,crop,bg,actual_complex,reg.cleanup_model,reg.mask_model,context,reg.mask_expand,reg.two_pass)
                    coverage=float(np.mean(used_mask>0))
                    if len(cache)>=32:cache.pop(next(iter(cache)))
                    cache[key]=(clean,coverage,used_mask,trace)
                clean,coverage,used_mask,neural_trace=cache[key]
                if notices is not None and coverage>.75:
                    notices.append(f"{idx+1}: Предупреждение: расширенная маска занимает {coverage:.0%} области. Проверьте фон и рамки; очистка разрешена.")
                tile=clean.copy()
            # Source cleanup cannot intrude into another region. Refuse an
            # ambiguous overlap rather than silently deleting a neighbor.
            for other in protected_regions(page,reg):
                if mask_hits_region(used_mask,b,other):
                    raise ValueError("маска пересекает соседнюю область; уточните рамку")
            if mode!="mask":
                orig=np.asarray(crop,dtype=np.int16);restored=np.asarray(tile,dtype=np.int16)
                delta=np.max(np.abs(orig-restored),axis=2)
                if np.any(used_mask>0) and np.max(delta[used_mask>0])<=2 and float(np.max(np.ptp(orig,axis=(0,1))))>32:
                    raise ValueError("Клин не удалил исходные пиксели; уточните маску или выберите другое восстановление")
                if not np.any(used_mask>0) and reg.source_text.strip() and reg.background=="auto":
                    raise ValueError("Маска не содержит исходных букв; проверьте рамку")
                # For automatic flat areas, detect persistent high-contrast ink in
                # the central portion of the source box. The border/decorations
                # are ambiguous rather than permission to erase more artwork.
                # Manual masks/eraser are deliberate, so do not override them.
                if (reg.background=="auto" and not reg.mask_strokes and not reg.polygon and reg.mask_model!="manual"
                        and reg.kind in ("Реплика","Мысли","Повествование","Название")):
                    inner=np.asarray(restored)
                    white=(inner.min(2)>=235)&(inner.max(2)-inner.min(2)<=18)
                    black=inner.max(2)<=24
                    target=None
                    if white.mean()>=.60:target=np.array([255,255,255])
                    elif black.mean()>=.70:target=np.array([0,0,0])
                    elif panel is not None:target=np.asarray(panel[0])
                    nameplate=nameplate_mask(crop,reg) if reg.kind=="Повествование" else None
                    if nameplate is not None:
                        target=np.asarray(nameplate[0])
                    if target is not None and not (adaptive_info and adaptive_info["route"]=="plane"):
                        # Keep a generous perimeter margin for colored frames and
                        # balloon outlines, but flag unchanged prominent strokes.
                        margin_x=max(2,round(w*.12));margin_y=max(2,round(h*.10))
                        if panel is not None and reg.kind in ("Реплика","Мысли"):
                            margin_x=2;margin_y=2
                        if w>2*margin_x and h>2*margin_y:
                            sl=np.s_[margin_y:h-margin_y,margin_x:w-margin_x]
                            if nameplate is not None:
                                l,t,r,d=nameplate[2];sl=np.s_[t:d,l:r]
                            remaining=(np.max(np.abs(inner.astype(np.int16)-target),axis=2)>55)&(delta<16)
                            center=remaining[sl]
                            if guarded:
                                # Enclosed neutral ink and unresolved neutral
                                # pieces of mixed-color holes; never treat
                                # deliberately protected artwork as residue.
                                center=center & ((used_mask[sl]>0)|guard_risk[sl])
                            if center.size and np.count_nonzero(center)>=max(9,round(center.size*.006)):
                                raise ValueError("В области остались контрастные штрихи исходника; проверьте маску и границы")
            if mode=="translated":
                if approval_checks and notices is not None:
                    for issue in _approval_risk(crop,tile,used_mask,reg,bg,panel,adaptive_info):
                        notices.append(f"{idx+1}: Требуется ручная проверка: {issue}.")
                if guarded and notices is not None and (_guarded_residual(crop,tile,used_mask,panel[0]) or _colored_residual(crop,tile,reg)):
                    notices.append(f"{idx+1}: Требуется ручная проверка: возможный остаток исходной буквы возле контура.")
                # A verified panel protects not only the clean mask but also
                # Russian glyphs. Refit only when the actual placement would
                # cross the artwork; do not erase additional background.
                if panel is not None and not reg.force and reg.background=="auto":
                    safe_plan=_safe_panel_layout(page,reg,original_box,b,tile,used_mask,panel[0],layout)
                    if safe_plan is None:raise ValueError("Русский текст выходит за безопасный контур; уточните положение или размер")
                    if safe_plan is not layout:
                        layout=safe_plan;text_box,fitted=layout;f,wrapped,pos,gap,stroke,layer=fitted
                        if notices is not None:notices.append(f"{idx+1}: Набор подогнан под безопасную внутренность облачка.")
                    layout_cache[reg.region_id]=layout
                tx,ty=text_box[0]+pos[0],text_box[1]+pos[1]
                alpha=np.asarray(layer.getchannel("A"))
                for other in protected_regions(page,reg):
                    if mask_hits_region(alpha,(tx,ty,tx+layer.width,ty+layer.height),other):
                        raise ValueError("перевод пересекает соседнюю область; уточните рамку")
                if _neighbor_layout_collision(page,reg,layer,tx,ty,layout_cache):
                    raise ValueError("Русские надписи пересекаются; измените размер или положение текста")
            if mode=="mask":
                a=np.array(crop); a[used_mask>0]=(a[used_mask>0].astype(np.int16)//2+np.array([115,30,100])).clip(0,255).astype(np.uint8)
                tile=Image.fromarray(a)
            # Never paste the original background of an entire rectangular
            # crop over earlier edits: compose only changed glyph pixels.
            if mode=="translated":
                if neural_trace and notices is not None and not any("нейросетевое восстановление" in n and "Требуется ручная проверка" in n for n in notices):
                    notices.append(f"{idx+1}: Требуется ручная проверка: фактически использовано нейросетевое восстановление ({', '.join(neural_trace)}).")
                # Neural reconstruction on non-verified artwork is a draft,
                # not proof that all glyphs or illustrated details are intact.
                # Batch approval must stop here; the user may approve a
                # particular visually checked result explicitly.
                if (panel is None and reg.background=="auto" and
                        (complex_background or reg.cleanup_model!="opencv") and
                        _flat_color_mask(np.array(crop),bg) is None and notices is not None and not (adaptive_info and adaptive_info["route"] in ("flat","plane"))):
                    notices.append(f"{idx+1}: Требуется ручная проверка сложного фона: сравните рисунок и остатки исходного текста.")
                # Predict background under the actual rendered glyphs. Do not silently
                # override a manually selected color.
                under=out.crop((tx,ty,tx+layer.width,ty+layer.height))
                under.paste(tile,(b[0]-tx,b[1]-ty),Image.fromarray(used_mask))
                solid=alpha>=180
                if solid.any() and not (reg.outline or reg.glow):
                    samples=np.asarray(under)[solid]
                    bgmed=np.median(samples,axis=0)
                    uniform=np.mean(np.max(np.abs(samples.astype(float)-bgmed),axis=1)<24)
                    cr=contrast_ratio(ImageColor.getrgb(reg.color)[:3],bgmed)
                    if uniform>.75 and cr<1.6:
                        raise ValueError("Цвет перевода сливается с очищенным фоном; выберите контрастный цвет или обводку")
                    if cr<3 and notices is not None:notices.append(f"{idx+1}: Низкий контраст перевода; проверьте цвет.")
                if reg.size_mode!="fixed" and any(len(word)>18 for word in reg.text.split()) and f.size<min(12,max(8,reg.size)):
                    raise ValueError("Длинное слово не помещается читаемым кеглем; добавьте ручной перенос или расширьте область")
                if reg.size_mode=='fit_max' and f.size<reg.size and notices is not None:
                    notices.append(f"{idx+1}: Подгонка: фактический размер {f.size} px (максимум {reg.size} px).")
                    if f.size<reg.size*.60 and any(len(word)>18 for word in reg.text.split()):
                        notices.append(f"{idx+1}: Требуется ручная проверка: длинное слово значительно уменьшило кегль; добавьте перенос или увеличьте область.")
                if page.image.width>=500 and f.size*770/page.image.width<12 and notices is not None:
                    small=f.size*770/page.image.width
                    notices.append(f"{idx+1}: Мелкий текст ({small:.1f} px при ширине 770); увеличьте область набора.")
                    if small<=8:notices.append(f"{idx+1}: Требуется ручная проверка читаемости текста.")
            if mode=="translated" and (capture_approval is not None or any(q.approved_patch for q in page.regions)):
                if page_sha is None:page_sha=page_identity(page)
                patch=_capture_patch(page,reg,b,tile,used_mask,layer,tx,ty,page_sha)
                pbox,pl,pm=_validate_patch(page,reg,patch,page_sha)
                _pin_collision(page,reg,pbox,pm,written)
                out.paste(pl.convert("RGB"),pbox[:2],Image.fromarray(pm))
                if capture_approval is not None:capture_approval[reg.region_id]=patch
                written.append((pbox,pm))
            else:
                out.paste(tile,b[:2],Image.fromarray(used_mask))
                if mode=="translated":out.paste(layer,(tx,ty),layer)
                # Read-only tap of the actual post-composition clean preview, never on export.
                if capture_clean is not None and mode=="clean" and region_ids=={reg.region_id}:
                    cap=(max(0,b[0]-30),max(0,b[1]-30),min(out.width,b[2]+30),min(out.height,b[3]+30))
                    if (b[2]-b[0])*(b[3]-b[1])<=350_000 and max(b[2]-b[0],b[3]-b[1])<=2048:
                        capture_clean[reg.region_id]=(tuple(b),cap,out.crop(cap),np.array(used_mask,copy=True))
            if rendered_ids is not None:rendered_ids.add(reg.region_id)
        except Exception as e:warnings.append(f'{idx+1}: {e}')
    return out,warnings

def _suggest_geometry(im):
    # Work on reduced grayscale, propose interior text regions only.
    scale=min(1.,520/im.width); small=im.resize((max(1,round(im.width*scale)),max(1,round(im.height*scale))))
    a=np.asarray(small); white=(a.min(axis=2)>225)&((a.max(axis=2).astype(int)-a.min(axis=2))<28)
    labels,n=ndi.label(white)
    objects=ndi.find_objects(labels)
    result=[]
    for i,sl in enumerate(objects,1):
        if sl is None:continue
        sy,sx=sl; hh=sy.stop-sy.start;ww=sx.stop-sx.start
        if ww<36 or hh<22 or hh>450 or ww>small.width*.96:continue
        if sx.start==0 or sx.stop==small.width or sy.start==0 or sy.stop==small.height:continue
        mask=labels[sl]==i
        if mask.sum()<500:continue
        filled=ndi.binary_fill_holes(mask)
        inner=ndi.binary_erosion(filled,iterations=3)
        dark=(a[sl].mean(axis=2)<155)&inner
        # Reject components whose black pixels form just a few isolated specks.
        if dark.sum()<18 or dark.sum()>filled.sum()*.35:continue
        yy,xx=np.where(dark)
        x1=max(0,sx.start+int(xx.min())-4); x2=min(small.width,sx.start+int(xx.max())+5)
        y1=max(0,sy.start+int(yy.min())-4); y2=min(small.height,sy.start+int(yy.max())+5)
        if x2-x1<18 or y2-y1<10:continue
        # Proposed region must mostly be within an enclosed speech bubble.
        cut=filled[y1-sy.start:y2-sy.start,x1-sx.start:x2-sx.start]
        if cut.size==0 or cut.shape!=(y2-y1,x2-x1) or cut.mean()<.98:continue
        box=[round(v/scale) for v in (x1,y1,x2,y2)]
        try: normalized_box(box,im)
        except ValueError:continue
        result.append(Region(box))
    return sorted(result,key=lambda r:(r.box[1],r.box[0]))

def validate_region_ids(pages):
    seen=set()
    for p in pages:
        for r in p.regions:
            if not isinstance(r.region_id,str) or not r.region_id.strip() or r.region_id in seen:
                raise ValueError("Повторный или недействительный ID области; операция отменена")
            seen.add(r.region_id)

def serialize(source,pages):
    validate_region_ids(pages)
    has_shapes=any(r.polygon or r.mask_strokes or r.mask_model=="manual" for p in pages for r in p.regions)
    def row(r):
        data=asdict(r)
        if not has_shapes:data.pop("polygon");data.pop("mask_strokes")
        if data.get("saved_approved") is None:data.pop("saved_approved",None)
        if data.get("approved_patch") is None:data.pop("approved_patch",None)
        if isinstance(data.get("saved_approved"),dict) and data["saved_approved"].get("approved_patch") is None:data["saved_approved"].pop("approved_patch",None)
        return data
    extended=any(p.txt_imports or any(r.saved_approved is not None for r in p.regions) for p in pages)
    pinned=any(r.approved_patch is not None or (r.saved_approved and r.saved_approved.get('approved_patch')) for p in pages for r in p.regions)
    return {'version':5 if pinned else (4 if extended else (3 if has_shapes else 2)),'source':str(source),'pages':[{'name':p.name,'source':p.source or str(source),'entry':p.entry,'entry_index':p.entry_index,'pixel_sha256':page_identity(p),'protected_boxes':p.protected_boxes,'import_boxes':p.import_boxes,'regions':[row(r) for r in p.regions],**({'txt_imports':p.txt_imports[:]} if p.txt_imports else {})} for p in pages]}

def save_project_file(path,source,pages):
    """Validate all frozen layers before committing a new file, then replace atomically."""
    import tempfile,os
    target=Path(path).resolve()
    for pg in pages:
        if getattr(pg,"_recovered_from",None) and Path(pg._recovered_from).resolve()==target:
            raise ValueError("Для восстановленной копии выберите новое имя. Исходный проект не изменён.")
        ph=None
        for reg in pg.regions:
            for state in (reg,saved_result(reg)):
                if state is not None and state.approved_patch is not None:
                    if ph is None:ph=page_identity(pg)
                    _validate_patch(pg,state,state.approved_patch,ph)
    data=serialize(source,pages);temp=None
    try:
        with tempfile.NamedTemporaryFile("w",encoding="utf-8",dir=target.parent,prefix=".neon-",suffix=".tmp",delete=False) as f:
            temp=f.name;json.dump(data,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(temp,target);temp=None
    finally:
        if temp is not None:Path(temp).unlink(missing_ok=True)

def load_project(path,*,recover_legacy=False):
    data=json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if data.get('version') not in (1,2,3,4,5):raise ValueError('Неизвестный формат проекта')
    rows=data['pages']; pages=[]; sources={}
    if not isinstance(rows,list) or len(rows)>MAX_PAGES:raise ValueError('Слишком много страниц')
    for row in rows:
        src=row.get('source') or data['source']
        if not Path(src).exists():
            moved=Path(path).resolve().parent/Path(src).name
            if not row.get('pixel_sha256') or not moved.exists():
                raise ValueError(f'Исходный файл не найден: {Path(src).name}. Переместите оригинал рядом с проектом.')
            src=str(moved)
        if src not in sources:sources[src]=open_source(src)
        candidates=[p for p in sources[src] if p.name==row['name'] and (not row.get('entry') or row['entry']==p.entry)]
        if row.get('entry_index') is not None:
            candidates=[p for p in candidates if p.entry_index==row['entry_index']]
        if len(candidates)!=1:raise ValueError('Исходная страница не найдена или неоднозначна; проект не открыт')
        old=candidates[0]; fingerprint=row.get('pixel_sha256')
        if fingerprint is not None and fingerprint!=page_identity(old):
            raise ValueError(f'Исходный рисунок изменился: {old.name}. Проект не открыт; восстановите первоначальный файл.')
        p=Page(old.name,old.image.copy(),[],old.source,old.entry,old.entry_index)
        p.regions=[Region(**r) for r in row['regions']]
        p._approval_manifest_required=True
        p.protected_boxes=[list(normalized_box(b,p.image)) for b in row.get('protected_boxes',[])]
        p.import_boxes={k:list(normalized_box(b,p.image)) for k,b in row.get('import_boxes',{}).items()}
        tokens=row.get("txt_imports",[])
        if not isinstance(tokens,list) or any(not isinstance(t,str) or not re.fullmatch(r"[a-f0-9]{64}",t) for t in tokens):raise ValueError("Недействительная история TXT")
        p.txt_imports=list(dict.fromkeys(tokens))
        if fingerprint is None:
            p._legacy_unverified=True
            for reg in p.regions:reg.approved=False;reg.applied=False;reg.saved_approved=None;reg.approved_patch=None
        p_sha=page_identity(p) if any(r.approved_patch or (r.saved_approved and r.saved_approved.get("approved_patch")) for r in p.regions) else None
        for reg in p.regions:
            normalized_box(reg.box,p.image)
            if reg.approved_patch is not None:
                try:_validate_patch(p,reg,reg.approved_patch,p_sha)
                except LegacyApprovalMismatch:
                    if not recover_legacy:raise
                    reg.approved_patch=None;reg.approved=False;reg.applied=False;p._recovered_from=str(Path(path).resolve())
                else:
                    if reg.approved_patch["v"]==1:reg.approved_patch.update(v=2,state_sha256=_approved_state_sig(reg))
            saved=saved_result(reg)
            if saved is not None:
                if saved.approved_patch is not None:
                    try:_validate_patch(p,saved,saved.approved_patch,p_sha)
                    except LegacyApprovalMismatch:
                        if not recover_legacy:raise
                        reg.saved_approved=None;p._recovered_from=str(Path(path).resolve())
                    else:
                        if saved.approved_patch["v"]==1:reg.saved_approved["approved_patch"].update(v=2,state_sha256=_approved_state_sig(saved))
                normalized_box(saved.box,p.image)
                if saved.polygon:validate_polygon(saved.polygon,p.image)
                if saved.valign not in ("top","center","bottom") or saved.size_mode not in ("auto","fixed","fit_max"):raise ValueError("Недопустимый сохранённый набор")
            if reg.valign not in ("top","center","bottom") or reg.size_mode not in ("auto","fixed","fit_max"):
                raise ValueError("Недопустимый режим набора в проекте")
            if reg.polygon:
                reg.polygon,reg.box=validate_polygon(reg.polygon,p.image)
            if reg.cleanup_model=="flux":reg.cleanup_model="lama"
        pages.append(p)
    validate_region_ids(pages)
    root_source=data["source"]
    if not Path(root_source).exists() and pages and len({p.source for p in pages})==1:
        root_source=pages[0].source
    return root_source,pages

def append_sources(pages,paths):
    # Deduplicate re-adding the identical *source member*, not equal pixels.
    # ZIP entries are distinct pages even if their raster or names coincide.
    def key(p):
        return (os.path.normcase(str(Path(p.source).resolve())),p.entry,p.entry_index) if p.source else None
    result=list(pages);seen={key(p) for p in result if p.source}
    paths=sorted(set(str(Path(f).resolve()) for f in paths),key=lambda p:natural(Path(p).name))
    for f in paths:
        for p in open_source(f):
            k=key(p)
            if k not in seen:
                result.append(p);seen.add(k)
                if len(result)>MAX_PAGES:raise ValueError("Превышено число страниц")
    return result

def export_png_batch(pages,folder,indices=None,notices=None):
    if not pages:raise ValueError("Нет страниц для экспорта")
    validate_region_ids(pages)
    folder=Path(folder); indices=list(range(len(pages))) if indices is None else list(dict.fromkeys(indices))
    targets=[folder/f'{i+1:03}_ru.png' for i in indices]
    if any(t.exists() for t in targets):raise FileExistsError("В папке уже есть файлы экспорта; выберите другую папку")
    if any(not 0<=i<len(pages) for i in indices):raise ValueError("Неверная страница")
    prepared=[]
    for i in indices:
        local=[];im,w=render_page(pages[i],notices=local)
        if w:raise ValueError(f'Страница {i+1}: '+ '; '.join(w))
        if notices is not None:notices.extend(f'Страница {i+1}: {x}' for x in local)
        prepared.append(im)
    written=[]
    try:
        for target,im in zip(targets,prepared):
            with target.open('xb') as f:
                written.append(target); im.save(f,format='PNG')
    except Exception:
        for target in written:target.unlink(missing_ok=True)
        raise
    return targets

def refine_imported_boxes(pages, new_regions, protected=None, progress=None):
    """Expand only newly imported boxes using independent CTD evidence.
    Never change existing/manual/approved regions or consume adjacent lettering.
    """
    from ctd_adapter import detect_regions
    protected = protected or {}
    changed = 0
    unresolved = 0
    for pi, regions in new_regions.items():
        page = pages[pi]
        if progress: progress(pi, len(pages))
        try:
            detected = detect_regions(page.image)
        except Exception:
            unresolved += len(regions)
            continue
        seeds = [(r, list(r.box)) for r in page.regions]
        claimed = set()
        for region in regions:
            b = list(region.box)
            bw,bh=b[2]-b[0],b[3]-b[1]
            candidates=[]
            for j,q in enumerate(detected):
                inter=_intersect(b,q)
                if j in claimed or inter < .48*min(_area(b),_area(q)): continue
                # A detector spanning multiple separate areas is ambiguous.
                if any(other is not region and _intersect(q,ob)>.22*_area(ob)
                       for other,ob in seeds): continue
                if any(_intersect(q,ob)>.22*_area(ob) for ob in protected.get(pi,[])): continue
                if _area(q)>2.7*_area(b) or _area(q)<.35*_area(b): continue
                u=_union([b,q])
                if max(b[0]-u[0],u[2]-b[2])>max(18,bw*.65): continue
                if max(b[1]-u[1],u[3]-b[3])>max(18,bh*.4): continue
                # Prefer overlapping full text blocks over a small single column.
                candidates.append((inter/max(_area(b),_area(q)),j,q))
            if not candidates:
                unresolved+=1
                continue
            _,j,q=max(candidates,key=lambda x:x[0])
            u=_union([b,q])
            neighbors=[ob for other,ob in seeds if other is not region]+protected.get(pi,[])
            if any(_intersect(u,ob)>_intersect(b,ob)+2 for ob in neighbors):
                unresolved+=1
                continue
            if u!=b:
                region.box=list(normalized_box(u,page.image))
                changed+=1
            claimed.add(j)
    return changed,unresolved


def page_identity(page):
    im=page.image
    h=hashlib.sha256()
    h.update(f"{im.mode}:{im.width}:{im.height}:".encode("ascii"))
    h.update(im.tobytes())
    return h.hexdigest()


def export_translation_rows(pages):
    rows=[]
    for i,p in enumerate(pages):
        pid=page_identity(p)
        for j,r in enumerate(p.regions):
            if r.kind in (BLOCK_KIND,REVIEW_KIND):continue
            rows.append({"page":i+1,"page_id":pid,"page_name":p.name,"region":j+1,"region_id":r.region_id,"kind":r.kind,"original":r.source_text,"text":r.text,"box":r.box[:]})
    return rows


def resolve_translation_rows(data,pages,current):
    # A globally unique region ID is the only stable automatic binding.
    # A page fingerprint identifies pixels, NOT a logical page occurrence.
    result=[]; ids=None
    ordered=all(natural(a.name)<=natural(b.name) for a,b in zip(pages,pages[1:]))
    def candidates(row,indices,require_original):
        if "box" not in row:return []
        original=row.get("original","")
        if require_original and not original:return []
        return [(i,j) for i in indices for j,r in enumerate(pages[i].regions)
                if r.source_text==original and _overlap(r.box,row["box"])>.8]
    def check_name(row,i):
        if row.get("page_name") and pages[i].name!=row["page_name"]:
            raise ValueError("Имя исходной страницы не совпадает; импорт отменён")
    for raw in data:
        if not isinstance(raw,dict):raise ValueError('Неверная запись')
        row=dict(raw)
        if isinstance(row.get("box"),str):
            try:row["box"]=json.loads(row["box"])
            except (TypeError,ValueError) as exc:raise ValueError("Неверная рамка CSV") from exc
        if row.get("region_id"):
            matches=[(i,j) for i,p in enumerate(pages) for j,r in enumerate(p.regions) if r.region_id==row["region_id"]]
            if len(matches)!=1:raise ValueError("ID области не найден или неоднозначен; импорт отменён")
            i,j=matches[0]
            check_name(row,i)
            if row.get("page_id") and page_identity(pages[i])!=row["page_id"]:
                raise ValueError("Изображение исходной страницы не совпадает; импорт отменён")
            row["page"]=i+1;row["region"]=j+1
        elif row.get("page_id"):
            if ids is None:ids=[page_identity(p) for p in pages]
            matches=[i for i,pid in enumerate(ids) if pid==row["page_id"]]
            # Always check the supplied name, even if only one identical raster remains.
            if row.get("page_name"):matches=[i for i in matches if pages[i].name==row["page_name"]]
            if len(matches)!=1:raise ValueError('Исходная страница JSON не найдена или неоднозначна; импорт отменён')
            i=matches[0]
            if "region" in row:
                js=[j for _,j in candidates(row,[i],False)]
                if len(js)!=1:raise ValueError('Исходная область JSON не найдена или неоднозначна; импорт отменён')
                row["region"]=js[0]+1
            row["page"]=i+1
        elif "region" in row and "original" in row:
            matches=candidates(row,range(len(pages)),len(pages)>1)
            if row.get("page_name"):matches=[(i,j) for i,j in matches if pages[i].name==row["page_name"]]
            if len(matches)!=1:raise ValueError('Старый JSON: не удалось однозначно определить область. Экспортируйте оригиналы заново')
            i,j=matches[0];row["page"]=i+1;row["region"]=j+1
        elif len(pages)>1 and ("region" in row or ("page" in row and not ordered)):
            raise ValueError('В старом JSON нет идентификаторов страниц. Восстановите исходный порядок или экспортируйте оригиналы заново')
        else:
            i=int(row.get("page",current+1))-1
            if not 0<=i<len(pages):raise ValueError("Неверный номер страницы")
            check_name(row,i)
        result.append(row)
    return result


def positional_import(data):
    # Even a unique OCR/box or pixel-hash match can select a surviving twin
    # or the wrong page after deletion. Require an explicit mapping preview.
    return any(not r.get("region_id") for r in data if isinstance(r,dict))

def txt_rows(text,page,index):
    # A blank line occupies its numbered destination; never slide subsequent text.
    lines=[line.strip() for line in text.splitlines()]
    digest=hashlib.sha256(json.dumps(lines,ensure_ascii=False,separators=(",",":")).encode("utf-8")).hexdigest()
    if digest in page.txt_imports:raise ValueError("Этот TXT уже импортирован на данную страницу. Используйте JSON с ID для правки.")
    targets=[(j,r) for j,r in enumerate(page.regions) if not r.text.strip() and not r.approved and not r.saved_approved and is_translatable(r)]
    if not lines or not any(lines):raise ValueError("TXT не содержит переводов")
    if len(lines)>len(targets):raise ValueError("В TXT больше строк, чем пустых областей; импорт отменён")
    rows=[dict(page=index+1,page_id=page_identity(page),page_name=page.name,region=j+1,region_id=r.region_id,kind=r.kind,text=line) for line,(j,r) in zip(lines,targets) if line]
    return rows,digest

class ImportCancelled(Exception):pass

def import_preview(old_pages,trial_pages):
    entries=[]
    for i,(real,trial) in enumerate(zip(old_pages,trial_pages),1):
        previous={r.region_id:r for r in real.regions}
        for j,r in enumerate(trial.regions,1):
            old=previous.get(r.region_id)
            if old is None or old!=r:
                entries.append(f"Стр. {i} ({real.name}), область {j}, {r.box}: {r.text or r.kind}")
        for box in trial.protected_boxes:
            if box not in real.protected_boxes:entries.append(f"Стр. {i} ({real.name}), защита звука {box}")
    return entries

def import_translations(data,pages,current=0,*,refine_boxes=False,refine_report=None,progress=None,allow_positional=False,confirm=None):
    # Transaction: stage only region data; source images are shared, never mutated.
    validate_region_ids(pages)
    if not isinstance(data,list):raise ValueError("Ожидается список реплик JSON")
    if positional_import(data) and not allow_positional and confirm is None:
        raise ValueError("Импорт без стабильных ID требует подтверждения привязки")
    staged=[copy.copy(p) for p in pages]
    for p in staged:
        p.regions=copy.deepcopy(p.regions);p.protected_boxes=copy.deepcopy(p.protected_boxes);p.import_boxes=copy.deepcopy(p.import_boxes)
    report={}
    count=_import_translations_staged(data,staged,current,refine_boxes=refine_boxes,refine_report=report,progress=progress)
    validate_region_ids(staged)
    if confirm is not None and not confirm(import_preview(pages,staged)):raise ImportCancelled()
    for real,trial in zip(pages,staged):
        old={r.region_id:r for r in real.regions}
        committed=[]
        for r in trial.regions:
            if r.region_id in old:
                original=old[r.region_id]
                original.__dict__.update(copy.deepcopy(r.__dict__))
                committed.append(original)
            else:committed.append(r)
        real.regions[:]=committed;real.protected_boxes=trial.protected_boxes;real.import_boxes=trial.import_boxes
    if refine_report is not None:refine_report.update(report)
    return count

def _import_translations_staged(data,pages,current=0,*,refine_boxes=False,refine_report=None,progress=None):
    # JSON list: [{"page":1,"text":"...","box":[x1,y1,x2,y2],"kind":"Реплика"}]
    if not isinstance(data,list):raise ValueError('Ожидается список реплик JSON')
    data=resolve_translation_rows(data,pages,current)
    count=0
    new_regions={}
    protected={}
    assigned=set()
    def claim(reg):
        if reg.region_id in assigned:raise ValueError("Повторное назначение перевода одной области; импорт отменён")
        assigned.add(reg.region_id)
    for row in data:
        if not isinstance(row,dict):raise ValueError('Неверная запись')
        page=int(row.get('page',current+1))-1
        if not 0<=page<len(pages):raise ValueError('Неверный номер страницы')
        p=pages[page]; text=row.get('text',''); kind=row.get('kind','Реплика')
        if not isinstance(text,str):raise ValueError("Перевод должен быть строкой, null и другие типы недопустимы")
        if kind not in ("Реплика","Мысли","Повествование","Название","Звук",BLOCK_KIND,REVIEW_KIND):raise ValueError("Неизвестный тип области")
        if text.lstrip().startswith('[Звук]') or kind=='Звук':
            if 'box' in row:
                sb=list(normalized_box(row['box'],p.image));protected.setdefault(page,[]).append(sb)
                if sb not in p.protected_boxes:p.protected_boxes.append(sb)
            if 'region' in row:
                ri=int(row['region'])-1
                if not 0<=ri<len(p.regions):raise ValueError('Неверная область звука')
                if has_export_result(p.regions[ri]):raise ValueError('Утверждённая область не изменена')
                if p.regions[ri].kind in (BLOCK_KIND,REVIEW_KIND):raise ValueError('Нельзя изменить нетекстовую область через импорт')
                claim(p.regions[ri]);p.regions[ri].kind='Звук';p.regions[ri].applied=False
            continue
        if kind in (BLOCK_KIND,REVIEW_KIND):
            if text.strip():raise ValueError("Плашки и спорные области не принимают перевод")
            continue
        if not text.strip():continue
        if "region" in row:
            ri=int(row["region"])-1
            if not 0<=ri<len(p.regions):raise ValueError(f"Страница {page+1}: неверная область")
            reg=p.regions[ri]
            if has_export_result(reg):raise ValueError(f"Страница {page+1}, область {ri+1}: уже утверждена")
            if not is_translatable(reg):raise ValueError("Нельзя импортировать перевод в плашку, звук или спорную область")
            claim(reg);reg.text=text;reg.kind=kind;reg.applied=False
            if not reg.source_text and isinstance(row.get('source'),str):reg.source_text=row['source']
        elif "box" in row:
            b=list(normalized_box(row["box"],p.image)); matches=[r for r in p.regions if _overlap(r.box,b)>.80]
            if len(matches)>1:raise ValueError("Границы перевода неоднозначны; импорт отменён")
            match=matches[0] if matches else None
            if match:
                if has_export_result(match):raise ValueError("Область уже утверждена")
                if not is_translatable(match):raise ValueError("Нельзя импортировать перевод в нетекстовую область")
                claim(match);match.text=text;match.kind=kind;match.applied=False
                if not match.source_text and isinstance(row.get('source'),str):match.source_text=row['source']
            else:
                reg=Region(b,text,kind,source_text=str(row.get('source','')))
                claim(reg);p.regions.append(reg);p.import_boxes[reg.region_id]=list(b)
                new_regions.setdefault(page,[]).append(reg)
        else:
            empties=[r for r in p.regions if not r.text and not has_export_result(r) and is_translatable(r)]
            if not empties: raise ValueError(f'На странице {page+1} недостаточно областей')
            claim(empties[0]);empties[0].text=text;empties[0].kind=kind;empties[0].applied=False
        count+=1
    if refine_boxes and new_regions:
        try:changed,unresolved=refine_imported_boxes(pages,new_regions,protected,progress)
        except ImportError:changed,unresolved=0,sum(map(len,new_regions.values()))
        if refine_report is not None:refine_report.update(changed=changed,unresolved=unresolved)
    return count

def export_zip(pages,path,notices=None):
    if not pages:raise ValueError("Нет страниц для экспорта")
    validate_region_ids(pages)
    path=Path(path)
    if path.suffix.lower()!='.zip':raise ValueError('Нужен файл ZIP')
    if path.exists():raise FileExistsError('Выберите новое имя ZIP, старый файл не изменён')
    prepared=[]
    for i,p in enumerate(pages,1):
        page_notices=[]
        im,w=render_page(p,notices=page_notices)
        if notices is not None:notices.extend(f"Страница {i}: {n}" for n in page_notices)
        if w:raise ValueError(f'Страница {i}: '+'; '.join(w))
        prepared.append(im)
    # Exclusive creation; remove only our own incomplete output on failure.
    with path.open('xb') as f:
        try:
            with zipfile.ZipFile(f,'w',zipfile.ZIP_DEFLATED) as z:
                for i,im in enumerate(prepared,1):
                    b=io.BytesIO();im.save(b,format='PNG');z.writestr(f'{i:03}.png',b.getvalue())
        except Exception:
            f.close();path.unlink(missing_ok=True);raise


_OCR=None
_OCR_KEY=None

def _ocr_lines(im,min_score=.60,details=False):
    global _OCR,_OCR_KEY
    from model_manager import CATALOG,require_model,file_identity
    fields={"PP-OCRv6_det_small.onnx":"Det.model_path","ch_ppocr_mobile_v2.0_cls_mobile.onnx":"Cls.model_path","PP-OCRv6_rec_small.onnx":"Rec.model_path"}
    paths={};identities=[]
    try:
        for i,item in enumerate(CATALOG["rapid"]["files"]):
            p=require_model("rapid",i)
            paths[fields[p.name]]=str(p)
            identities.append((file_identity(p),item["sha256"]))
    except Exception:
        _OCR=None;_OCR_KEY=None
        raise
    key=tuple(identities)
    if _OCR is None or _OCR_KEY!=key:
        _OCR=None;_OCR_KEY=None
        import sys
        deps=Path(__file__).resolve().parents[1]/'.ocrdeps'
        if deps.is_dir() and not getattr(sys,'frozen',False):sys.path.insert(0,str(deps))
        from rapidocr import RapidOCR
        _OCR=RapidOCR(params={'Global.log_level':'warning','EngineConfig.onnxruntime.intra_op_num_threads':4,'EngineConfig.onnxruntime.inter_op_num_threads':1,**paths})
        _OCR_KEY=key
    lines=[]
    # Tile long webtoon pages rather than downsampling to a single tiny strip.
    step=1320;tile_height=1500
    for top in range(0,im.height,step):
        bottom=min(top+tile_height,im.height)
        tile=im.crop((0,top,im.width,bottom))
        result=_OCR(tile,use_det=True,use_cls=False,use_rec=True,box_thresh=0.45,text_score=0.30)
        if result.boxes is None or result.txts is None:continue
        for pts,score,recognized in zip(result.boxes,result.scores,result.txts):
            if float(score)<min_score:continue
            letters=sum(c.isalpha() for c in recognized)
            punct=sum(c in '!?…' for c in recognized)
            hangul=any('\uac00'<=c<='\ud7af' for c in recognized)
            # Mouths and other drawings can be detected as a single '0'.
            # Require letters or meaningful multi-character punctuation.
            if not (letters>=2 or (letters==1 and hangul and float(score)>.80) or punct>=2):continue
            pts=np.asarray(pts)
            x1,y1=np.floor(pts.min(axis=0)).astype(int)
            x2,y2=np.ceil(pts.max(axis=0)).astype(int)
            if x2-x1<12 or y2-y1<7:continue
            b=[max(0,int(x1)),max(0,int(y1)+top),min(im.width,int(x2)),min(im.height,int(y2)+top)]
            if b[2]<=b[0] or b[3]<=b[1]:continue
            lines.append((b,float(score),str(recognized)))
        if bottom==im.height:break
    # Prefer the highest confidence of duplicate detections in overlapping tiles.
    kept=[]
    for b,score,recognized in sorted(lines,key=lambda x:-x[1]):
        if any(_overlap(b,k[0])>0.55 for k in kept):continue
        kept.append((b,score,recognized))
    kept.sort(key=lambda item:(item[0][1],item[0][0]))
    return kept if details else [b for b,_,_ in kept]

def _intersect(a,b):
    return max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))

def _area(b):
    return max(0,b[2]-b[0])*max(0,b[3]-b[1])

def _overlap(a,b):
    x=_intersect(a,b)
    return x/max(1,min(_area(a),_area(b)))

def _union(boxes):
    return [min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes)]

def _padding(b,im,pad=5):
    return [max(0,b[0]-pad),max(0,b[1]-pad),min(im.width,b[2]+pad),min(im.height,b[3]+pad)]

def rapid_reading_order(result):
    texts=list(result.txts or [])
    boxes=getattr(result,"boxes",None)
    if len(texts)<2 or boxes is None or len(boxes)!=len(texts):return texts
    # Keep engine order for horizontal and non-Japanese text. Vertical Japanese
    # columns have tall, distinct bounding boxes; order columns right to left,
    # fragments within a column top to bottom.
    japanese=sum(1 for t in texts for c in t if "\u3040"<=c<="\u30ff" or "\u4e00"<=c<="\u9fff")
    chars=sum(len(t.strip()) for t in texts)
    if not chars:return texts
    rects=[]
    for box in boxes:
        a=np.asarray(box);x1,y1=np.min(a,axis=0);x2,y2=np.max(a,axis=0)
        rects.append((float(x1),float(y1),float(x2),float(y2)))
    tall=sum(y2-y1>=1.35*max(1,x2-x1) for x1,y1,x2,y2 in rects)
    if japanese/chars>=.5 and not tall:return texts
    if japanese/chars<.5:
        # Keep a mixed/vertical non-Japanese layout as returned rather than
        # guessing. For ordinary horizontal rows sort by their shared baseline.
        if tall>=math.ceil(len(rects)*.6):return texts
        rows=[]
        for i in sorted(range(len(rects)),key=lambda i:(rects[i][1],rects[i][0])):
            b=rects[i];best=None;score=0.
            for row in rows:
                a=rects[row[0]]
                shared=max(0,min(a[3],b[3])-max(a[1],b[1]))/max(1,min(a[3]-a[1],b[3]-b[1]))
                if shared>.50 and shared>score:best=row;score=shared
            if best is None:rows.append([i])
            else:best.append(i)
        joiner="" if japanese/chars>=.5 else " "
        return [joiner.join(texts[i] for i in sorted(row,key=lambda j:rects[j][0])) for row in rows]
    widths=[max(1,b[2]-b[0]) for b in rects];tol=max(4,float(np.median(widths))*.55)
    cols=[]
    for i in sorted(range(len(rects)),key=lambda i:-(rects[i][0]+rects[i][2])/2):
        center=(rects[i][0]+rects[i][2])/2
        if cols and abs(center-cols[-1][0])<=tol:
            cols[-1][1].append(i)
        else:cols.append((center,[i]))
    if len(cols)<2:return texts
    envelopes=[]
    for _,ids in cols:
        envelopes.append((min(rects[i][0] for i in ids),min(rects[i][1] for i in ids),max(rects[i][2] for i in ids),max(rects[i][3] for i in ids)))
    vertical=sum(y2-y1>=1.35*max(1,x2-x1) for x1,y1,x2,y2 in envelopes)
    if vertical<math.ceil(len(cols)*.6):return texts
    # Distinct columns should overlap in their vertical extent (not separate rows).
    if not any(min(a[3],b[3])>max(a[1],b[1]) for a,b in zip(envelopes,envelopes[1:])):return texts
    return [texts[i] for _,ids in cols for i in sorted(ids,key=lambda i:rects[i][1])]

def recognize_originals(im,regions,mode):
    return recognize_originals_many([(im,r) for r in regions],mode)

def recognize_originals_many(items,mode):
    crops=[]
    items=list(items)
    for im,r in items:
        b=normalized_box(r.box,im);crop=im.crop(b)
        if r.polygon:
            a=np.array(crop);a[shape_mask(r,b)==0]=assess_background(crop)[0];crop=Image.fromarray(a)
        crops.append(crop)
    confidence=[]
    if mode=="rapid":
        texts=[]
        for crop in crops:
            _ocr_lines(crop)
            result=_OCR(crop,use_det=True,use_cls=False,use_rec=True,box_thresh=.35,text_score=.20)
            texts.append("\n".join(rapid_reading_order(result)))
            raw_scores=getattr(result,"scores",None)
            scores=np.asarray(raw_scores,dtype=float).ravel() if raw_scores is not None else np.array([])
            scores=scores[np.isfinite(scores)]
            confidence.append((float(np.median(scores)),float(scores.min())) if scores.size else None)
    else:
        from ai_bridge import recognize_crops
        texts=recognize_crops(crops,mode)
    if len(texts)!=len(items):raise ValueError("OCR вернул другое число реплик")
    for index,((_,r),text) in enumerate(zip(items,texts)):
        r.source_text=str(text);r.ocr_model=mode
        if getattr(r,"_detector",None)=="bubble":
            r._ocr_warning=""
            if not r.source_text.strip():
                r._ocr_warning="OCR не распознал текст в целой реплике; проверьте область."
                if not r.approved and not r.text.strip():r.kind=REVIEW_KIND
            elif mode=="rapid" and confidence[index] is not None and (confidence[index][0]<.60 or confidence[index][1]<.35):
                r._ocr_warning="Низкая уверенность RapidOCR; проверьте оригинал. Для корейского текста рекомендуем PaddleOCR-VL."
                if not r.approved and not r.text.strip():r.kind=REVIEW_KIND
            elif getattr(r,"_detected_lines",0)>=3 and len(r.source_text.splitlines())<max(1,r._detected_lines//2):
                r._ocr_warning="OCR вернул мало строк относительно геометрии; проверьте полноту. Сам перенос строк может отличаться."
    return texts

_DOMAIN=re.compile(r"(?i)\b(?:[a-z0-9][a-z0-9-]*\.)+(?:com|net|org|io|ru|co|me|to|gg)\b")

def _banner_box(im,domain_box):
    """Find a solid, wide graphic enclosing a URL; never approve it automatically."""
    import cv2
    x1,y1,x2,y2=domain_box;w=x2-x1;h=y2-y1
    if w<2*h:return None
    ext=(max(0,x1-max(30,w)),max(0,y1-3*h),min(im.width,x2+max(30,w)),min(im.height,y2+3*h))
    rgb=np.array(im.crop(ext));a=rgb[y1-ext[1]:y2-ext[1],x1-ext[0]:x2-ext[0]]
    if not a.size:return None
    quant=(a.reshape(-1,3)//24).astype(np.int32); bins=(quant[:,0]*121+quant[:,1]*11+quant[:,2])
    counts=np.bincount(bins,minlength=1331);candidates=np.argsort(counts)[-5:][::-1]
    best=None
    for k in candidates:
        values=a.reshape(-1,3)[bins==k]
        if len(values)<max(12,a.shape[0]*a.shape[1]*.08):continue
        color=np.median(values,axis=0); distance=np.max(np.abs(rgb.astype(np.int16)-color),axis=2)
        mask=(distance<=35).astype(np.uint8)
        mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((3,3),np.uint8))
        _,_,stats,_=cv2.connectedComponentsWithStats(mask,8)
        for x,y,bw,bh,area in stats[1:]:
            b=[int(x)+ext[0],int(y)+ext[1],int(x+bw)+ext[0],int(y+bh)+ext[1]]
            if bw<2*bh or bw<w or bh<h or area/(bw*bh)<.42:continue
            if _intersect(b,domain_box)<.92*_area(domain_box) or _area(b)>6*_area(domain_box):continue
            if (best is None or _area(b)>_area(best)) and (b[0]>ext[0] or ext[0]==0) and (b[1]>ext[1] or ext[1]==0) and (b[2]<ext[2] or ext[2]==im.width) and (b[3]<ext[3] or ext[3]==im.height):best=b
    return best

def _banner_regions(im,records):
    result=[]
    for box,score,txt in records:
        if score<.80 or not _DOMAIN.search(txt):continue
        b=_banner_box(im,box)
        if b is None or any(_overlap(b,r.box)>.65 for r in result):continue
        # Include the whole graphic rather than just the recognized letters.
        text="\n".join(t for q,_,t in records if _intersect(b,q)>=.80*_area(q))
        result.append(Region(_padding(b,im,4),kind=BLOCK_KIND,source_text=text,cleanup_model="anime_lama",force=True))
    return result

def merge_detection_candidates(im, rapid, ctd):
    """Keep Rapid geometry/IDs; add CTD-only candidates for review, never
    auto-approve a drawing or an unsupported OCR hypothesis.
    """
    merged=list(rapid)
    for box in ctd:
        area=_area(box)
        if area<=0:continue
        if any(_intersect(box,q.box)/max(1,min(area,_area(q.box)))>.60 for q in merged):continue
        merged.append(Region(list(box),kind=REVIEW_KIND,mask_model="ctd"))
    return sorted(merged,key=lambda r:(r.box[1],r.box[0]))

def suggest_regions(im,detector="rapid",ocr_mode="rapid"):
    if detector in ("bubble","bubble_rtl"):
        from model_manager import installed
        from dialogue_detector import detect_dialogue,reading_order
        raw=_ocr_lines(im,min_score=.30,details=True)
        banners=_banner_regions(im,[item for item in raw if item[1]>=.60])
        ctd=[]
        if installed("ctd"):
            from ctd_adapter import detect_regions
            ctd=detect_regions(im)
        layout=[]
        if installed("rt_detr"):
            from rt_detr_adapter import detect_layout
            layout=detect_layout(im)
        regions=detect_dialogue(im,raw,ctd,layout,banners)
        return reading_order(im,regions,detector=="bubble_rtl")
    if detector=="ensemble":
        from ctd_adapter import detect_regions
        rapid=suggest_regions(im,"rapid",ocr_mode)
        # CTD is complementary, not authoritative. Report an unavailable
        # model rather than silently pretending to have run both.
        return merge_detection_candidates(im,rapid,detect_regions(im))
    raw=_ocr_lines(im,min_score=.30,details=True)
    confident=[item for item in raw if item[1]>=.60]
    banners=_banner_regions(im,confident)
    if detector=="ctd":
        from ctd_adapter import detect_regions
        result=[]
        for b in detect_regions(im):
            if any(_overlap(b,r.box)>.5 for r in banners):continue
            # Keep CTD-only candidates for non-Latin scripts and drawings as review-only,
            # not as ordinary translatable regions, unless OCR also confirms them.
            supported=any(_overlap(b,q)>.45 for q,_,_ in confident)
            result.append(Region(b,kind="Реплика" if supported else REVIEW_KIND,mask_model="ctd"))
        return sorted(result+banners,key=lambda r:(r.box[1],r.box[0]))
    # A geometric bubble alone must never be treated as text.
    # OCR detection is mandatory; on failure UI reports it instead of silently
    # reverting to the old false-positive-prone heuristic.
    weak=[(b,score,txt) for b,score,txt in raw if score<.60 and not any(_overlap(b,r.box)>.5 for r in banners)]
    review=[]
    for b,score,txt in weak:
        latin=bool(re.fullmatch(r"[A-Za-zÀ-ÿ0-9 .,!?’\"-]+",txt))
        keep=detector=="rapid_sensitive" or (latin and score>=.55)
        # For uncertain candidates, keep an independent visual check when available.
        if not keep:
            try:
                from ctd_adapter import detect_regions
                ex=_padding(b,im,32);crop=im.crop(ex)
                for q in detect_regions(crop):
                    q=[q[0]+ex[0],q[1]+ex[1],q[2]+ex[0],q[3]+ex[1]]
                    if _intersect(q,b)>=.45*_area(b):keep=True;break
            except Exception:pass  # Optional corroboration; sensitive mode remains available.
        if keep:review.append(Region(_padding(b,im,6),kind=REVIEW_KIND,source_text=txt))
    lines=[b for b,_,_ in confident if not any(_overlap(b,r.box)>.5 for r in banners)]
    if not lines:return sorted(banners+review,key=lambda r:(r.box[1],r.box[0]))
    geom=_suggest_geometry(im)
    selected=[];used=set()
    # Group text within a geometrically plausible bubble, where available.
    for r in geom:
        matches=[i for i,b in enumerate(lines) if i not in used and _overlap(r.box,b)>.45]
        if not matches:continue
        b=_union([lines[i] for i in matches])
        proposed=_padding(b,im,6)
        # Keep the older geometry only if it safely contains all detected text.
        if _intersect(r.box,b)>=.98*_area(b):proposed=_union([proposed,r.box])
        selected.append(proposed);used.update(matches)
    # Merge neighboring aligned OCR lines, including transparent captions.
    rest=[b for i,b in enumerate(lines) if i not in used]
    groups=[]
    for b in rest:
        bh=b[3]-b[1];bc=(b[0]+b[2])/2
        best=None; best_gap=1e9
        for g in groups:
            last=g[-1];lh=last[3]-last[1];gap=b[1]-last[3]
            span=max(0,min(last[2],b[2])-max(last[0],b[0]))
            ratio=span/max(1,min(last[2]-last[0],b[2]-b[0]))
            c=(last[0]+last[2])/2
            if -min(lh,bh)*.3<=gap<=max(12,1.05*max(lh,bh)) and .43<=bh/max(lh,1)<=2.3 and (ratio>.35 or abs(bc-c)<max(lh,bh)) and abs(gap)<best_gap:
                best=g;best_gap=abs(gap)
        if best is None:groups.append([b])
        else:best.append(b)
    selected.extend(_padding(_union(g),im,7) for g in groups)
    result=[]
    for b in sorted(selected,key=lambda b:(b[1],b[0])):
        try: normalized_box(b,im)
        except ValueError:continue
        if not any(_overlap(b,r.box)>.75 for r in result):
            result.append(Region(b))
    review=[r for r in review if not any(_overlap(r.box,q.box)>.35 for q in result)]
    return sorted(result+banners+review,key=lambda r:(r.box[1],r.box[0]))



