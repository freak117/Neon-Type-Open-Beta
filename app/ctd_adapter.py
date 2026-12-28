"""CTD ONNX inference using the published detector/segmentation outputs."""
import numpy as np
import cv2
from model_manager import model_path,require_model,file_identity
from PIL import Image
_SESSION=None
_SESSION_KEY=None


def _session():
    global _SESSION,_SESSION_KEY
    model=require_model('ctd');key=file_identity(model)
    if _SESSION is None or _SESSION_KEY!=key:
        _SESSION=None;_SESSION_KEY=None
        import onnxruntime as ort
        opts=ort.SessionOptions();opts.intra_op_num_threads=4;opts.inter_op_num_threads=1
        _SESSION=ort.InferenceSession(str(model),sess_options=opts,providers=['CPUExecutionProvider']);_SESSION_KEY=key
    return _SESSION

def _infer(im):
    a=np.asarray(im.convert('RGB'));h,w=a.shape[:2]
    s=min(1024/w,1024/h)
    nw,nh=max(1,round(w*s)),max(1,round(h*s))
    canvas=np.full((1024,1024,3),114,np.uint8)
    canvas[:nh,:nw]=cv2.resize(a,(nw,nh),interpolation=cv2.INTER_LINEAR)
    x=np.ascontiguousarray(canvas.transpose(2,0,1)[None],dtype=np.float32)/255
    # CTD exported OpenCV path expects RGB image channels.
    blk,seg,det=_session().run(['blk','seg','det'],{'images':x})
    mask=cv2.resize(seg[0,0,:nh,:nw],(w,h),interpolation=cv2.INTER_LINEAR)
    rows=blk[0]; conf=rows[:,4]*rows[:,5:].max(axis=1)
    boxes=[];scores=[]
    for row,c in zip(rows[conf>.4],conf[conf>.4]):
        cx,cy,bw,bh=row[:4]
        x1,y1=max(0,round((cx-bw/2)/s)),max(0,round((cy-bh/2)/s))
        x2,y2=min(w,round((cx+bw/2)/s)),min(h,round((cy+bh/2)/s))
        if x2-x1>=12 and y2-y1>=8:
            boxes.append([x1,y1,x2-x1,y2-y1]);scores.append(float(c))
    ids=cv2.dnn.NMSBoxes(boxes,scores,.4,.35) if boxes else []
    result=[]
    for i in np.array(ids).reshape(-1).astype(int):
        x,y,bw,bh=boxes[i]; result.append([x,y,x+bw,y+bh])
    # The line-map head can find lettering even if the block head is uncertain.
    line=cv2.resize(det[0,0,:nh,:nw],(w,h),interpolation=cv2.INTER_LINEAR)
    binary=(line>.35).astype(np.uint8)*255
    n,labels,stats,_=cv2.connectedComponentsWithStats(binary,8)
    for x,y,bw,bh,area in stats[1:]:
        if bw<12 or bh<8 or area<32:continue
        b=[int(x),int(y),int(x+bw),int(y+bh)]
        if any(max(0,min(b[2],q[2])-max(b[0],q[0]))*max(0,min(b[3],q[3])-max(b[1],q[1]))>.5*bw*bh for q in result):continue
        result.append(b)
    if not result and np.mean(mask>.30)>.005:
        # Group connected glyphs using a horizontal morphological closure.
        glyphs=(mask>.30).astype(np.uint8)*255
        scale=max(3,min(24,w//30))
        merged=cv2.dilate(glyphs,cv2.getStructuringElement(cv2.MORPH_RECT,(scale,3)))
        n,labels,stats,_=cv2.connectedComponentsWithStats(merged,8)
        for x,y,bw,bh,area in stats[1:]:
            if bw>=12 and bh>=8 and area>=32:result.append([int(x),int(y),int(x+bw),int(y+bh)])
    return result,(mask>.30).astype(np.uint8)*255

def glyph_mask(im):
    # A small crop is letterboxed with context so that pixels are not stretched.
    _, seg=_infer(im)
    seg=cv2.dilate(seg,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(3,3)))
    return seg

def detect_regions(im):
    # Tile very tall webtoons while keeping the text at useful resolution.
    boxes=[];step=900;tile_h=1100
    for top in range(0,im.height,step):
        bottom=min(top+tile_h,im.height)
        tile=im.crop((0,top,im.width,bottom))
        found,seg=_infer(tile)
        for x1,y1,x2,y2 in found:
            if np.mean(seg[y1:y2,x1:x2]>0)<.015:continue
            b=[max(0,x1-5),max(0,y1+top-5),min(im.width,x2+5),min(im.height,y2+top+5)]
            def overlap(a,b):
                inter=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
                return inter/max(1,min((a[2]-a[0])*(a[3]-a[1]),(b[2]-b[0])*(b[3]-b[1])))
            if not any(overlap(b,q)>.6 for q in boxes):boxes.append(b)
        if bottom==im.height:break
    return sorted(boxes,key=lambda b:(b[1],b[0]))
