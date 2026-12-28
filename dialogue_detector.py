"""Conservative dialogue grouping. Model detections guide geometry; artwork
is never treated as approved text. Regions are tight ink envelopes, not
rectangles covering the entire balloon."""
import math
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

def area(b):return max(0,b[2]-b[0])*max(0,b[3]-b[1])
def intersection(a,b):return max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
def inside(b,a):return intersection(b,a)/max(1,area(b))
def overlap(a,b):return intersection(a,b)/max(1,min(area(a),area(b)))
def center(b):return ((b[0]+b[2])/2,(b[1]+b[3])/2)
def union(boxes):return [min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes)]
def clip(b,w,h):return [max(0,min(w,math.floor(b[0]))),max(0,min(h,math.floor(b[1]))),max(0,min(w,math.ceil(b[2]))),max(0,min(h,math.ceil(b[3])))]
def pad(b,w,h,n):return clip((b[0]-n,b[1]-n,b[2]+n,b[3]+n),w,h)
def contained_center(b,a):
    x,y=center(b);return a[0]<=x<a[2] and a[1]<=y<a[3]

def _labels(mask):
    import cv2
    return cv2.connectedComponentsWithStats(mask.astype(np.uint8),8)

def _ink(filled,rgb,light=True,exclude=None):
    """Ink holes inside a verified neutral interior, away from border/tail."""
    if filled.size==0 or filled.sum()<60:return None
    d=ndi.distance_transform_edt(filled)
    safe=d>=max(1.7,min(3.2,min(filled.shape)*.035))
    lum=rgb.mean(2)
    mark=safe & ((lum<160) if light else (lum>165))
    if exclude is not None:mark &= ~exclude
    if mark.sum()<10 or mark.sum()>filled.sum()*.37:return None
    n,labels,st,_=_labels(mark)
    out=np.zeros_like(mark)
    pieces=0
    for i,(x,y,w,h,a) in enumerate(st[1:],1):
        if a<3 or max(w,h)>max(filled.shape)*.85:continue
        # A long straight edge cannot corroborate typography.
        if (w>10*h and w>40) or (h>10*w and h>40):continue
        out[labels==i]=True;pieces+=1
    if not out.any():return None
    ys,xs=np.where(out)
    b=[int(xs.min()),int(ys.min()),int(xs.max()+1),int(ys.max()+1)]
    if b[2]-b[0]<5 or b[3]-b[1]<5:return None
    # Estimate physical rows for diagnostics, without inferring text.
    counts=out.sum(1);active=counts>=max(1,round((b[2]-b[0])*.012))
    active=ndi.binary_closing(active,structure=np.ones(3,bool))
    ranges=ndi.find_objects(ndi.label(active)[0]);rows=sum(sl[0].stop-sl[0].start>=2 for sl in ranges if sl)
    return b,pieces,max(1,rows)

def _split_lobes(filled):
    """Separate connected balloons only at a narrow bridge between substantial
    eroded interiors. Tiny spikes and tails never form independent regions."""
    if min(filled.shape)<24:return [filled]
    dist=ndi.distance_transform_edt(filled)
    radius=min(18,max(3,int(min(filled.shape)*.09)))
    n,lab,stat,_=_labels(dist>radius)
    if n<=2:return [filled]
    largest=max(stat[1:,4],default=0)
    ids=[i for i in range(1,n) if stat[i,4]>=max(65,.18*largest)]
    if not 2<=len(ids)<=4:return [filled]
    cores=np.isin(lab,ids)
    nearest=ndi.distance_transform_edt(~cores,return_distances=False,return_indices=True)
    assigned=lab[tuple(nearest)]
    masks=[filled&(assigned==i) for i in ids]
    if min(m.sum() for m in masks)<.12*filled.sum():return [filled]
    return masks

