"""Release-gated tests. No network, user windows, production settings, or original files."""
from pathlib import Path
import json,tempfile,copy,hashlib,io,zipfile,os,sys
from unittest.mock import patch
import numpy as np
from PIL import Image,ImageDraw
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication,QMessageBox
import editor_core as ec
import model_manager as mm
import residual_review as u

def rgbhash(im):return hashlib.sha256(im.convert('RGB').tobytes()).hexdigest()
def run(win):
 if not os.environ.get('NEON_0935_ISOLATED_QA'):raise RuntimeError('Set isolated QA scope; production settings must not be used')
 results=[]; temp=Path.cwd()
 def ok(name,cond):
    if not cond:raise AssertionError(name)
    results.append(name)
 def exact_export(page):
    # Exercise actual consent-only frozen result, not a rendered screenshot.
    with tempfile.TemporaryDirectory() as d:
      z=Path(d)/'check.zip';ec.export_zip([page],z)
      with zipfile.ZipFile(z) as ar:
       with Image.open(io.BytesIO(ar.read('001.png'))) as im:return rgbhash(im)
 with tempfile.TemporaryDirectory() as d:
    d=Path(d);im=Image.new('RGB',(310,165),(239,234,228));dr=ImageDraw.Draw(im)
    dr.rectangle((22,20,278,135),fill='white');dr.rectangle((62,62,132,69),fill=(34,33,26));dr.rectangle((62,70,69,80),fill=(34,33,26))
    path=d/'sample.png';im.save(path);source=path.read_bytes();p=ec.open_source(path)[0]
    r=ec.Region([23,23,274,132],text='Привет',kind='Реплика',size=19,background='white',cleanup_model='opencv',mask_model='manual',mask_strokes=[{'points':[[58,66],[136,66]],'radius':6,'erase':False}]);p.regions=[r]
    win.load(str(path),[p]);win.reg_list.setCurrentRow(0)
    with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
        win.approve.setChecked(True);win.apply_region()
    ok('manual first approval',r.approved and r.approved_patch)
    before=exact_export(p);region_state=copy.deepcopy(r.__dict__);undo_n=len(win.undo);basehash=rgbhash(p.image);dirty=win.dirty
    win.set_preview_mode('clean');ok('clean preview captured',win._residual_tap is not None)
    inp,offset=u.make_job(p,r,win._residual_tap)
    native,errors=ec.render_page(p,preview=True,mode='clean',region_ids={r.region_id})
    cap=win._residual_tap[1]
    ok('pixel-exact first-pass RGB',not errors and np.array_equal(inp['first'],np.asarray(native.crop(cap))))
    ok('captured RGB is not translated/approved raster',rgbhash(native)!=before)
    ok('identity and committed inspector',not u.pending(win,r) and win._residual_key==u.fingerprint(p,r))
    ok('hidden by default; no detector on render',win._residual_tap is not None and not hasattr(p,'residual_marks'))
    # Only the selected known role, including alternate spellings of sound prefixes.
    for role in ['Звук','Плашка','Проверка','Арт','',None]:
        q=copy.copy(r);q.kind=role;ok('reject role '+str(role),not u.permitted(q))
    for which in ('text','source_text'):
        q=copy.copy(r);setattr(q,which,' [зВуК] хлоп');ok('reject prefix '+which,not u.permitted(q))
    # A pure crop guard subtracts protected geometry even if a stale first-pass mask covers it.
    p.protected_boxes=[[55,62,65,68]];guarded,off=u.make_job(p,r,win._residual_tap);x,y=off
    ok('conservative protection from true page geometry',guarded['protect'][64-y,61-x] and not guarded['support'][64-y,61-x])
    p.protected_boxes=[]
    with patch.object(mm,'managed_models',return_value=d/'missing'):
        try:u.check_models()
        except ValueError:ok('missing models fail closed',True)
        else:raise AssertionError('missing models permitted')
    # Exercise the entire UI command, modal, native child worker, display toggles, user navigation.
    action={'ok':False,'err':None,'tmp':None,'count':None}
    guardtimer=QTimer();guardtimer.setInterval(40)
    def inspect():
        dialog=next((v for v in QApplication.topLevelWidgets() if isinstance(v,u.ReviewDialog) and v.isVisible()),None)
        if dialog is None or not dialog._done:return
        guardtimer.stop()
        try:
            assert dialog.marks is not None,dialog.status.text()
            action.update(ok=True,tmp=dialog.tmp.name,count=int(dialog.marks.sum()))
            dialog.modes['source'].click();assert dialog.modes['source'].isChecked()
            dialog.modes['first'].click();dialog.modes['marks'].click();assert dialog.modes['marks'].isChecked()
            if os.environ.get('NEON_0935_SCREENSHOT'):dialog.grab().save(str(temp/'review-dialog.png'))
            dialog.edit.click()
        except Exception as exc:action['err']=str(exc);dialog.reject()
    guardtimer.timeout.connect(inspect);guardtimer.start()
    info=[]
    with patch.object(QMessageBox,'information',side_effect=lambda _,title,msg,*args:info.append(msg) or QMessageBox.StandardButton.Ok):
        win.open_residual_review()
    guardtimer.stop()
    ok('real worker and all three views',action['ok'] and not action['err'] and not info)
    ok('private worker scratch cleaned',action['tmp'] and not Path(action['tmp']).exists())
    ok('human correction starts brush only',win.tool_combo.currentData()=='brush' and not win.approve.isChecked() and win.tabs.currentIndex()==1)
    ok('diagnosis and navigation never mutate region, undo, dirty',r.__dict__==region_state and len(win.undo)==undo_n and win.dirty==dirty)
    ok('export identical after highlights',exact_export(p)==before and path.read_bytes()==source and rgbhash(p.image)==basehash)
    # Real explicit stroke changes a draft, not the current export. Deliberate approval and real undo tested.
    win.paint_mask(0,r.region_id,[[64,76],[67,78]],False)
    ok('one explicit manual stroke added, old approval retained',len(r.mask_strokes)==2 and not r.approved and r.saved_approved is not None and exact_export(p)==before)
    with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
        win.approve.setChecked(True);win.apply_region()
    ok('manual confirm changes exported pixels',r.approved and exact_export(p)!=before)
    win.view.setFocus();win.undo_action()
    ok('undo restores prior export',exact_export(p)==before)
    ok('input file and original pixels still intact',path.read_bytes()==source and rgbhash(p.image)==basehash)
    win.reg_list.setCurrentRow(0)
    target=win.pages[win.idx].regions[0];win.kind.setCurrentText('Звук')
    with patch.object(QMessageBox,'information',side_effect=lambda _,title,msg,*args:info.append(msg) or QMessageBox.StandardButton.Ok):
        win.open_residual_review()
    ok('uncommitted unsafe kind rejected',info and 'известным типом' in info[-1] and target.kind=='Реплика')
    # Direct isolated child with mismatched pinned weights must not produce an empty success.
    from residual_worker import main_worker
    neg=d/'bad';neg.mkdir();np.savez(neg/'inputs.npz',**inp)
    for n in u.MODEL_NAMES:(neg/n).write_bytes(b'wrong weight')
    rc=main_worker([str(neg),str(neg)])
    ok('bad model identity produces no mask',rc==2 and not (neg/'marks.npy').exists() and json.loads((neg/'result.json').read_text('utf8'))['reason']=='model_hash')
    # Actual cancellation path, no GUI/worker state left alive, files removed.
    dlg=u.ReviewDialog(inp,u.check_models(),win);QTimer.singleShot(100,dlg.reject);dlg.exec()
    ok('cancel kills isolated worker and frees scratch',dlg.tmp is None and dlg.proc.state()==dlg.proc.ProcessState.NotRunning)
    dlg.deleteLater()
 report={'checks':results,'count':len(results),'real_child_count_on_clean_fixture':action['count'],'source_and_export_unchanged':True}
 (temp/'residual0935-smoke.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
 print(f'PASS {len(results)} release/safety checks',flush=True)
 return 0
