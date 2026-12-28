from pathlib import Path
p=Path("editor_core.py");s=p.read_text(encoding="utf-8-sig")
def rep(old,new):
 global s
 assert old in s,old[:100];s=s.replace(old,new,1)
rep("import io, json, os, re, zipfile, math, hashlib, uuid, copy","import io, json, os, re, zipfile, math, hashlib, uuid, copy, base64\nfrom contextvars import ContextVar")
rep('    saved_approved:dict|None=None  # independent last accepted state while a draft is edited','    saved_approved:dict|None=None  # independent last accepted state while a draft is edited\n    approved_patch:dict|None=None  # exact frozen RGBA compositing patch approved by the user')
rep('        reg.saved_approved=state\n\ndef saved_result','        reg.saved_approved=state\n    reg.approved_patch=None\n\ndef saved_result')
# Helpers inserted before rendering. Keep exact 8-bit RGB pixels, binary alpha,
# and source/style signatures. No model or font is invoked for a pinned export.
rep('def render_page(page,preview=False,notices=None,mode="translated",region_ids=None,rendered_ids=None,use_saved=None):','''_NEURAL_TRACE=ContextVar("neon_cleanup_trace",default=None)

def _record_neural(mode):
    trace=_NEURAL_TRACE.get()
    if trace is not None:trace.append(str(mode))

def _tracked_neural(fn,*args,**kwargs):
    trace=[];token=_NEURAL_TRACE.set(trace)
    try:return fn(*args,**kwargs),tuple(trace)
    finally:_NEURAL_TRACE.reset(token)

def _approved_state_sig(reg):
    # Approved/applied flags are workflow state, not the actual displayed result.
    state=asdict(reg)
    for k in ("approved_patch","saved_approved","approved","applied"):state.pop(k,None)
    return hashlib.sha256(json.dumps(state,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")).hexdigest()

def _capture_patch(page,reg,b,tile,mask,layer=None,tx=0,ty=0,page_sha=None):
    W,H=page.image.size
    x,y,r,d=b
    if layer is not None:x,y,r,d=min(x,tx),min(y,ty),max(r,tx+layer.width),max(d,ty+layer.height)
    x,y,r,d=max(0,x),max(0,y),min(W,r),min(H,d)
    if x>=r or y>=d:raise ValueError("Пустой утверждённый результат")
    if (r-x)*(d-y)>8_000_000:raise ValueError("Слишком большая область для утверждения; разделите рамку")
    box=(x,y,r,d);base=page.image.crop(box).convert("RGB");coverage=Image.new("L",base.size)
    m=Image.fromarray(mask).convert("L")
    base.paste(tile,(b[0]-x,b[1]-y),m)
    coverage.paste(Image.fromarray((np.asarray(m)>0).astype(np.uint8)*255),(b[0]-x,b[1]-y))
    if layer is not None:
        base.paste(layer,(tx-x,ty-y),layer)
        alpha=np.asarray(layer.getchannel("A"))
        cover=Image.fromarray((alpha>0).astype(np.uint8)*255)
        coverage.paste(Image.new("L",cover.size,255),(tx-x,ty-y),cover)
    cm=np.asarray(coverage)>0
    if not cm.any():raise ValueError("Нет пикселей утверждённого результата")
    # Keep only actually written pixels; all unmodified pixels remain transparent.
    arr=np.array(base);arr[~cm]=0
    img=Image.fromarray(arr);img.putalpha(coverage)
    stream=io.BytesIO();img.save(stream,format="PNG")
    payload=stream.getvalue()
    return {"v":1,"box":list(box),"page_sha256":page_sha or page_identity(page),"state_sha256":_approved_state_sig(reg),"png_sha256":hashlib.sha256(payload).hexdigest(),"png":base64.b64encode(payload).decode("ascii")}

def _validate_patch(page,reg,patch,page_sha=None):
    if not isinstance(patch,dict) or patch.get("v")!=1:raise ValueError("Недействительный утверждённый слой; утвердите область заново")
    if patch.get("state_sha256")!=_approved_state_sig(reg) or patch.get("page_sha256")!=(page_sha or page_identity(page)):
        raise ValueError("Утверждённая редакция или исходник изменились; утвердите область заново")
    box=patch.get("box");payload=patch.get("png")
    if not isinstance(box,list) or len(box)!=4 or any(type(v) is not int for v in box):raise ValueError("Недействительные границы утверждённого слоя")
    x,y,r,d=box
    if not (0<=x<r<=page.image.width and 0<=y<d<=page.image.height and (r-x)*(d-y)<=8_000_000):raise ValueError("Утверждённый слой выходит за пределы страницы")
    if not isinstance(payload,str) or len(payload)>48_000_000:raise ValueError("Слишком большой утверждённый слой")
    raw=base64.b64decode(payload,validate=True)
    if hashlib.sha256(raw).hexdigest()!=patch.get("png_sha256"):raise ValueError("Утверждённый слой повреждён; утвердите область заново")
    with Image.open(io.BytesIO(raw)) as im:
        if im.format!="PNG" or im.mode!="RGBA" or im.size!=(r-x,d-y):raise ValueError("Неверный формат утверждённого слоя")
        layer=im.copy()
    m=np.asarray(layer.getchannel("A"))
    if not m.any() or ((m!=0)&(m!=255)).any():raise ValueError("Недействительная маска утверждённого слоя")
    return box,layer,m

def _pin_collision(page,reg,box,mask,written):
    for other in protected_regions(page,reg):
        if mask_hits_region(mask,box,other):raise ValueError("Утверждённый слой пересекает соседнюю/защищённую область; проверьте границы")
    for previous,m in written:
        if _alpha_overlap(mask,box[0],box[1],m,previous[0],previous[1]):
            raise ValueError("Утверждённые слои пересекаются; требуется повторная проверка")

def render_page(page,preview=False,notices=None,mode="translated",region_ids=None,rendered_ids=None,use_saved=None,capture_approval=None,approval_checks=False):''')
rep('    out=page.image.copy(); warnings=[]; layout_cache={}','    out=page.image.copy(); warnings=[]; layout_cache={}; written=[]; page_sha=None')
rep('        if reg.kind==BLOCK_KIND:\n            if not reg.approved and mode=="translated":continue','''        # Approved exports always use the exact retained layer, including the
        # previously accepted edition of a currently edited region.
        if mode=="translated":
            pinned=reg.approved_patch if use_saved and export_ready(reg) else getattr(reg,"_candidate_patch",None) if preview and not use_saved and capture_approval is None else None
            if pinned is not None:
                try:
                    if page_sha is None:page_sha=page_identity(page)
                    pbox,pl,pm=_validate_patch(page,reg,pinned,page_sha)
                    _pin_collision(page,reg,pbox,pm,written)
                    out.paste(pl.convert("RGB"),pbox[:2],Image.fromarray(pm))
                    written.append((pbox,pm))
                    if rendered_ids is not None:rendered_ids.add(reg.region_id)
                except Exception as e:warnings.append(f"{idx+1}: {e}")
                continue
            if use_saved and export_ready(reg) and getattr(page,"_approval_manifest_required",False):
                warnings.append(f"{idx+1}: Старое утверждение без сохранённого растра; проверьте и утвердите область в 0.9.3.1")
                continue
        if reg.kind==BLOCK_KIND:
            if not reg.approved and mode=="translated":continue''')
