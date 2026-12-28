"""CTD + paired transverse glyph profiles; CPU, local model, review-only. No erasing.
Input RGB uint8, aligned before/after, HxW masks, xyxy end-exclusive. See REPORT.md.
"""
from pathlib import Path
import hashlib, os, sys
import numpy as np

MODEL_SHA='1a86ace74961413cbd650002e7bb4dcec4980ffa21b2f19b86933372071d718f'
PARAMS=dict(ctd_seg=.30, ctd_max_extent=400, ctd_upscale=2., context=30, radii=(2,3,5,8,12,18,24),
            src_min=24., src_flank_fraction=.55, src_flank_slack=5., residual_min=2.7,
            residual_max=98., fraction_max=.74, fit_r2=.72, center_err=.44, base_change_min=7,
            min_support_fraction=.40, min_consensus_fraction=.33, min_centers=20,
            min_grid_cells=3, orientation_cos=.67, ctd_threads=2)
dirs=((1,0),(0,1),(1,1),(1,-1),(2,1),(1,2),(2,-1),(1,-2))
_S=None
_CV=None
# 0.1.0 packaging change: explicit, installed model store only.
# The computational kernel below is from the frozen diagnostic-only B.
_ROOT=None
def configure_models(root):
    global _ROOT
    _ROOT=Path(root).resolve(strict=True)
    for name,digest in [('comictextdetector.pt.onnx',MODEL_SHA),('comic-text-mask.onnx',CTM_SHA)]:
        path=_ROOT/name
        if not path.is_file():raise FileNotFoundError(name)
        with path.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=digest:raise ValueError('model_hash_mismatch: '+name)
def _bootstrap():
    global _CV
    if _CV is None:import cv2;_CV=cv2
    return _CV
def _session():
    global _S
    if _S is not None:return _S
    if _ROOT is None:raise ValueError('missing_explicit_model_store')
    import onnxruntime as ort
    model=_ROOT/'comictextdetector.pt.onnx'
    so=ort.SessionOptions();so.intra_op_num_threads=PARAMS['ctd_threads'];so.inter_op_num_threads=1
    so.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL;so.add_session_config_entry('session.intra_op.allow_spinning','0')
    so.add_session_config_entry('session.inter_op.allow_spinning','0')
    obj=ort.InferenceSession(str(model),so,providers=['CPUExecutionProvider'])
    if obj.get_providers()!=['CPUExecutionProvider']:raise RuntimeError('unexpected execution provider')
    _S=obj
    return _S

def _sem(s):
    """Fixed framing avoids blowing a single letter up to 1024px. RGB inference, original only."""
    cv=_bootstrap();h,w=s.shape[:2];sc=min(PARAMS['ctd_upscale'],PARAMS['ctd_max_extent']/max(h,w))
    nw,nh=max(1,round(w*sc)),max(1,round(h*sc));cx,cy=(1024-nw)//2,(1024-nh)//2
    # Constant color from border helps avoid an artificial black rectangle around white text crops.
    ed=np.concatenate((s[0],s[-1],s[:,0],s[:,-1]),axis=0);canvas=np.empty((1024,1024,3),np.uint8)
    canvas[:]=np.median(ed,axis=0).astype(np.uint8);canvas[cy:cy+nh,cx:cx+nw]=cv.resize(s,(nw,nh),interpolation=cv.INTER_AREA if sc<1 else cv.INTER_LINEAR)
    x=np.ascontiguousarray(canvas.transpose(2,0,1)[None],np.float32)/255
    seg,line=_session().run(['seg','det'],{'images':x})
    return np.stack([cv.resize(a,(w,h),interpolation=cv.INTER_LINEAR) for a in (seg[0,0,cy:cy+nh,cx:cx+nw],line[0,0,cy:cy+nh,cx:cx+nw])]).astype('f')

def _meta(reason,**kw):
    return dict(review_only=True,uncertain=True,auto_apply=False,auto_erase=False,reason=reason,model='CTD/registered-transverse-v3',**kw)

