"""Run external project-local PyTorch without bundling it into the EXE."""
from pathlib import Path
import os,sys,subprocess,tempfile,ctypes
from PIL import Image
import numpy as np

MODEL_FILES={'lama':'big-lama.pt','anime_lama':'anime-manga-big-lama.pt'}
def project_root():
    from model_manager import dev_root
    p=dev_root()
    if p:return p
    raise RuntimeError('No development project; use model manager')
def restore(rgb, mask, mode):
    if mode not in MODEL_FILES:raise ValueError('Unknown LaMa model')
    from model_manager import worker_info,model_path,require_model
    py,worker,root,models=worker_info('lama')
    model=require_model(mode)
    if not py.is_file() or not model.is_file():raise RuntimeError('Модель LaMa не установлена. Откройте «Модели».')
    with tempfile.TemporaryDirectory(prefix='manga_lama_') as d:
        d=Path(d);im=d/'image.png';m=d/'mask.png';out=d/'out.png'
        Image.fromarray(rgb).save(im);Image.fromarray(mask).save(m)
        env=os.environ.copy()
        env.pop('PYTHONHOME',None);env.pop('PYTHONPATH',None)
        if root:env['PYTHONPATH']=str(root/'.lamadeps')
        env['NEON_MODELS_ROOT']=str(models)
        env['PYTHONUTF8']='1';env['PYTHONDONTWRITEBYTECODE']='1'
        dll=getattr(sys,'_MEIPASS',None)
        if dll:
            env['PATH']=os.pathsep.join(x for x in env.get('PATH','').split(os.pathsep) if not x.casefold().startswith(str(dll).casefold()))
        if dll and os.name=='nt':ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            p=subprocess.run([str(py),str(worker),str(model),str(im),str(m),str(out)],cwd=str(worker.parent),env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        finally:
            if dll and os.name=='nt':ctypes.windll.kernel32.SetDllDirectoryW(str(dll))
        if p.returncode or not out.is_file():
            detail=p.stderr.decode('utf-8','replace').strip().splitlines()
            raise RuntimeError('LaMa: '+(detail[-1][:350] if detail else 'GPU worker failed'))
        with Image.open(out) as rendered: arr=np.array(rendered.convert('RGB'))
        if arr.shape!=rgb.shape:raise RuntimeError('LaMa output dimensions changed')
        result=rgb.copy();result[mask>0]=arr[mask>0]
        return result
