"""Small local GPU-only worker; no network access at runtime."""
import sys
from pathlib import Path
import numpy as np
from PIL import Image
import torch

def run(model_path, image_path, mask_path, output_path):
    try:use_cuda=bool(torch.cuda.is_available() and torch.cuda.device_count()>0)
    except Exception:use_cuda=False
    device=torch.device('cuda:0' if use_cuda else 'cpu')
    torch.set_num_threads(2)
    image=np.array(Image.open(image_path).convert('RGB'))
    mask=np.array(Image.open(mask_path).convert('L'))>0
    h,w=mask.shape
    ph,pw=(-h)%8,(-w)%8
    im=np.pad(image,((0,ph),(0,pw),(0,0)),mode='edge')
    m=np.pad(mask,((0,ph),(0,pw)),mode='constant')
    # Python opens Unicode paths on Windows; avoid TorchScript native narrow path conversion.
    with Path(model_path).open('rb') as weight:
        model=torch.jit.load(weight,map_location='cpu').eval().to(device)
    x=torch.from_numpy(im.copy()).permute(2,0,1).unsqueeze(0).to(device=device,dtype=torch.float32)/255
    y=torch.from_numpy(m.copy()).unsqueeze(0).unsqueeze(0).to(device=device,dtype=torch.float32)
    with torch.inference_mode():
        out=model(x,y)
    arr=(out[0,:,:h,:w].permute(1,2,0).clamp(0,1)*255).byte().cpu().numpy()
    result=image.copy()
    result[mask]=arr[mask]
    Image.fromarray(result).save(output_path)
    try:name=torch.cuda.get_device_name(0) if device.type=='cuda' else 'CPU'
    except Exception:name=str(device)
    print(name,flush=True)

if __name__=='__main__':
    run(*sys.argv[1:])