def _prepare(source, first, support, box, protect, permitted):
    s=np.asarray(source);f=np.asarray(first);u=np.asarray(support);p=np.asarray(protect)
    if s.dtype!=np.uint8 or f.dtype!=np.uint8 or s.ndim!=3 or s.shape[2:]!=(3,) or f.shape!=s.shape or u.shape!=s.shape[:2] or p.shape!=u.shape:raise ValueError('aligned RGB uint8 and HxW masks required')
    h,w=u.shape;out=np.zeros((h,w),bool)
    if not bool(permitted):return out,None,'region_not_permitted'
    if len(box)!=4 or any(not isinstance(i,(int,np.integer)) for i in box):raise ValueError('integer xyxy box required')
    x,y,e,t=map(int,box)
    if not(0<=x<e<=w and 0<=y<t<=h):return out,None,'empty_or_out_of_bounds_box'
    if (e-x)*(t-y)>1_500_000 or max(e-x,t-y)>4096:return out,None,'oversized_ROI_requires_tiles'
    k=PARAMS['context'];l,b,r,d=max(0,x-k),max(0,y-k),min(w,e+k),min(h,t+k)
    region=np.s_[b:d,l:r];allow=np.zeros((d-b,r-l),bool);inside=np.s_[y-b:t-b,x-l:e-l]
    allow[inside]=u[y:t,x:e].astype(bool)&~p[y:t,x:e].astype(bool)
    sc=s[region];fc=f[region];allow &= np.max(np.abs(sc.astype('i2')-fc),axis=2)>=PARAMS['base_change_min']
    if allow.sum()<PARAMS['min_centers']:return out,None,'insufficient_changed_permitted_support'
    return out,(region,sc,fc,allow),'ok'

def _evidence(s,f,allow,sem):
    """Source selects ridge direction/width WITHOUT first. Seven aligned cross-section samples
    fit a free RGB vector at the SAME positions in first, including opposite-polarity afterimages.
    A linear endpoint ramp is subtracted before fitting. No source-color projection onto first.
    """
    prob,line=sem;ys,xs=np.where(allow&(prob>=PARAMS['ctd_seg']));N=xs.size;h,w=allow.shape
    if not N:return None
    s0=s[ys,xs].astype('f');best=np.full(N,-1.,'f');DX=np.zeros(N,'i2');DY=np.zeros_like(DX)
    # Choose the highest balanced-contrast ORIGINAL bracket. The constant contrasts prevent
    # photometric floor noise being promoted by a large CTD segmentation score.
    for r in PARAMS['radii']:
        used=set()
        for ax,ay in dirs:
            n=(ax*ax+ay*ay)**.5;dx,dy=round(ax*r/n),round(ay*r/n)
            if (dx,dy) in used:continue
            used.add((dx,dy))
            valid=(xs>=abs(dx))&(xs<w-abs(dx))&(ys>=abs(dy))&(ys<h-abs(dy))
            a=np.flatnonzero(valid)
            if not len(a):continue
            x,y=xs[a],ys[a]
            lm=s[y-dy,x-dx].astype('f');rm=s[y+dy,x+dx].astype('f')
            D=np.max(np.abs(s0[a]-.5*(lm+rm)),axis=1);B=np.max(np.abs(lm-rm),axis=1)
            sep=D/(D+24.)/(1.+r/48.)/(1.+B/(D*.7+2.))
            sep*=1.-.12*np.minimum(prob[y-dy,x-dx],prob[y+dy,x+dx])
            ok=(D>=PARAMS['src_min'])&(B<=D*PARAMS['src_flank_fraction']+PARAMS['src_flank_slack'])&(sep>best[a])
            a=a[ok];best[a]=sep[ok];DX[a]=dx;DY[a]=dy
    keep=best>0.
    if not keep.any():return None
    x,y=xs[keep],ys[keep];dx,dy=DX[keep],DY[keep]
    s0=s0[keep];lm=s[y-dy,x-dx].astype('f');rm=s[y+dy,x+dx].astype('f');lc=f[y-dy,x-dx].astype('f');rc=f[y+dy,x+dx].astype('f')
    srcvec=s0-.5*(lm+rm);power=(srcvec**2).sum(1).clip(1);ss=np.zeros(len(y),'f');sf=np.zeros_like(srcvec);ff=np.zeros(len(y),'f');template=[]
    for pos in (-.75,-.5,-.25,0.,.25,.5,.75):
        ux=x+np.rint(dx*pos).astype('i2');uy=y+np.rint(dy*pos).astype('i2')
        left=(1-pos)*.5;right=1.-left
        a=((s[uy,ux].astype('f')-lm*left-rm*right)*srcvec).sum(1)/power
        b=f[uy,ux].astype('f')-lc*left-rc*right
        template.append(a);ss+=a*a;sf+=b*a[:,None];ff+=(b*b).sum(1)
    beta=sf/ss.clip(.001)[:,None];r2=np.clip((sf*sf).sum(1)/(ss.clip(.001)*ff.clip(.001)),0.,1.)
    mag=np.max(np.abs(beta),1);start=np.max(np.abs(srcvec),1)
    mid=f[y,x].astype('f')-.5*(lc+rc);error=np.max(np.abs(mid-beta),axis=1)
    # Prefer stable background flanks. Exact affine ramps inside the bracket are tolerated.
    flank=np.max(np.abs(rc-lc),axis=1)
    good=(mag>=PARAMS['residual_min'])&(mag<=PARAMS['residual_max'])&(mag<=PARAMS['fraction_max']*start)&(r2>=PARAMS['fit_r2'])&(error<=PARAMS['center_err']*mag+1.1)&(flank<=.62*mag+4.)
    bg,disp,count=_source_donors(s,f,sem,x,y,.5*(lm+rm),start)
    return dict(x=x,y=y,dx=dx,dy=dy,beta=beta,mag=mag,r2=r2,good=good,line=line[y,x],prob=prob[y,x],v=f[y,x].astype('f')-bg,bg=bg,donor_mad=disp,donors=count,contrast=start,first=f,source=s,templ=np.stack(template,axis=1))