rep('                b=normalized_box(reg.box,page.image)\n                bm=block_mask(reg,b)','                b=normalized_box(reg.box,page.image)\n                bm=block_mask(reg,b);neural_trace=()')
rep('                    key=("block",tuple(b),reg.cleanup_model,reg.mask_model,json.dumps(reg.polygon),json.dumps(reg.mask_strokes))','                    from adaptive_cleaner import model_signature\n                    key=("block0931",tuple(b),reg.cleanup_model,reg.mask_model,json.dumps(reg.polygon),json.dumps(reg.mask_strokes),model_signature())')
rep('                        cache[key]=restore_block(page,reg,b)\n                    tile=cache[key]\n                out.paste(tile,b[:2],Image.fromarray(bm))','''                        cache[key]=_tracked_neural(restore_block,page,reg,b)
                    tile,neural_trace=cache[key]
                if mode=="translated" and neural_trace and notices is not None:
                    notices.append(f"{idx+1}: Требуется ручная проверка: фактически использовано нейросетевое восстановление.")
                if mode=="translated" and capture_approval is not None:
                    if page_sha is None:page_sha=page_identity(page)
                    patch=_capture_patch(page,reg,b,tile,bm,page_sha=page_sha)
                    pbox,pl,pm=_validate_patch(page,reg,patch,page_sha);_pin_collision(page,reg,pbox,pm,written)
                    out.paste(pl.convert("RGB"),pbox[:2],Image.fromarray(pm))
                    capture_approval[reg.region_id]=patch;written.append((pbox,pm))
                else:out.paste(tile,b[:2],Image.fromarray(bm))''')
