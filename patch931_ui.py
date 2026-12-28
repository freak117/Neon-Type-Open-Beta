from pathlib import Path
p=Path("editor_core.py");s=p.read_text(encoding="utf-8-sig")
def rep(old,new):
 global s
 assert old in s,old[:100];s=s.replace(old,new,1)
rep('def _approved_state_sig(reg):','''def _approval_risk(crop,tile,mask,reg,bg,panel=None,adaptive_info=None):
    """Conservative content check for new automatic approvals on simple
    backgrounds. Do NOT expand/erase more pixels when evidence is ambiguous."""
    if reg.background!="auto" or reg.mask_model=="manual" or reg.mask_strokes or reg.polygon:
        return []
    import cv2
    src=np.asarray(crop,dtype=np.int16);dst=np.asarray(tile,dtype=np.int16)
    h,w=src.shape[:2];written=mask>0
    if not written.any():return []
    white=(dst.min(2)>=235)&(np.ptp(dst,axis=2)<=18)
    black=dst.max(2)<=24
    simple=panel is not None or white.mean()>=.55 or black.mean()>=.65 or (adaptive_info and adaptive_info.get("route") in ("flat","plane"))
    if not simple:return []
    flags=[]
    try:lines=_ocr_lines(crop,min_score=.25,details=True)
    except Exception:lines=[]
    supported=np.zeros((h,w),bool)
    for (x,y,r,d),score,txt in lines:
        if not str(txt).strip():continue
        pad=max(2,min(6,round(min(r-x,d-y)*.06)))
        supported[max(0,y-pad):min(h,d+pad),max(0,x-pad):min(w,r+pad)]=True
    if not supported.any():
        flags.append("не удалось подтвердить буквы распознаванием; возможен рисунок или растр")
    else:
        outside=written&~supported
        # A separate erased component away from the recognised line is not
        # automatically a glyph. Ignore just a couple of antialias pixels.
        _,labels,stats,_=cv2.connectedComponentsWithStats(written.astype(np.uint8),8)
        suspicious=False
        for n,(x,y,ww,hh,area) in enumerate(stats[1:],1):
            if area<8:continue
            co=labels[y:y+hh,x:x+ww]==n
            overlap=int((co&supported[y:y+hh,x:x+ww]).sum())
            if overlap<.2*area and area>=max(10,.012*written.sum()):suspicious=True;break
        if suspicious or outside.sum()>max(18,.12*written.sum()):
            flags.append("маска задевает компоненты за пределами распознанной надписи")
    # On a homogeneous backdrop, check strong unchanged islands over the
    # whole rectangle, including edges missed by OCR. Never grow the mask.
    target=None
    if white.mean()>=.55:target=np.array([255,255,255])
    elif black.mean()>=.65:target=np.array([0,0,0])
    elif panel is not None:target=np.asarray(panel[0])
    if target is not None and not (adaptive_info and adaptive_info.get("route")=="plane"):
        remain=(np.max(np.abs(dst-target),axis=2)>55)&(np.max(np.abs(src-dst),axis=2)<=12)&~written
        _,labels,stats,_=cv2.connectedComponentsWithStats(remain.astype(np.uint8),8)
        count=0
        for n,(x,y,ww,hh,area) in enumerate(stats[1:],1):
            if area<7 or min(ww,hh)<2:continue
            if (ww>max(12,.6*w) and hh<max(4,ww*.06)) or (hh>max(12,.6*h) and ww<max(4,hh*.06)):continue
            if ww>=.98*w and hh>=.98*h:continue
            # Keep compact letters, punctuation and ambiguous illustrated
            # islands; a later human decides whether they are part of text.
            count+=int(area)
        if count>=max(9,round(w*h*.003)):
            flags.append("на простом фоне остались контрастные исходные штрихи")
    return flags

def _approved_state_sig(reg):''')
rep('            if mode=="translated":\n                if guarded and notices is not None and (_guarded_residual','            if mode=="translated":\n                if approval_checks and notices is not None:\n                    for issue in _approval_risk(crop,tile,used_mask,reg,bg,panel,adaptive_info):\n                        notices.append(f"{idx+1}: Требуется ручная проверка: {issue}.")\n                if guarded and notices is not None and (_guarded_residual')
# Restrict legacy loaded unsigned approvals: all are rendered only after new
# explicit review, preserving the original project and text for reapproval.
rep('        p._approval_manifest_required=True','        p._approval_manifest_required=True')
p.write_text(s,encoding="utf-8")
p=Path("manga_studio.py");s=p.read_text(encoding="utf-8-sig")
rep('                if any(getattr(p,"_legacy_unverified",False) for p in pages):\n                    self.statusBar().showMessage("Старый проект без контрольных сумм: утверждения сброшены. Проверьте и сохраните заново.",15000)','''                if any(getattr(p,"_legacy_unverified",False) for p in pages):
                    self.statusBar().showMessage("Старый проект без контрольных сумм: утверждения сброшены. Проверьте и сохраните заново.",15000)
                elif any(has_export_result(r) and (not (r.approved_patch if export_ready(r) else (r.saved_approved or {}).get("approved_patch"))) for p in pages for r in p.regions):
                    self.statusBar().showMessage("В старом проекте нет утверждённых растров. Проверьте и утвердите затронутые области заново перед экспортом.",20000)''')