def _geom_tile(rgb,origin,scale,full_shape):
    """Detect neutral enclosed balloons; use solid coloured panels as clipped
    scopes when a balloon touches a white page gutter."""
    import cv2
    h,w=rgb.shape[:2];white=(rgb.min(2)>226)&((rgb.max(2).astype(np.int16)-rgb.min(2))<30)
    color=(rgb.max(2).astype(np.int16)-rgb.min(2))>24
    scopes=[(0,0,w,h,False)]
    if color.mean()>.08:
        nonwhite=cv2.morphologyEx((~white).astype(np.uint8),cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))>0
        n,lab,stats,_=_labels(nonwhite)
        for x,y,bw,bh,a in stats[1:]:
            if bw<max(55,w*.12) or bh<50 or a<max(1100,w*h*.008) or a/(bw*bh)<.42:continue
            if bw>w*.98 and bh>h*.98:continue
            if color[y:y+bh,x:x+bw].mean()<.12:continue
            scopes.append((int(x),int(y),int(x+bw),int(y+bh),True))
    out=[]
    for sx,sy,ex,ey,panel in scopes:
        a=rgb[sy:ey,sx:ex]; sh,sw=a.shape[:2]
        if min(sh,sw)<20:continue
        for light in (True,False):
            neutral=((a.min(2)>226)&((a.max(2).astype(np.int16)-a.min(2))<30)) if light else (a.max(2)<39)
            n,labels,stats,_=_labels(neutral)
            for i,(x,y,bw,bh,size) in enumerate(stats[1:],1):
                if bw<18 or bh<13 or size<130 or bw*bh>.50*sw*sh or bw>sw*.94 or bh>sh*.94:continue
                if not panel and (x==0 or y==0 or x+bw==sw or y+bh==sh):continue
                m=labels[y:y+bh,x:x+bw]==i
                filled=ndi.binary_fill_holes(m)
                if size<.42*bw*bh or not filled.any():continue
                rgbpart=a[y:y+bh,x:x+bw]
                for part in _split_lobes(filled):
                    evidence=_ink(part,rgbpart,light)
                    if evidence is None:continue
                    bb,pieces,rows=evidence
                    if pieces<2:continue
                    ys,xs=np.where(part)
                    def mapbox(z):return clip(((z[0]+sx+x)/scale+origin[0],(z[1]+sy+y)/scale+origin[1],(z[2]+sx+x)/scale+origin[0],(z[3]+sy+y)/scale+origin[1]),*full_shape)
                    ink=mapbox(bb);outer=mapbox([xs.min(),ys.min(),xs.max()+1,ys.max()+1])
                    if area(ink)>0:out.append({"box":ink,"outer":outer,"pieces":pieces,"rows":rows})
    return out

def geometry_balloon_candidates(im):
    w,h=im.size;scale=min(1.,1200/max(1,w))
    tile=max(400,round(1500/scale));step=max(1,round(tile*.78))
    out=[]
    for y in range(0,h,step):
        bottom=min(h,y+tile);crop=im.crop((0,y,w,bottom))
        rgb=np.asarray(crop.resize((max(1,round(w*scale)),max(1,round(crop.height*scale))),Image.Resampling.BILINEAR).convert("RGB"))
        out.extend(_geom_tile(rgb,(0,y),scale,(w,h)))
        if bottom==h:break
    kept=[]
    for q in sorted(out,key=lambda a:(-a["pieces"],area(a["outer"]))):
        if any(overlap(q["box"],k["box"])>.70 and max(area(q["box"]),area(k["box"]))/max(1,min(area(q["box"]),area(k["box"])))<2.8 for k in kept):continue
        kept.append(q)
    return kept

def _ink_in_prediction(im,outer,exclude):
    """RT-DETR predicts the balloon, but its rectangle may include artwork.
    Extract dark holes of its neutral interior instead of using the rectangle."""
    w,h=im.size;outer=clip(outer,w,h)
    if area(outer)<64:return None
    crop=im.crop(outer);scale=min(1.,680/max(crop.size))
    rgb=np.asarray(crop.resize((max(1,round(crop.width*scale)),max(1,round(crop.height*scale))),Image.Resampling.BILINEAR).convert("RGB"))
    mask_ex=np.zeros(rgb.shape[:2],bool)
    for q in exclude:
        x=max(0,math.floor((q[0]-outer[0])*scale));y=max(0,math.floor((q[1]-outer[1])*scale));r=min(rgb.shape[1],math.ceil((q[2]-outer[0])*scale));d=min(rgb.shape[0],math.ceil((q[3]-outer[1])*scale))
        if x<r and y<d:mask_ex[y:d,x:r]=True
    best=None
    for light in (True,False):
        neutral=(rgb.min(2)>226)&((rgb.max(2).astype(np.int16)-rgb.min(2))<30) if light else rgb.max(2)<39
        n,lab,st,_=_labels(neutral)
        if n<2:continue
        i=int(np.argmax(st[1:,4]))+1
        if st[i,4]<rgb.shape[0]*rgb.shape[1]*.18:continue
        filled=ndi.binary_fill_holes(lab==i)
        evidence=_ink(filled,rgb,light,mask_ex)
        if evidence is None:continue
        box,pieces,rows=evidence
        b=clip((outer[0]+box[0]/scale,outer[1]+box[1]/scale,outer[0]+box[2]/scale,outer[1]+box[3]/scale),w,h)
        candidate={"box":b,"pieces":pieces,"rows":rows}
        if best is None or pieces>best["pieces"]:best=candidate
    return best

