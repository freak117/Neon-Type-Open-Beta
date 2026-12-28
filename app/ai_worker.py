"""Project-local GPU/CPU model worker. Inference is offline."""
import os, sys, json, time
from pathlib import Path
import numpy as np
from PIL import Image, ImageOps

ROOT=Path(__file__).resolve().parent
MODELS=Path(os.environ.get('NEON_MODELS_ROOT',str(ROOT/'models')))

def flux(input_path, mask_path, output_path):
    import torch
    from diffusers import Flux2KleinPipeline
    if not torch.cuda.is_available():
        raise RuntimeError('FLUX requires CUDA in this build')
    im=Image.open(input_path).convert('RGB')
    mask=np.array(Image.open(mask_path).convert('L'))>0
    if not mask.any():raise RuntimeError('Empty FLUX mask')
    w,h=im.size
    scale=min(3.0, max(1.0, 512/max(w,h)))
    scale=min(scale,1024/max(w,h))
    sw,sh=max(32,round(w*scale)),max(32,round(h*scale))
    nw,nh=(sw+31)//32*32,(sh+31)//32*32
    # Letterbox without stretching; crop the generated result to the original geometry.
    resized=im.resize((sw,sh),Image.Resampling.LANCZOS)
    px,py=(nw-sw)//2,(nh-sh)//2
    canvas=Image.fromarray(np.pad(np.array(resized),((py,nh-sh-py),(px,nw-sw-px),(0,0)),mode='edge'))
    from transformers import Qwen3ForCausalLM
    root=MODELS/'flux2-klein-4b'
    encoder=Qwen3ForCausalLM.from_pretrained(str(root/'text_encoder'),dtype=torch.bfloat16,
                     local_files_only=True,attn_implementation='eager',use_kernels=False)
    pipe=Flux2KleinPipeline.from_pretrained(str(root),text_encoder=encoder,torch_dtype=torch.bfloat16,local_files_only=True)
    pipe.enable_model_cpu_offload()
    prompt=('Remove the original printed lettering and every trace of its outline. '
            'Restore the exact underlying colors, line art and texture. Keep the existing '
            'speech bubble or caption borders, composition and artwork unchanged. '
            'Do not add text, symbols, new objects or a solid rectangular patch.')
    with torch.inference_mode():
        out=pipe(image=canvas,prompt=prompt,width=nw,height=nh,guidance_scale=1.0,
                 num_inference_steps=4,generator=torch.Generator('cuda').manual_seed(42)).images[0]
    out=out.crop((px,py,px+sw,py+sh)).resize((w,h),Image.Resampling.LANCZOS).convert('RGB')
    arr=np.array(im); arr[mask]=np.asarray(out)[mask]
    Image.fromarray(arr).save(output_path)
    print('FLUX completed on '+torch.cuda.get_device_name(0),flush=True)

def recognize(mode, manifest, output_path):
    from PIL import Image
    inputs=json.loads(Path(manifest).read_text(encoding='utf-8'))
    images=[Image.open(p).convert('RGB') for p in inputs]
    if mode=='hayai':
        from hayai_ocr import HayaiOcr
        ocr=HayaiOcr(backend='onnx',onnx_precision='int8',
                     onnx_model_path=str(MODELS/'hayai-ocr-v27-int8'),
                     onnx_providers=['CPUExecutionProvider'],onnx_threads=4)
        texts=ocr(images)
        if isinstance(texts,str): texts=[texts]
    elif mode=='paddle':
        import torch
        from transformers import AutoProcessor,AutoModelForImageTextToText
        path=str(MODELS/'paddleocr-vl-1.8')
        device='cuda' if torch.cuda.is_available() else 'cpu'
        processor=AutoProcessor.from_pretrained(path,local_files_only=True,trust_remote_code=False)
        model=AutoModelForImageTextToText.from_pretrained(path,torch_dtype=torch.bfloat16 if device=='cuda' else torch.float32,
                       local_files_only=True,trust_remote_code=False,attn_implementation="eager",use_kernels=False).eval().to(device)
        texts=[]
        for image in images:
            messages=[{'role':'user','content':[{'type':'image','image':image},{'type':'text','text':'OCR:'}]}]
            prompt=processor.apply_chat_template(messages,tokenize=False,add_generation_prompt=True)
            data=processor(text=[prompt],images=[image],return_tensors='pt').to(device)
            with torch.inference_mode():
                out=model.generate(**data,max_new_tokens=256,do_sample=False)
            text=processor.batch_decode(out[:,data['input_ids'].shape[1]:],skip_special_tokens=True)[0]
            texts.append(text)
    else: raise ValueError('Unknown OCR mode')
    if len(texts)!=len(images):raise RuntimeError('OCR output count mismatch')
    Path(output_path).write_text(json.dumps(list(texts),ensure_ascii=False),encoding='utf-8')

if __name__=='__main__':
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    if sys.argv[1]=='flux':flux(*sys.argv[2:])
    elif sys.argv[1]=='ocr':recognize(*sys.argv[2:])
    else:raise ValueError('Unknown worker operation')