rep('            completed=set();notices=[]\n            _,errors=render_page(p,preview=True,notices=notices,region_ids={r.region_id},rendered_ids=completed)\n            if errors or r.region_id not in completed:','            completed=set();notices=[];accepted={}\n            _,errors=render_page(p,preview=True,notices=notices,region_ids={r.region_id},rendered_ids=completed,capture_approval=accepted,approval_checks=True)\n            if errors or r.region_id not in completed or r.region_id not in accepted:')
rep('                    r.approved=False\n                    # Show the actual result before asking for a deliberate','                    r.approved=False;r._candidate_patch=accepted[r.region_id]\n                    # Show the actual result before asking for a deliberate')
rep('                    r.approved=QMessageBox.question(self,"Ручная проверка результата","Сложный фон или слишком мелкий шрифт. Сравните оригинал и результат: нет ли исходных букв, повреждений рисунка и нечитаемого текста? Утвердить эту проверенную область?")==QMessageBox.StandardButton.Yes','''                    try:
                        reasons="\\n".join(n.partition(": ")[2] for n in notices if "Требуется ручная проверка" in n)
                        r.approved=QMessageBox.question(self,"Ручная проверка результата","Проверьте именно показанный результат: нет ли исходных букв, повреждений рисунка и нечитаемого текста?\\n"+reasons+"\\nУтвердить эту проверенную область?")==QMessageBox.StandardButton.Yes
                    finally:
                        if hasattr(r,"_candidate_patch"):del r._candidate_patch
                if r.approved:r.approved_patch=accepted[r.region_id]''')
rep('        if r.approved and r.applied:r.saved_approved=None','        if r.approved and r.applied and r.approved_patch is not None:r.saved_approved=None')
rep('        targets=[(p,r) for p in self.pages for r in p.regions if not r.approved and r.text.strip() and is_translatable(r) and not r.text.lstrip().startswith("[Звук]")]','        targets=[(p,r) for p in self.pages for r in p.regions if (not r.approved or (getattr(p,"_approval_manifest_required",False) and r.approved_patch is None)) and r.text.strip() and is_translatable(r) and not r.text.lstrip().startswith("[Звук]")]')
rep('                completed=set();notices=[];_,errors=render_page(p,preview=True,notices=notices,region_ids={r.region_id},rendered_ids=completed)\n                if not errors and r.region_id in completed and not requires_visual_review(notices):\n                    r.approved=True;r.applied=True;r.saved_approved=None;n+=1;self.apply_errors.pop(r.region_id,None)','                completed=set();notices=[];accepted={};_,errors=render_page(p,preview=True,notices=notices,region_ids={r.region_id},rendered_ids=completed,capture_approval=accepted,approval_checks=True)\n                if not errors and r.region_id in completed and r.region_id in accepted and not requires_visual_review(notices):\n                    r.approved=True;r.applied=True;r.approved_patch=accepted[r.region_id];r.saved_approved=None;n+=1;self.apply_errors.pop(r.region_id,None)')
# When a legacy approved region changes and is refused, keep old snapshot only if
# already pinned; an unsigned earlier result must never get silently exported.
p.write_text(s,encoding="utf-8")
print("Approval checks + actual candidate capture wired into UI")
