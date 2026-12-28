"""Pinned RT-DETR v2 INT8 bubble/text detector. Offline CPU ONNX inference."""
from pathlib import Path
from functools import lru_cache
import numpy as np
from PIL import Image

CLASSES={0:"bubble",1:"text_bubble",2:"text_free"}
MIN_SCORE={0:.50,1:.35,2:.45}

@lru_cache(maxsize=2)
def _session(path):
    import onnxruntime as ort
    o=ort.SessionOptions();o.intra_op_num_threads=4;o.inter_op_num_threads=1
    s=ort.InferenceSession(str(path),sess_options=o,providers=["CPUExecutionProvider"])
    if [v.name for v in s.get_inputs()]!=["images","orig_target_sizes"]:
        raise RuntimeError("Неподдерживаемый формат RT-DETR")
    return s

def _area(b):return max(0,b[2]-b[0])*max(0,b[3]-b[1])
def _intersection(a,b):return max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))

def _starts(length,tile):
    if length<=tile:return [0]
    step=max(1,int(tile*.78))
    starts=list(range(0,length-tile+1,step))
    if starts[-1]!=length-tile:starts.append(length-tile)
    return starts

def detect_layout(im,path=None):
    if path is None:
        from model_manager import model_path
        path=model_path("rt-detr/detector_int8.onnx")
    path=Path(path)
    if not path.is_file():raise RuntimeError("RT-DETR не установлен. Откройте «Модели».")
    sess=_session(str(path.resolve()))
    w,h=im.size
    # Training resized each page. Tile only extreme aspect ratios, with overlap.
    tw=w if w<=h*2.0 else max(640,round(h*1.65))
    th=h if h<=w*2.0 else max(640,round(w*1.65))
    tw=min(tw,w);th=min(th,h)
    detections=[]
    for y in _starts(h,th):
        for x in _starts(w,tw):
            tile=im.crop((x,y,x+tw,y+th)).convert("RGB")
            pix=np.ascontiguousarray(np.asarray(tile.resize((640,640),Image.Resampling.BILINEAR),dtype=np.float32).transpose(2,0,1)[None]/255.)
            # Export expects width,height (verified on non-square original pages).
            labels,boxes,scores=sess.run(["labels","boxes","scores"],{"images":pix,"orig_target_sizes":np.array([[tw,th]],dtype=np.int64)})
            for label,b,score in zip(labels[0],boxes[0],scores[0]):
                label=int(label);score=float(score)
                if label not in CLASSES or score<MIN_SCORE[label] or not np.isfinite(b).all():continue
                l,t,r,d=map(float,b)
                edge=(x>0 and l<5) or (y>0 and t<5) or (x+tw<w and r>tw-5) or (y+th<h and d>th-5)
                out=[max(0,min(w,round(l+x))),max(0,min(h,round(t+y))),max(0,min(w,round(r+x))),max(0,min(h,round(d+y)))]
                if out[2]-out[0]<8 or out[3]-out[1]<7:continue
                detections.append({"kind":CLASSES[label],"score":score,"box":out,"edge":bool(edge)})
    kept=[]
    for row in sorted(detections,key=lambda r:(r["edge"],-r["score"])):
        b=row["box"];duplicate=False
        for q in kept:
            if row["kind"]!=q["kind"]:continue
            a,c=_area(b),_area(q["box"]);v=_intersection(b,q["box"])
            if v/max(1,a+c-v)>.52 or (v/max(1,min(a,c))>.86 and max(a,c)/max(1,min(a,c))<2.1):
                duplicate=True;break
        if not duplicate:kept.append(row)
    return sorted(kept,key=lambda row:(row["box"][1],row["box"][0],row["kind"]))