def _mark(allow,ev,mode='full'):
    m=np.zeros(allow.shape,bool)
    if ev is None:return m,_meta('no_source_stroke_supported_by_CTD')
    x=ev['x'];y=ev['y'];g=ev['good'];n=len(x);k=int(g.sum());base=dict(source_brackets=n,profile_pass=k)
    if mode=='ctd_bracket':
        m[y,x]=True;return m,_meta('ablation_source_bracket_only',**base)
    if mode=='profile':
        m[y[g],x[g]]=True;return m,_meta('ablation_no_group_gate',**base)
    if k<PARAMS['min_centers'] or k<max(1,n)*PARAMS['min_support_fraction']:return m,_meta('not_enough_matched_source_profiles',**base)
    # Vote over coherent color DIRECTIONS in first only; no requirement that the faint mark
    # share the hue or direction of the original. Opposite-polarity afterimages are possible.
    beta=ev['beta'];unit=beta/(np.linalg.norm(beta,axis=1).clip(1e-3)[:,None])
    axis=np.median(unit[g],axis=0);norm=float(np.linalg.norm(axis))
    if norm<.3:return m,_meta('mixed_residual_directions',**base)
    align=unit@(axis/norm);match=g&(align>=PARAMS['orientation_cos']);hits=int(match.sum())
    # Spatially dispersed anchors, not one speck crossing one source stroke. At least
    # three occupied cells each with >=3 strong aligned accepted centers; CTD line support.
    cell=max(4,min(14,int(np.median(np.maximum(np.abs(ev['dx']),np.abs(ev['dy'])))*2)))
    xx=x[match]//cell;yy=y[match]//cell;cols=(allow.shape[1]+cell-1)//cell
    cells=int((np.bincount(yy*cols+xx,minlength=1)>=3).sum())
    base.update(aligned=hits,coherent_cells=cells,grid=cell,ctd_line_fraction=round(float((ev['line'][match]>.22).mean()),4) if hits else 0.)
    if hits<PARAMS['min_centers'] or hits<n*PARAMS['min_consensus_fraction'] or cells<PARAMS['min_grid_cells']:return m,_meta('insufficient_spatially_repeated_evidence',**base)
    if base['ctd_line_fraction']<.18:return m,_meta('CTD_line_branch_does_not_confirm',**base)
    m[y[match],x[match]]=True
    return m,_meta('review_matched_original_glyph_cross_sections',**base)


