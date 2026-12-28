"""Offline regression: explicit brush boundaries, region-specific Retry and preview isolation."""
import tempfile,hashlib,zipfile,io,copy
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PIL import Image,ImageDraw
from PySide6.QtWidgets import QApplication,QMessageBox
import editor_core as ec,smart_cleaner as sc
def run(win):
 rng=np.random.default_rng(349846);base=np.zeros((47,83),bool);base[16:28,17:39]=1
 wider=base.copy();wider[12:16,17:37]=1
 extra=wider&~base
 weak=sc._added_support(base,wider,{'CTM':extra,'CTD':np.zeros_like(base)})
 assert weak['added']==80 and weak['direct']==80 and weak['corroborated']==0 and not sc._supported(weak)
 assert sc._supported(sc._added_support(base,wider,{'CTD':extra,'SAM':extra}))
 # Blind threshold coverage: disjoint direct detections must not act as two
 # votes; genuine near-boundary agreement is allowed, independent of color.
 for i in range(32):
  idx=rng.permutation(np.flatnonzero(extra));det=np.zeros_like(base);det.flat[idx[:46]]=True
  assert not sc._supported(sc._added_support(base,wider,{'CTM':det,'SAM':det}))
  det.flat[idx[46:60]]=True
  assert sc._supported(sc._added_support(base,wider,{'CTD':det,'SAM':det}))
  assert not sc._supported(sc._added_support(base,wider,{'CTM':det}))
  assert sc._supported(sc._added_support(base,base,{}))
 print('Incremental fringe: exact, 32 blind positive/negative controls PASS')
 with tempfile.TemporaryDirectory(prefix='neon934-') as td,patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes),patch.object(QMessageBox,'information',return_value=QMessageBox.StandardButton.Ok):
  td=Path(td);a=rng.integers(10,220,(170,360,3),dtype=np.uint8);f=td/'pic.png';Image.fromarray(a).save(f)
  for bg in ('white','black'):
   pg=ec.open_source(f)[0];r=ec.Region([26,19,335,145],'Да',background=bg,mask_model='manual',cleanup_model='adaptive',size=21,outline=True,mask_strokes=[{'points':[[54,66],[118,71]],'radius':5,'erase':False}]);pg.regions=[r]
   win.load(str(f),[pg]);win.reg_list.setCurrentRow(0);win.approve.setChecked(True);win.apply_region();assert r.approved and r.approved_patch
   before=ec.render_page(pg)[0].tobytes();clean0=ec.render_page(pg,preview=True,mode='clean')[0].tobytes()
   s=copy.deepcopy(r.mask_strokes);win.retry_smart()
   assert (win.mask_model.currentData(),win.background.currentText())==('manual',bg)
   win.apply_region();assert r.approved and r.mask_strokes==s
   assert clean0==ec.render_page(pg,preview=True,mode='clean')[0].tobytes()
   zp=td/(bg+'.zip');ec.export_zip([pg],zp)
   with zipfile.ZipFile(zp) as z:assert Image.open(io.BytesIO(z.read('001.png'))).convert('RGB').tobytes()==before
  pg=ec.open_source(f)[0];r=ec.Region([10,10,140,110],'Да',cleanup_model='smart_adaptive',mask_model='hybrid');r2=ec.Region([200,15,330,128],'Нет',cleanup_model='smart_adaptive',mask_model='hybrid');pg.regions=[r,r2]
  win.load(str(f),[pg]);win.reg_list.setCurrentRow(0)
  # Deterministic plan feeding real cache/approval dispatch. With no weights
  # preview shows a mask only; it is not allowed to render or freeze a result.
  def plan(crop,context,protection,expand,_options):
   aa,roi,pr,sl=sc.ac._source_context(crop,context,protection);m=np.zeros_like(roi);loc=m[sl];loc[5:15,10:22]=True
   return aa,sl,m,None,{'route':'neural','models':['CTM','CTD'],'fallback':False,'protected_clip':0}
  with patch.object(sc.ac,'plan',side_effect=plan),patch.object(sc,'_backends',return_value=[]):
   note=[];ids=set();_,err=ec.render_page(pg,preview=True,mode='mask',notices=note,rendered_ids=ids)
   assert not err and len(ids)==2 and any('Предварительная базовая маска' in n for n in note)
   keys=list(pg._restore_cache);assert len(keys)==2 and all(k[1] for k in keys)
   _,err=ec.render_page(pg,preview=True,mode='clean');assert len(err)==2 and not r.approved_patch
   win.retry_smart();assert len(pg._restore_cache)==1 and next(iter(pg._restore_cache))[-1]==r2.region_id
   # Deliberately pending (uncommitted) manual setting must not be changed.
   win.mask_model.setCurrentIndex(win.mask_model.findData('manual'));win.retry_smart();assert win.mask_model.currentData()=='manual'
 print('Exact manual +/- ZIP, Lite distinct preview cannot authorize clean, local Retry PASS')
 return 0
if __name__=='__main__':
 from manga_studio import Window
 app=QApplication.instance() or QApplication([]);raise SystemExit(run(Window()))
