"""Offline bridge for optional models; never includes heavyweight libraries in EXE."""
import os,sys,subprocess,tempfile,ctypes,json
from pathlib import Path
from PIL import Image
import numpy as np
from model_manager import worker_info

def invoke(args):
    py,worker,root,models=worker_info('ocr')
    if not py.is_file():raise RuntimeError('Среда OCR не установлена. Откройте «Модели».')
    env=os.environ.copy();env.pop('PYTHONHOME',None)
    env.pop('PYTHONPATH',None)
    if root:env['PYTHONPATH']=os.pathsep.join(str(root/p) for p in ('.aideps','.lamadeps','.ocrdeps'))
    env['NEON_MODELS_ROOT']=str(models)
    env.update(PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
    dll=getattr(sys,'_MEIPASS',None)
    if dll:
        env['PATH']=os.pathsep.join(x for x in env.get('PATH','').split(os.pathsep) if not x.casefold().startswith(str(dll).casefold()))
    if dll and os.name=='nt':ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        p=subprocess.run([str(py),str(worker),*map(str,args)],cwd=str(worker.parent),env=env,
                         stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=600,
                         creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    finally:
        if dll and os.name=='nt':ctypes.windll.kernel32.SetDllDirectoryW(str(dll))
    if p.returncode:
        msg=p.stderr.decode('utf-8','replace').strip().splitlines()
        raise RuntimeError('AI: '+(msg[-1][:500] if msg else 'worker failed'))

def restore_flux(rgb,mask):
    with tempfile.TemporaryDirectory(prefix='manga_flux_') as d:
        d=Path(d);im=d/'image.png';m=d/'mask.png';out=d/'out.png'
        Image.fromarray(rgb).save(im);Image.fromarray(mask).save(m)
        invoke(['flux',im,m,out])
        a=np.array(Image.open(out).convert('RGB'))
        if a.shape!=rgb.shape:raise RuntimeError('FLUX output dimensions changed')
        result=rgb.copy();result[mask>0]=a[mask>0]
        return result

def recognize_crops(images,mode):
    if not images:return []
    with tempfile.TemporaryDirectory(prefix='manga_ocr_') as d:
        d=Path(d);paths=[]
        for i,im in enumerate(images):
            p=d/f'{i}.png';im.save(p);paths.append(str(p))
        manifest=d/'inputs.json';out=d/'texts.json'
        manifest.write_text(json.dumps(paths),encoding='utf-8')
        invoke(['ocr',mode,manifest,out])
        texts=json.loads(out.read_text(encoding='utf-8'))
        if len(texts)!=len(images):raise RuntimeError('OCR result count mismatch')
        return texts