def _assign(box,containers):
    best=None;score=0.
    for i,b in enumerate(containers):
        f=inside(box,b)
        if f<.50 or not contained_center(box,b):continue
        quality=f+.04*min(1,area(box)/max(1,area(b)))
        if quality>score:best=i;score=quality
    return best

def group_dialogue(im,raw,ctd,layout,banners=()):
    """Fuse the explicit balloon and text classes before accepting any region.
    CTD and OCR agreement are supporting evidence, not permission to erase."""
    from editor_core import Region,REVIEW_KIND
    w,h=im.size;out=[];used_raw=set();used_ctd=set()
    def blocked(b):return any(overlap(b,r.box)>.35 for r in banners)
    balloons=[r for r in layout if r["kind"]=="bubble" and not blocked(r["box"])]
    text=[r for r in layout if r["kind"]=="text_bubble" and not blocked(r["box"])]
    containers=[r["box"] for r in balloons]
    ti={i:_assign(row["box"],containers) for i,row in enumerate(text)}
    ri={i:_assign(row[0],containers) for i,row in enumerate(raw)}
    ci={i:_assign(b,containers) for i,b in enumerate(ctd)}
    for i,row in enumerate(balloons):
        outer=row["box"]
        t_ids=[j for j,k in ti.items() if k==i]
        r_ids=[j for j,k in ri.items() if k==i]
        c_ids=[j for j,k in ci.items() if k==i]
        # Suppress the ink of neighboring balloons when their outer boxes overlap.
        other=[q["box"] for j,q in enumerate(text) if ti[j] is not None and ti[j]!=i and intersection(q["box"],outer)]
        evidence=_ink_in_prediction(im,outer,other)
        # CTD is complementary; union its boxes only when near the actual
        # ink/model text envelope. Never expand to the full bubble rectangle.
        pieces=[text[j]["box"] for j in t_ids]
        pieces.extend(raw[j][0] for j in r_ids if raw[j][1]>=.55 and inside(raw[j][0],outer)>=.82)
        if evidence and (not pieces or overlap(evidence["box"],union(pieces))>.35):
            visual=evidence["box"]
            if pieces and t_ids:
                # The predicted text itself is stronger evidence than a dark
                # border hole. Geometry may refine its envelope by a small
                # amount, but a separate line needs OCR/CTD corroboration.
                detected=union(pieces)
                margin=max(4,min(20,round(min(detected[2]-detected[0],detected[3]-detected[1])*.035)))
                limit=pad(detected,w,h,margin)
                visual=[max(visual[0],limit[0]),max(visual[1],limit[1]),min(visual[2],limit[2]),min(visual[3],limit[3])]
            if area(visual)>0:pieces.append(visual)
        if not pieces:
            pieces=[ctd[j] for j in c_ids if inside(ctd[j],outer)>.75]
        if not pieces:continue
        base=union(pieces)
        for j in c_ids:
            b=ctd[j]
            if inside(b,outer)>=.90 and (overlap(b,base)>.25 or (evidence and overlap(b,evidence["box"])>.35)):
                trial=union([base,b])
                if area(trial)<=.86*area(outer) and not any(overlap(trial,q)>.12 for q in other):base=trial
        if any(overlap(base,q)>.12 for q in other):
            base=union([text[j]["box"] for j in t_ids]) if t_ids else base
        if area(base)<40 or area(base)>.94*area(outer) or blocked(base):continue
        reliable=(any(text[j]["score"]>=.55 for j in t_ids) or any(raw[j][1]>=.65 for j in r_ids)) and not row.get("edge",False)
        proposed=pad(base,w,h,max(3,min(10,round(min(base[2]-base[0],base[3]-base[1])*.04))))
        if any(overlap(proposed,q.box)>.45 for q in out):continue
        reg=Region(proposed,kind="Реплика" if reliable else REVIEW_KIND)
        reg._detector="bubble";reg._detected_lines=evidence["rows"] if evidence else 0
        out.append(reg);used_raw.update(r_ids);used_ctd.update(c_ids)
    # Independent light/dark geometry catches missed bubbles even without RT.
    for g in geometry_balloon_candidates(im):
        b=g["box"];outer=g["outer"]
        if blocked(b) or any(overlap(b,r.box)>.30 for r in out):continue
        if any(overlap(b,row["box"])>.62 for row in text if area(row["box"])>2*area(b)):continue
        r_ids=[j for j,(q,score,_) in enumerate(raw) if j not in used_raw and contained_center(q,outer) and inside(q,outer)>.6 and not blocked(q)]
        c_ids=[j for j,q in enumerate(ctd) if j not in used_ctd and contained_center(q,outer) and inside(q,outer)>.6 and overlap(q,b)>.25 and not blocked(q)]
        if not r_ids and not c_ids:continue # drawings alone are never candidates
        # A connection to a neighboring bubble cannot swallow an existing region.
        if any(overlap(outer,r.box)>.3 for r in out):continue
        pieces=[b]+[raw[j][0] for j in r_ids if raw[j][1]>=.55 and inside(raw[j][0],outer)>.85]
        b=union(pieces)
        if area(b)>.94*area(outer) or blocked(b):continue
        reliable=any(raw[j][1]>=.60 for j in r_ids)
        reg=Region(pad(b,w,h,max(3,min(9,round(min(b[2]-b[0],b[3]-b[1])*.04)))),kind="Реплика" if reliable else REVIEW_KIND)
        reg._detector="bubble";reg._detected_lines=g["rows"]
        if not any(overlap(reg.box,r.box)>.35 for r in out):
            out.append(reg);used_raw.update(r_ids);used_ctd.update(c_ids)
    # Free text can be captions or SFX. Keep explicit hypotheses in queue, not
    # as ordinary replaceable text. Avoid duplicates against each bubble.
    def review(b,source=""):
        if area(b)<40 or blocked(b) or any(overlap(b,r.box)>.45 for r in out):return
        # Model-only guesses spanning a complete blank tile, page margin or
        # artwork panel are not actionable text candidates.
        if not source and b[2]-b[0]>.84*w and b[3]-b[1]>.40*w:return
        crop=im.crop(b);crop.thumbnail((180,180),Image.Resampling.BILINEAR)
        pixels=np.asarray(crop,dtype=np.int16)
        if pixels.size==0 or np.max(np.ptp(pixels,axis=(0,1)))<18:return
        r=Region(pad(b,w,h,4),kind=REVIEW_KIND,source_text=source);r._detector="bubble";out.append(r)
    for row in layout:
        if row["kind"]=="text_free" or (row["kind"]=="text_bubble" and not any(overlap(row["box"],r.box)>.42 for r in out)):
            review(row["box"])
    for j,b in enumerate(ctd):
        if j in used_ctd:continue
        corroborated=[(k,q,score,txt) for k,(q,score,txt) in enumerate(raw) if k not in used_raw and overlap(b,q)>.52 and not blocked(q)]
        if corroborated:
            # One independent CTD block can group aligned OCR fragments. Keep
            # this as review-only outside a verified balloon.
            box=union([b]+[q for _,q,_,_ in corroborated])
            review(box);used_raw.update(k for k,_,_,_ in corroborated)
        else:
            review(b)
    for j,(b,score,txt) in enumerate(raw):
        if j in used_raw or score<.60:continue
        review(b,txt)
    # Dark connected speech shapes occasionally produce competing partial
    # bubbles (headline + body). Avoid silently choosing separate ordinary
    # translatable regions: keep both boxes, but flag the ambiguous association.
    # This is deliberately not a merge, which could swallow different dialogue.
    for i,r in enumerate(out):
        if r.kind!="Реплика":continue
        for q in out[i+1:]:
            if q.kind not in ("Реплика",REVIEW_KIND):continue
            if _ambiguous_dark_pair(im,r.box,q.box):
                r.kind=REVIEW_KIND;q.kind=REVIEW_KIND
                r._detection_warning=q._detection_warning="Смежные фрагменты на одном тёмном фоне: проверьте границы целой реплики."
    return reading_order(im,out+list(banners))