rep('            panel=None; guarded=False; guard_risk=None; adaptive_info=None','            panel=None; guarded=False; guard_risk=None; adaptive_info=None; neural_trace=()')
rep('                key=("shape",mode=="mask",tuple(b),json.dumps(reg.polygon),json.dumps(reg.mask_strokes),bg,reg.background,reg.mask_model,reg.cleanup_model,reg.mask_expand,reg.two_pass,reg.force,reg.region_id,tuple((q.region_id,tuple(q.box),json.dumps(q.polygon)) for q in page.regions if q is not reg))','                from adaptive_cleaner import model_signature\n                key=("shape0931",mode=="mask",tuple(b),json.dumps(reg.polygon),json.dumps(reg.mask_strokes),bg,reg.background,reg.mask_model,reg.cleanup_model,reg.mask_expand,reg.two_pass,reg.force,reg.region_id,tuple((q.region_id,tuple(q.box),json.dumps(q.polygon)) for q in protected_regions(page,reg)),model_signature())')
rep('                    cache[key]=restore_region_mask(page,reg,b,crop,bg,complex_background or reg.force,mode=="mask")\n                tile,used_mask=cache[key]','                    cache[key]=_tracked_neural(restore_region_mask,page,reg,b,crop,bg,complex_background or reg.force,mode=="mask")\n                (tile,used_mask),neural_trace=cache[key]')
rep('                tile,used_mask,adaptive_info=cache[key]\n                if notices is not None:','                tile,used_mask,adaptive_info=cache[key]\n                if adaptive_info.get("route")=="neural" and mode!="mask":neural_trace=(adaptive_info.get("backend","LaMa"),)\n                if notices is not None:')
rep('                key=(tuple(b),bg,bool(complex_background or reg.force),reg.cleanup_model,reg.mask_model,reg.mask_expand,reg.two_pass)','                from adaptive_cleaner import model_signature\n                key=("legacy0931",tuple(b),bg,bool(complex_background or reg.force),reg.cleanup_model,reg.mask_model,reg.mask_expand,reg.two_pass,model_signature() if reg.cleanup_model!="opencv" or reg.mask_model!="legacy" or reg.two_pass else None)')
rep('                    clean,used_mask=restore_text_background(crop,bg,actual_complex,reg.cleanup_model,reg.mask_model,context,reg.mask_expand,reg.two_pass)','                    (clean,used_mask),trace=_tracked_neural(restore_text_background,crop,bg,actual_complex,reg.cleanup_model,reg.mask_model,context,reg.mask_expand,reg.two_pass)')
rep('                    cache[key]=(clean,coverage,used_mask)\n                clean,coverage,used_mask=cache[key]','                    cache[key]=(clean,coverage,used_mask,trace)\n                clean,coverage,used_mask,neural_trace=cache[key]')
rep('                # Neural reconstruction on non-verified artwork is a draft,','                if neural_trace and notices is not None and not any("нейросетевое восстановление" in n and "Требуется ручная проверка" in n for n in notices):\n                    notices.append(f"{idx+1}: Требуется ручная проверка: фактически использовано нейросетевое восстановление ({\', \'.join(neural_trace)}).")\n                # Neural reconstruction on non-verified artwork is a draft,')
rep('            out.paste(tile,b[:2],Image.fromarray(used_mask))\n            if mode=="translated":\n                out.paste(layer,(tx,ty),layer)','''            if mode=="translated" and (capture_approval is not None or any(q.approved_patch for q in page.regions)):
                if page_sha is None:page_sha=page_identity(page)
                patch=_capture_patch(page,reg,b,tile,used_mask,layer,tx,ty,page_sha)
                pbox,pl,pm=_validate_patch(page,reg,patch,page_sha)
                _pin_collision(page,reg,pbox,pm,written)
                out.paste(pl.convert("RGB"),pbox[:2],Image.fromarray(pm))
                if capture_approval is not None:capture_approval[reg.region_id]=patch
                written.append((pbox,pm))
            else:
                out.paste(tile,b[:2],Image.fromarray(used_mask))
                if mode=="translated":out.paste(layer,(tx,ty),layer)''')