def _source_donors(s,f,sem,x,y,bg0,contrast):
    """Sample paper from SOURCE colour-compatible offsets, never infer donors from clean labels.
    Different radii/orientations and weak CTD foreground penalty; robust medians on first.
    """
    h,w=s.shape[:2];P=sem[0];offsets=set()
    for r in (2,3,5,8,12,18,24):
        for ax,ay in dirs:
            n=(ax*ax+ay*ay)**.5;dx,dy=round(ax*r/n),round(ay*r/n);offsets.update(((dx,dy),(-dx,-dy)))
    offsets=sorted(offsets,key=lambda d:(d[0]*d[0]+d[1]*d[1],d));ox,oy=np.asarray(offsets,dtype='i2').T
    dist=np.hypot(ox.astype('f'),oy.astype('f'));N=len(x);bg=np.zeros((N,3),'f');disp=np.zeros(N,'f');count=np.zeros(N,'i2')
    for beg in range(0,N,1500):
        sl=slice(beg,min(N,beg+1500));xx=x[sl,None]+ox;yy=y[sl,None]+oy;ok=(xx>=0)&(xx<w)&(yy>=0)&(yy<h);xx=np.clip(xx,0,w-1);yy=np.clip(yy,0,h-1)
        cs=np.max(np.abs(s[yy,xx].astype('f')-bg0[sl,None,:]),axis=2)
        ok&=cs<=np.maximum(14.,.23*contrast[sl,None])
        cost=dist[None,:]+5.*P[yy,xx]+.08*cs
        cost[~ok]=1e5;take=np.argsort(cost,axis=1,kind='stable')[:,:13];ids=np.arange(xx.shape[0])[:,None]
        valid=ok[ids,take];num=valid.sum(1);count[sl]=num
        # Median ignores invalid samples by sorting to the end; no all-NaN warnings.
        pix=f[yy[ids,take],xx[ids,take]].astype('f');pix[~valid]=np.inf;vals=np.sort(pix,axis=1);idx=np.arange(len(num))
        lo=np.maximum(0,(num-1)//2);hi=num//2;B=.5*(vals[idx,lo]+vals[idx,hi]);B[num==0]=0;bg[sl]=B
        delta=np.max(np.abs(pix-B[:,None,:]),2);delta.sort(axis=1);mad=.5*(delta[idx,lo]+delta[idx,hi]);mad[num==0]=1e5;disp[sl]=mad
    return bg,disp,count

def _trimmean(v):
    if len(v)<10:return float(np.mean(v))
    lo,hi=np.percentile(v,[10,90]);return float(np.clip(v,lo,hi).mean())


_CTM=None
CTM_SHA='39bc654215441407f2df02177af0143c176af338770ae0da6cd9fad3197dc853'
def _ctm(s):
    """Second original-only source segmentation, queried only when both CTD heads are weak."""
    global _CTM
    cv=_bootstrap();_session();import onnxruntime as ort
    if _CTM is None:
        q=_ROOT/'comic-text-mask.onnx'
        opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
        opts.add_session_config_entry('session.intra_op.allow_spinning','0');opts.add_session_config_entry('session.inter_op.allow_spinning','0');opts.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
        S=ort.InferenceSession(str(q),opts,providers=['CPUExecutionProvider'])
        if S.get_providers()!=['CPUExecutionProvider']:raise RuntimeError('unexpected CTM providers')
        _CTM=S
    h,w=s.shape[:2];sc=384/max(h,w);ww,hh=max(1,round(w*sc)),max(1,round(h*sc));a=np.zeros((384,384,3),np.uint8)
    a[:hh,:ww]=cv.resize(s,(ww,hh),interpolation=cv.INTER_LINEAR)
    v=_CTM.run(None,{'image':np.ascontiguousarray(a.transpose(2,0,1)[None])})[0][0,0]
    return cv.resize(v[:hh,:ww].astype('f'),(w,h),interpolation=cv.INTER_LINEAR)

def _translated(ev,sx,sy):
    # Translate the ENTIRE transverse stencil: center plus its two background flanks
    # and seven inner samples. This is the matched local-background negative control.
    f=ev['first'];h,w=f.shape[:2];dx,dy=ev['dx'],ev['dy'];x=ev['x']+sx;y=ev['y']+sy
    valid=(x>=abs(dx))&(x<w-abs(dx))&(y>=abs(dy))&(y<h-abs(dy));a=np.flatnonzero(valid)
    x=x[a];y=y[a];dx=dx[a];dy=dy[a];fl=f[y-dy,x-dx].astype('f');fr=f[y+dy,x+dx].astype('f')
    T=ev['templ'][a];sf=np.zeros_like(fl);ff=np.zeros(len(a),'f');ss=(T*T).sum(1).clip(.001)
    for k,pos in enumerate((-.75,-.5,-.25,0.,.25,.5,.75)):
        X=x+np.rint(dx*pos).astype('i2');Y=y+np.rint(dy*pos).astype('i2')
        z=f[Y,X].astype('f')-fl*((1-pos)*.5)-fr*((1+pos)*.5)
        sf+=z*T[:,k,None];ff+=(z*z).sum(1)
    beta=sf/ss[:,None];r2=np.clip((sf*sf).sum(1)/(ss*ff.clip(.001)),0.,1.);mag=np.max(np.abs(beta),1)
    err=np.max(np.abs(f[y,x].astype('f')-.5*(fl+fr)-beta),1);flank=np.max(np.abs(fl-fr),1)
    good=(mag>=PARAMS['residual_min'])&(mag<=PARAMS['residual_max'])&(mag<=PARAMS['fraction_max']*ev['contrast'][a])&(r2>=PARAMS['fit_r2'])&(err<=PARAMS['center_err']*mag+1.1)&(flank<=.62*mag+4.)
    return a,beta,good

def _profile_competition(ev,ok,seed,un,fold,shifts,absolute_axis):
    # All source brackets, never select test locations using first. Split direction fit
    # and measurement between spatial cells. Clip influences in RGB code-value units.
    axes=[];real=[];nullstats=[[],[]]
    for j in (0,1):
        uu=np.median(un[seed&(fold==j)],axis=0);uu/=np.linalg.norm(uu).clip(.001);axes.append(uu)
        real.append(np.clip(ev['beta']@uu,0,32)*ev['good'])
    for sx,sy in shifts:
        a,b,g=_translated(ev,sx,sy)
        for j in (0,1):
            ids=ok[a]&(fold[a]!=j)
            if ids.sum()<max(8,int(.32*((fold!=j)&ok).sum())):continue
            noise=np.clip(b[ids]@axes[j],0,32)*g[ids]
            observed=real[j][a[ids]]
            nullstats[j].append((float(np.mean(observed-noise)),float(np.mean(noise))))
    out=[]
    for z in nullstats:
        if len(z)<4:return False,[]
        a=np.asarray(z);gain=float(np.median(a[:,0]));nullb=float(np.median(a[:,1]));vote=float((a[:,0]>.25).mean());out.append([round(gain,3),round(nullb,3),round(vote,3)])
    passed=all(g>max(.80,.40*b) and v>=.65 for g,b,v in out)
    return passed,out

def _register(allow,ev,mode):
    if mode in ('ctd_bracket','profile','v1'):return _mark(allow,ev,'full' if mode=='v1' else mode)
    m=np.zeros(allow.shape,bool)
    if ev is None:return m,_meta('no_source_stroke_supported_by_CTD')
    x=ev['x'];y=ev['y'];beta=ev['beta'];v=ev['v'];N=len(x)
    vmag=np.max(np.abs(v),axis=1);mad=ev['donor_mad'];src=ev['contrast']
    ok=ev['donors']>=4
    local=(ok&(vmag>=np.maximum(3.1,1.8*mad+1.5))&(vmag<=105.)&(vmag<=.81*src)&(mad<=np.maximum(5.,.40*vmag)))
    aligned_dot=(v*beta).sum(1)/np.maximum(.001,np.linalg.norm(v,axis=1)*np.linalg.norm(beta,axis=1))
    seed=ev['good']&local&(aligned_dot>=.62)
    nseed=int(seed.sum());base=dict(source_brackets=N,profile_pass=int(ev['good'].sum()),sourceguided_donors=int(ok.sum()),registered_seed=nseed)
    if nseed<10:return m,_meta('too_few_independent_profile_seeds',**base)
    un=v/np.linalg.norm(v,axis=1).clip(1e-3)[:,None];stride=int(np.clip(np.rint(np.median(np.maximum(np.abs(ev['dx']),np.abs(ev['dy'])))),2,10))
    grid=int(np.clip(2*stride,5,14));fold=(x//grid+y//grid)%2
    absolute_axis=np.median(un[seed],axis=0);na=float(np.linalg.norm(absolute_axis))
    if na<.30:return m,_meta('inconsistent_seed_direction',**base)
    absolute_axis/=na
    mask=local&(un@absolute_axis>=.62)
    if mode=='unregistered':
        m[y[mask],x[mask]]=True;return m,_meta('ablation_without_spatial_registration',**base)
    # Spatially separated train/test partitions. Fit residual direction on one set of grid
    # tiles only; evaluate ZERO-vs-shifted original-shape placement on the other, reverse.
    # Votes use source eligibility and donor availability only, never positivity in first.
    R=max(3,round(1.7*stride));d=round(R/2**.5)
    shifts=((R,0),(-R,0),(0,R),(0,-R),(d,d),(-d,-d),(d,-d),(-d,d))
    yy,xx=np.where(allow);l,r=int(xx.min()),int(xx.max());t,b=int(yy.min()),int(yy.max())
    first=ev['first'];bg=ev['bg'];scores=[]
    for a in (0,1):
        train=seed&(fold==a);test=ok&(fold!=a)
        if train.sum()<4 or test.sum()<12:return m,_meta('insufficient_crossfit_geometry',**base)
        u=np.median(un[train],axis=0);norm=float(np.linalg.norm(u))
        if norm<.3 or float(u@absolute_axis/norm)<.72:return m,_meta('independent_halves_disagree',**base)
        u/=norm;real=np.clip(v@u,-38.,38.);zz=[]
        for sx,sy in shifts:
            X=x+sx;Y=y+sy;valid=test&(X>=l)&(X<=r)&(Y>=t)&(Y<=b)
            if valid.sum()<max(8,int(.32*test.sum())):continue
            null=np.clip((first[Y[valid],X[valid]].astype('f')-bg[valid])@u,-38.,38.)
            zz.append(_trimmean(real[valid]-null))
        if len(zz)<4:return m,_meta('too_few_valid_matched_shifts',**base)
        scores.append((float(np.median(zz)),float(np.mean(np.asarray(zz)>1.0))))
    base.update(fold_registration_gain=[round(g,3) for g,h in scores],fold_positive_shift_votes=[round(h,3) for g,h in scores],offset_px=R)
    if any(g<2.1 or h<.50 for g,h in scores):
        if mode=='v2' or nseed<max(16,.10*N):return m,_meta('zero_shift_not_distinct_from_displaced_glyph',**base)
        verified,comparison=_profile_competition(ev,ok,seed,un,fold,shifts,absolute_axis);base['complete_stencil_null']=comparison
        if not verified:return m,_meta('complete_stencil_controls_not_separated',**base)
    else:base['complete_stencil_null']='not_needed'
    hits=int(mask.sum());cols=(allow.shape[1]+grid-1)//grid;cells=int((np.bincount((y[mask]//grid)*cols+x[mask]//grid,minlength=1)>=3).sum())
    base.update(aligned=hits,coherent_cells=cells,grid=grid)
    if hits<12 or hits<N*.11 or cells<3:return m,_meta('insufficient_registered_mask_extent',**base)
    if np.mean(ev['line'][mask]>.22)<.10 and np.median(ev['prob'][mask])<.70:
        if mode=='v2':return m,_meta('both_CTD_heads_weak',**base)
        try:ctm=_ctm(ev['source'])
        except (OSError,ValueError,RuntimeError,ImportError) as exc:return m,_meta('weak_CTD_and_second_model_unavailable',**base)
        base['independent_CTM_fraction']=round(float((ctm[y[mask],x[mask]]>.5).mean()),4)
        if base['independent_CTM_fraction']<.45:return m,_meta('weak_CTD_not_confirmed_by_CTM',**base)
    m[y[mask],x[mask]]=True
    if mode!='v2':
        # Bounded geodesic completion can use a second observed residual witness, NOT
        # bare dilation. A real, aligned first-image transverse profile or a stable
        # source-conditioned local contrast is required for every added source pixel.
        ub=beta/(np.linalg.norm(beta,axis=1).clip(.001)[:,None]);weak=ok&(vmag>=3.)&(vmag<=105.)&(vmag<=.81*src)&((un@absolute_axis)>=.46)
        witness=(ev['good']&((ub@absolute_axis)>=.57))|(weak&(mad<=np.maximum(8.,.65*vmag)))
        low=np.zeros_like(m);low[y[witness],x[witness]]=True;low|=m
        cv=_bootstrap();ker=cv.getStructuringElement(cv.MORPH_CROSS,(3,3))
        before_n=int(m.sum())
        for _ in range(2):m=(cv.dilate(m.astype('u1'),ker)>0)&low
        base['geodesic_observed_added']=int(m.sum())-before_n
    return m,_meta('review_source_registered_glyph',**base)


def detect_ghost(source,first,support,box,protect,*,permitted=True):
    out,data,why=_prepare(source,first,support,box,protect,permitted)
    if data is None:return out,_meta(why)
    region,s,f,allow=data
    try:sem=_sem(s)
    except (OSError,ValueError,RuntimeError,ImportError) as exc:return out,_meta('source_model_unavailable',detail=type(exc).__name__+': '+str(exc)[:130])
    ev=_evidence(s,f,allow,sem);marks,md=_register(allow,ev,'full');out[region]=marks
    return out,md