def _ambiguous_dark_pair(im,a,b):
    if overlap(a,b)>.25:return False
    span=max(0,min(a[2],b[2])-max(a[0],b[0]))
    gap=max(0,max(a[1],b[1])-min(a[3],b[3]))
    if span<.45*min(a[2]-a[0],b[2]-b[0]) or gap>max(12,.65*min(a[3]-a[1],b[3]-b[1])):return False
    bounds=pad(union([a,b]),*im.size,6);crop=im.crop(bounds)
    scale=min(1.,420/max(crop.size));rgb=np.asarray(crop.resize((max(1,round(crop.width*scale)),max(1,round(crop.height*scale))),Image.Resampling.BILINEAR),dtype=np.uint8)
    dark=rgb.max(2)<72
    _,lab,_,_=_labels(dark)
    ids=[]
    for box in (a,b):
        x=max(0,round((box[0]-bounds[0])*scale));y=max(0,round((box[1]-bounds[1])*scale));z=min(rgb.shape[1],round((box[2]-bounds[0])*scale));d=min(rgb.shape[0],round((box[3]-bounds[1])*scale))
        sub=lab[y:d,x:z]
        if not sub.size:return False
        count=np.bincount(sub.ravel());count[0]=0
        k=int(count.argmax())
        if not k or count[k]<.40*sub.size:return False
        ids.append(k)
    return ids[0]==ids[1]