# Track real neural backend on both with/without surrounding context and blocks.
rep('            return restore_flux(full,m)[y:y+h,x:x+w].copy()\n        return restore_flux(rgb,mask)','            result=restore_flux(full,m)[y:y+h,x:x+w].copy();_record_neural("flux");return result\n        result=restore_flux(rgb,mask);_record_neural("flux");return result')
rep('            result[mask>0]=restore(full,m,cleanup_model)[y:y+h,x:x+w][mask>0]\n            return result\n        result[mask>0]=restore(rgb,mask,cleanup_model)[mask>0]\n        return result','            result[mask>0]=restore(full,m,cleanup_model)[y:y+h,x:x+w][mask>0]\n            _record_neural(cleanup_model);return result\n        result[mask>0]=restore(rgb,mask,cleanup_model)[mask>0]\n        _record_neural(cleanup_model);return result')
rep('    result=restore(full,mask,model)\n    return Image.fromarray(result[yy:yy+h,xx:xx+w].copy())','    result=restore(full,mask,model);_record_neural(model)\n    return Image.fromarray(result[yy:yy+h,xx:xx+w].copy())')
# Move manual explicit fill ahead of model selection. Protection still applies.
rep('    if not reg.force and not reg.polygon and reg.kind in ("Реплика","Мысли","Мысль","Повествование","Название"):','    if reg.background=="auto" and not reg.force and not reg.polygon and reg.kind in ("Реплика","Мысли","Мысль","Повествование","Название"):')
rep('    for other in page.regions:\n        if other is not reg and mask_hits_region(mask,b,other):','    for other in protected_regions(page,reg):\n        if mask_hits_region(mask,b,other):')
rep('    if mask_only:return crop.copy(),mask\n    context=None','    if mask_only:return crop.copy(),mask\n    if reg.background in ("white","black"):\n        output=rgb.copy();output[mask>0]=bg;return Image.fromarray(output),mask\n    context=None')
rep('    if reg.background in ("white","black"):\n        output=rgb.copy();output[mask>0]=bg;return Image.fromarray(output),mask\n    # In manual mode','    # In manual mode')
# Project version 5 only when a pinned layer exists. Earlier versions remain readable.
rep('        if data.get("saved_approved") is None:data.pop("saved_approved",None)\n        return data','        if data.get("saved_approved") is None:data.pop("saved_approved",None)\n        if data.get("approved_patch") is None:data.pop("approved_patch",None)\n        if isinstance(data.get("saved_approved"),dict) and data["saved_approved"].get("approved_patch") is None:data["saved_approved"].pop("approved_patch",None)\n        return data')
rep("    return {'version':4 if extended else (3 if has_shapes else 2)","    pinned=any(r.approved_patch is not None or (r.saved_approved and r.saved_approved.get('approved_patch')) for p in pages for r in p.regions)\n    return {'version':5 if pinned else (4 if extended else (3 if has_shapes else 2))")
rep("    if data.get('version') not in (1,2,3,4):","    if data.get('version') not in (1,2,3,4,5):")
rep("        p.regions=[Region(**r) for r in row['regions']]","        p.regions=[Region(**r) for r in row['regions']]\n        p._approval_manifest_required=True")
rep('            for reg in p.regions:reg.approved=False;reg.applied=False;reg.saved_approved=None','            for reg in p.regions:reg.approved=False;reg.applied=False;reg.saved_approved=None;reg.approved_patch=None')
rep('            saved=saved_result(reg)\n            if saved is not None:','            if reg.approved_patch is not None:_validate_patch(p,reg,reg.approved_patch,page_identity(p))\n            saved=saved_result(reg)\n            if saved is not None:\n                if saved.approved_patch is not None:_validate_patch(p,saved,saved.approved_patch,page_identity(p))')
p.write_text(s,encoding="utf-8")
print("pinned patch, render tracing, explicit fill, project serialization integrated")
