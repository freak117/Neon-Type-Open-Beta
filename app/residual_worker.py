"""Non-interactive, isolated CPU process for the review mask. No image modification or networking."""
from pathlib import Path
import json,sys,os
import numpy as np

def analyze(source,first,support,protect,box,model_dir):
    import residual_profile as B
    B.configure_models(model_dir)
    from residual_adapter import detect_ghost
    mask,md=detect_ghost(source,first,support,box,protect,permitted=True)
    mask=np.asarray(mask)
    if mask.dtype!=np.bool_ or mask.shape!=support.shape or not md.get('review_only') or md.get('auto_erase') is not False or md.get('role_proof') is not False:
        raise ValueError('invalid_advisory_output')
    if md.get('reason') in ('source_model_unavailable','weak_CTD_and_second_model_unavailable','oversized_ROI_requires_tiles','empty_or_out_of_bounds_box'):
        raise RuntimeError('detector_unavailable')
    allow=np.zeros_like(mask);x,y,r,d=box
    if not (0<=x<r<=mask.shape[1] and 0<=y<d<=mask.shape[0]):raise ValueError('invalid_box')
    allow[y:d,x:r]=support[y:d,x:r].astype(bool)&~protect[y:d,x:r].astype(bool)
    if np.any(mask&~allow):raise ValueError('out_of_bounds_mask')
    return mask,md

def main_worker(args):
    if len(args)!=2:return 2
    work,models=map(Path,args)
    try:
        # Fixed file names in the private job directory. The caller never passes user project paths here.
        with np.load(work/'inputs.npz',allow_pickle=False) as z:
            src,first,su,pr,box=(z['source'],z['first'],z['support'],z['protect'],z['box'])
        if src.ndim!=3 or src.shape[2]!=3 or src.shape[:2]!=su.shape or src.shape!=first.shape or src.shape[0]*src.shape[1]>750000 or pr.shape!=su.shape or box.shape!=(4,) or box.dtype.kind not in 'iu':
            raise ValueError('invalid_input')
        mask,md=analyze(src,first,su,pr,box.tolist(),models)
        with (work/'marks.npy').open('xb') as f:np.save(f,mask,allow_pickle=False)
        (work/'result.json').write_text(json.dumps({'status':'ok','count':int(mask.sum()),'reason':str(md.get('reason',''))[:100]}),'utf8')
        return 0
    except Exception as exc:
        # Do not expose local data, file paths or text in project logs.
        code=('model_hash' if 'model_hash_mismatch' in str(exc) else
              'model_missing' if isinstance(exc,FileNotFoundError) else 'unavailable')
        try:(work/'result.json').write_text(json.dumps({'status':'error','reason':code}),'utf8')
        except OSError:pass
        return 2
if __name__=='__main__':raise SystemExit(main_worker(sys.argv[1:]))