def detect_dialogue(im,raw,ctd,layout,banners=()):
    return group_dialogue(im,raw,ctd,layout,banners)


def reading_order(im,regions,rtl=False):
    """For colour comics, group regions by visible artwork panels. Within each
    panel, vertical reading order is stable. No language is guessed from noisy OCR."""
    import cv2
    regions=list(regions)
    if len(regions)<2:return regions
    w,h=im.size
    scale=min(1.,1000/max(1,w),2000/max(1,h))
    a=np.asarray(im.resize((max(1,round(w*scale)),max(1,round(h*scale))),Image.Resampling.BILINEAR),dtype=np.uint8)
    color=(a.max(2).astype(np.int16)-a.min(2))>24
    panels=[]
    if color.mean()>.08:
        white=(a.min(2)>226)&((a.max(2).astype(np.int16)-a.min(2))<30)
        nonwhite=cv2.morphologyEx((~white).astype(np.uint8),cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
        _,_,st,_=_labels(nonwhite>0)
        for x,y,bw,bh,n in st[1:]:
            if bw<max(55,a.shape[1]*.12) or bh<50 or n<max(1100,a.shape[0]*a.shape[1]*.008) or n/(bw*bh)<.42:continue
            if bw>a.shape[1]*.98 and bh>a.shape[0]*.98:continue
            if color[y:y+bh,x:x+bw].mean()<.12:continue
            panels.append(clip((x/scale,y/scale,(x+bw)/scale,(y+bh)/scale),w,h))
    def rows(boxes):
        groups=[]
        for i in sorted(range(len(boxes)),key=lambda i:(boxes[i][1],boxes[i][0])):
            b=boxes[i];chosen=None
            for row in groups:
                q=boxes[row[0]];vertical=max(0,min(q[3],b[3])-max(q[1],b[1]))/max(1,min(q[3]-q[1],b[3]-b[1]))
                if vertical>.50:chosen=row;break
            if chosen is None:groups.append([i])
            else:chosen.append(i)
        return [i for row in groups for i in sorted(row,key=lambda i:(-boxes[i][0] if rtl else boxes[i][0]))]
    if not panels:return [regions[i] for i in rows([r.box for r in regions])]
    groups={i:[] for i in range(len(panels))};unassigned=[]
    for r in regions:
        i=_assign(r.box,panels)
        if i is None:unassigned.append(r)
        else:groups[i].append(r)
    result=[]
    for i in rows(panels):
        rs=groups[i]
        result.extend(rs[j] for j in rows([r.box for r in rs]))
    # Unassigned margin captions are inserted in deterministic original order.
    # Do not silently drop regions during sorting.
    for r in sorted(unassigned,key=lambda r:(r.box[1],r.box[0])):
        idx=next((i for i,q in enumerate(result) if q.box[1]>r.box[1]),len(result))
        result.insert(idx,r)
    return result
