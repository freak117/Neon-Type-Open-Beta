from pathlib import Path
import json

def edit(name, pairs):
    p=Path(name);s=p.read_text(encoding="utf-8-sig")
    for old,new in pairs:
        assert old in s,(name,old[:150])
        s=s.replace(old,new,1)
    p.write_text(s,encoding="utf-8")

edit("chapter_tools.py",[('VERSION="0.9.2.2"','VERSION="0.9.3"')])
for name in ("NeonType_setup.iss","version_info.txt","release_version.txt"):
    p=Path(name);s=p.read_text(encoding="utf-8-sig").replace("0.9.2.2","0.9.3").replace("(0,9,2,2)","(0,9,3,0)");p.write_text(s,encoding="utf-8")
for p in Path(".").glob("test_v*.py"):
    s=p.read_text(encoding="utf-8-sig")
    if 'ct.VERSION' in s:
        new=s.replace('"0.9.2.2")','"0.9.2.2","0.9.3")').replace('ct.VERSION=="0.9.2.2"','ct.VERSION in ("0.9.2.2","0.9.3")')
        if new!=s:p.write_text(new,encoding="utf-8")

catalog=Path("model_catalog.json")
d=json.loads(catalog.read_text(encoding="utf-8-sig"))
d["ctm"]={"title":"Comic Text Mask (CPU)","description":"Дополнительная локальная маска букв для адаптивного клина","version":"DeWoke ONNX / MIT; SHA256 закреплён","runtime":"builtin","files":[{"path":"comic-text-mask.onnx","url":"https://huggingface.co/DeWoke/comic-text-mask-onnx/resolve/main/model.onnx","bytes":57312337,"sha256":"39bc654215441407f2df02177af0143c176af338770ae0da6cd9fad3197dc853"}]}
d["sam"]={"title":"Koharu Text SAM (CUDA)","description":"Более точное выделение текста; опционально, GPU BF16 и 7 ГБ свободной VRAM","version":"5dd97423e0fbf2404264979136d47e8101144046 / Apache-2.0","runtime":"sam","files":[{"path":"koharu-text-sam-ts-l.safetensors","url":"https://huggingface.co/mayocream/koharu-text-sam-ts-l/resolve/5dd97423e0fbf2404264979136d47e8101144046/model.safetensors","bytes":1355824988,"sha256":"bcd9525291677f467f0603509a0ca3df35711b4e3417cefce8da6bfc97164f45"}]}
catalog.write_text(json.dumps(d,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
edit("model_manager.py",[
    ('"lite":("rapid","ctd","rt_detr"),','"lite":("rapid","ctd","rt_detr","ctm"),'),
    ('"standard":("rapid","ctd","rt_detr","lama"),','"standard":("rapid","ctd","rt_detr","lama","anime_lama","ctm"),'),
    ('"pro":("rapid","ctd","rt_detr","lama","anime_lama","hayai"),','"pro":("rapid","ctd","rt_detr","lama","anime_lama","hayai","ctm","sam"),'),
    ('"ultra":("rapid","ctd","rt_detr","lama","anime_lama","hayai","paddle"),','"ultra":("rapid","ctd","rt_detr","lama","anime_lama","hayai","paddle","ctm","sam"),'),
    ('features.append("ocr")\n    status("Установка общих библиотек")','features.append("ocr")\n    if "sam" in needs or runtime_ready("sam",kind):\n        packages += ["safetensors==0.8.0"]\n        features.append("sam")\n    status("Установка общих библиотек")'),
    ('    if "ocr" in features:common_probe+=";import transformers,onnxruntime,sentencepiece,safetensors,google.protobuf,jaconv,loguru"','    if "ocr" in features:common_probe+=";import transformers,onnxruntime,sentencepiece,safetensors,google.protobuf,jaconv,loguru"\n    if "sam" in features:common_probe+=";import safetensors"'),
    ('    run_worker_process([py,"-c",code],cancel,"Проверка среды")','    if "sam" in features:code+=";import safetensors"\n    run_worker_process([py,"-c",code],cancel,"Проверка среды")')
])
# Keep legacy mode and old approved project output unchanged. Adapt only explicitly
# selected/new regions; protected boxes are part of the render cache key.
edit("editor_core.py",[
    ('    if cleanup_model=="smart":\n','    if cleanup_model=="adaptive":\n        if two_pass:raise ValueError("Адаптивный клинер: отключите ручной двухпроходный режим")\n        from adaptive_cleaner import execute\n        tile,mask,_=execute(crop,context,expand=mask_expand)\n        return tile,mask\n    if cleanup_model=="smart":\n'),
    ('    if model=="smart":model="lama" if complex_background else "opencv"','    if model=="smart":model="lama" if complex_background else "opencv"\n    if model=="adaptive":\n        # Explicit brush/polygon stays in control. No automatic mask replaces manual edits.\n        from model_manager import model_path\n        model="anime_lama" if model_path("anime-manga-big-lama.pt").is_file() else "lama" if model_path("big-lama.pt").is_file() else "opencv"\n        if model=="opencv" and complex_background:raise ValueError("Установите LaMa для ручного восстановления сложного фона")'),
    ('                    and reg.cleanup_model in ("opencv","smart") and not reg.two_pass):','                    and reg.cleanup_model in ("opencv","smart","adaptive") and not reg.two_pass):'),
    ('            panel=None; guarded=False; guard_risk=None','            panel=None; guarded=False; guard_risk=None; adaptive_info=None'),
    ('            elif panel is not None:\n','            elif panel is not None:\n'),
    ('            else:\n                cache=getattr(page,\'_restore_cache\',None)\n                if cache is None:cache={};page._restore_cache=cache\n                key=(tuple(b),bg,bool(complex_background or reg.force),reg.cleanup_model,reg.mask_model,reg.mask_expand,reg.two_pass)','''            elif reg.cleanup_model=="adaptive":
                if reg.two_pass:raise ValueError("Адаптивный клинер: отключите двухпроходный режим или выберите прежнюю модель очистки")
                from adaptive_cleaner import execute,model_signature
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
                key=("adaptive093",mode=="mask",tuple(b),reg.mask_expand,hashlib.sha256(protect.tobytes()).hexdigest(),model_signature())
                if key not in cache:
                    if len(cache)>=32:cache.pop(next(iter(cache)))
                    cache[key]=execute(crop,(extended,(x-ex,y-ey)),protect,reg.mask_expand,mode=="mask")
                tile,used_mask,adaptive_info=cache[key]
                if notices is not None:
                    route=adaptive_info["route"]
                    label={"flat":"однородный фон","plane":"градиент","neural":"нейросетевое восстановление"}[route]
                    notices.append(f"{idx+1}: Адаптивный клинер: {label}; модели {', '.join(adaptive_info['models']) or 'не нужны'}.")
                    if adaptive_info.get("fallback") or adaptive_info.get("protected_clip") or adaptive_info.get("residual_proxy"):
                        notices.append(f"{idx+1}: Требуется ручная проверка: ограниченная маска, защищённые пиксели или возможные остатки текста.")
            else:
                cache=getattr(page,'_restore_cache',None)
                if cache is None:cache={};page._restore_cache=cache
                key=(tuple(b),bg,bool(complex_background or reg.force),reg.cleanup_model,reg.mask_model,reg.mask_expand,reg.two_pass)'''),
    ('                    if target is not None:\n                        # Keep a generous perimeter margin','                    if target is not None and not (adaptive_info and adaptive_info["route"]=="plane"):\n                        # Keep a generous perimeter margin'),
    ('                        _flat_color_mask(np.array(crop),bg) is None and notices is not None):','                        _flat_color_mask(np.array(crop),bg) is None and notices is not None and not (adaptive_info and adaptive_info["route"] in ("flat","plane"))):')
])
edit("manga_studio.py",[
    ('for name,key in [("Умная очистка","smart"),("OpenCV","opencv"),("Big-LaMa","lama"),("Anime Manga Big-LaMa","anime_lama")]:','for name,key in [("Умная очистка (прежняя)","smart"),("OpenCV","opencv"),("Big-LaMa","lama"),("Anime Manga Big-LaMa","anime_lama"),("Адаптивный клинер · BETA","adaptive")]:'),
    ('self.cleanup_model.setCurrentIndex(1);cleanform.addRow("Модель очистки",self.cleanup_model)','self.cleanup_model.setCurrentIndex(1);self.cleanup_model.setToolTip("Адаптивный: сам выбирает маску CTD/CTM/SAM и способ восстановления; расширение 0–2 px, без ручных двух проходов. Ручная маска и явная заливка имеют приоритет. Сложный фон требует просмотра.");cleanform.addRow("Модель очистки",self.cleanup_model)'),
    ('r.cleanup_model="smart";r.mask_model="hybrid";r.mask_expand=2','r.cleanup_model="adaptive";r.mask_model="hybrid";r.mask_expand=0'),
    ('if r.kind==BLOCK_KIND else "smart"\n        self.cleanup_model.setCurrentIndex(self.cleanup_model.findData(model));self.mask_model.setCurrentIndex(self.mask_model.findData("hybrid"));self.mask_expand.setValue(max(4,r.mask_expand));self.tabs.setCurrentIndex(1)','if r.kind==BLOCK_KIND else "adaptive"\n        self.cleanup_model.setCurrentIndex(self.cleanup_model.findData(model));self.mask_model.setCurrentIndex(self.mask_model.findData("hybrid"));self.mask_expand.setValue(max(4,r.mask_expand) if r.kind==BLOCK_KIND else 0);self.two_pass.setChecked(False);self.tabs.setCurrentIndex(1)'),
    ('    if \'--p1-closure-smoke-test\' in sys.argv:','''    if '--adaptive093-smoke-test' in sys.argv:
        try:
            from test_v093 import run
            return run(win)
        except Exception:
            import traceback
            Path("adaptive093_smoke_error.txt").write_text(traceback.format_exc(),encoding="utf-8");return 35
    if '--p1-closure-smoke-test' in sys.argv:''')
])
edit("NeonType.spec",[
    ("('ai_worker.py','workers')]","('ai_worker.py','workers'),('adaptive_worker.py','workers')]"),
    ("binaries = []","from pathlib import Path\nvendor=Path(SPECPATH)/'adaptive_vendor'\ndatas += [(str(f),str(Path('workers/adaptive_vendor')/f.relative_to(vendor).parent)) for f in vendor.rglob('*') if f.is_file() and f.suffix in ('.py','.txt','.typed') and '__pycache__' not in f.parts]\nbinaries = []")
])
print("0.9.3 integration patched")
