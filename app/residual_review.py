"""0.1.0: opt-in, local, diagnostic-only preview. Not called by render/export or batch operations."""
from __future__ import annotations
from pathlib import Path
import json,sys,tempfile
import numpy as np
from PIL import Image
from PySide6.QtCore import Qt,QProcess,QProcessEnvironment,QTimer,QSignalBlocker
from PySide6.QtGui import QPixmap,QImage
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QGraphicsScene,QGraphicsView,QMessageBox
import editor_core as ec
import model_manager as mm

MODEL_NAMES=('comictextdetector.pt.onnx','comic-text-mask.onnx')
ROLES={'Реплика','Мысли','Мысль','Повествование','Название'}
def permitted(r):
    return r.kind in ROLES and not any(str(t).lstrip().casefold().startswith(('[звук]','[sfx]')) for t in (r.text,r.source_text))
def fingerprint(p,r):
    # No project state is modified to maintain this tag.
    peers=ec.protected_regions(p,r)
    q=(id(p),id(p.image),r.region_id,tuple(r.box),r.kind,r.text,r.source_text,r.color,r.background,r.cleanup_model,r.mask_model,r.mask_expand,r.two_pass,r.force,
       json.dumps(r.polygon),json.dumps(r.mask_strokes),tuple((tuple(o.box),json.dumps(o.polygon)) for o in peers))
    return q
def check_models():
    root=mm.managed_models()
    missing=[n for n in MODEL_NAMES if not (root/n).is_file()]
    if missing:raise ValueError("Для подсветки нужны локальные модели Comic Text Detector и Comic Text Mask. Выберите папку Data с установленными моделями в разделе «Модели». Ничего не загружено и не изменено.")
    return root
def make_job(p,r,tap):
    if not permitted(r):raise ValueError("Для звуков, плашек и спорных областей подсветка отключена.")
    b,cap,first,used=tap
    l,t,rr,dd=cap;x,y,e,d=b
    if not (0<=l<=x<e<=rr<=p.image.width and 0<=t<=y<d<=dd<=p.image.height) or (e-x)*(d-y)>350000 or max(e-x,d-y)>2048:
        raise ValueError("Проверьте меньшую область (до 350 тысяч пикселей).")
    orig=np.asarray(p.image.crop(cap).convert('RGB')).copy()
    f=np.asarray(first.convert('RGB')).copy()
    if orig.shape!=f.shape or used.shape!=(d-y,e-x):raise ValueError("Не совпадают размеры предпросмотра.")
    inside=np.zeros(orig.shape[:2],bool)
    inside[y-t:d-t,x-l:e-l]=(used>0)&(ec.shape_mask(r,b)>0)
    protected=np.zeros_like(inside)
    for o in ec.protected_regions(p,r):
        ox,oy,oe,od=o.box;a=max(l,ox);c=max(t,oy);k=min(rr,oe);z=min(dd,od)
        if a<k and c<z:protected[c-t:z-t,a-l:k-l]=True
    inside&=~protected
    if not inside.any():raise ValueError("После исключения защищённых участков нет разрешённой маски для проверки.")
    return dict(source=orig,first=f,support=inside,protect=protected,box=np.array([x-l,y-t,e-l,d-t],dtype=np.int32)),(l,t)
def current_row(win):
    j=win.reg_list.currentRow()
    if win.busy or not win.pages or not 0<=j<len(win.pages[win.idx].regions):raise ValueError("Выберите отдельную реплику в списке областей.")
    p=win.pages[win.idx];r=p.regions[j]
    if win.editor_page is not p or win.editor_region_id!=r.region_id or not permitted(r) or win.kind.currentText()!=r.kind:
        raise ValueError("Подсветка доступна только для выбранного текстового фрагмента с известным типом. Звуки, рисунки, плашки и спорные области не обрабатываются.")
    return j,p,r
def pending(win,r):
    # An ordinary preview refresh would replace any uncommitted inspector fields.
    fields=[(win.text.toPlainText(),r.text),(win.source_text.toPlainText(),r.source_text),(win.kind.currentText(),r.kind),(win.align.currentText(),r.align),
        (win.valign.currentData(),r.valign),(win.size_mode.currentData(),r.size_mode),(win.size.value(),r.size),(win.color.currentData(),r.color),
        (win.background.currentText(),r.background),(win.cleanup_model.currentData(),r.cleanup_model),(win.mask_model.currentData(),r.mask_model),
        (win.mask_expand.value(),r.mask_expand),(win.two_pass.isChecked(),r.two_pass),(win.ocr_model.currentData(),r.ocr_model),(win.fontvalue,r.font),
        (win.bold.isChecked(),r.bold),(win.italic.isChecked(),r.italic),(win.underline.isChecked(),r.underline),(win.outline.isChecked(),r.outline),
        (win.glow.isChecked(),r.glow),(win.glow_color,r.glow_color),(win.glow_radius,r.glow_radius),(win.force.isChecked(),r.force),(win.approve.isChecked(),r.approved)]
    return any(a!=b for a,b in fields)
def open_review(win):
    try:
        j,p,r=current_row(win);models=check_models()
        if pending(win,r):raise ValueError("В инспекторе есть неприменённые настройки. Примените их как черновик или отмените перед проверкой. Настройки не изменены.")
        key=fingerprint(p,r)
        if getattr(win,'_residual_key',None)!=key or getattr(win,'_residual_tap',None) is None:
            # Standard clean preview (same backend/settings), not a new restoration method.
            win.set_preview_mode('clean')
        if getattr(win,'_residual_key',None)!=key or getattr(win,'_residual_tap',None) is None:
            raise ValueError("Для этой области нет успешного чистого предпросмотра. Проверьте маску, размер и предупреждения. Проверка не выполнена.")
        inputs,offset=make_job(p,r,win._residual_tap)
        dlg=ReviewDialog(inputs,models,win)
        try:
            if dlg.exec()==QDialog.DialogCode.Accepted and dlg.edit_point is not None:
                j2,p2,r2=current_row(win)
                if j2!=j or p2 is not p or r2 is not r or fingerprint(p,r)!=key:raise ValueError("Область изменилась. Выполните проверку заново.")
                enter_editor(win,r,offset,dlg.edit_point)
        finally:dlg.shutdown();dlg.deleteLater()
    except Exception as exc:
        QMessageBox.information(win,"Проверка остатков",str(exc))
def enter_editor(win,r,offset,point):
    # Navigation only. No suggested pixels are transferred to brush or approval.
    win.tabs.setCurrentIndex(1)
    with QSignalBlocker(win.approve):win.approve.setChecked(False)
    win.select_tool_mode('brush')
    scale=win.view.transform().m11()
    if scale<1.6:win.view.scale(1.6/max(.001,scale),1.6/max(.001,scale));win.update_zoom()
    win.view.centerOn(offset[0]+point[0],offset[1]+point[1])
    win.statusBar().showMessage("Уточните маску кистью или смените метод. Проверьте черновик; метки ничего не стирают. Ctrl+Z отменяет ручное изменение.",16000)
class ReviewDialog(QDialog):
    def __init__(self,inputs,models,parent=None):
        super().__init__(parent)
        self.inputs=inputs;self.models=Path(models);self.marks=None;self.edit_point=None;self._closing=False;self._done=False
        self.setWindowTitle("Остатки текста · экспериментальная проверка")
        self.resize(820,570);outer=QVBoxLayout(self)
        self.status=QLabel("Проверяется чистый фон…");self.status.setWordWrap(True);outer.addWidget(self.status)
        msg=QLabel("Подсветка показывает, где стоит посмотреть, а не что нужно стирать. На настоящих остатках точность не установлена. Ничего не меняется в странице и экспорте.");msg.setWordWrap(True);outer.addWidget(msg)
        bar=QHBoxLayout();outer.addLayout(bar);self.modes={}
        for mode,label in [('source','Оригинал'),('first','После клина'),('marks','Подсветка')]:
            b=QPushButton(label);b.setCheckable(True);b.clicked.connect(lambda _,m=mode:self.display(m));bar.addWidget(b);self.modes[mode]=b
        self.modes['marks'].setEnabled(False);bar.addStretch()
        for label,op in [('−',.8),('+',1.25),('Вписать',0)]:
            b=QPushButton(label);bar.addWidget(b);b.clicked.connect(lambda _,k=op:self.zoom(k))
        self.view=QGraphicsView();self.scene=QGraphicsScene(self);self.view.setScene(self.scene);self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag);outer.addWidget(self.view,1)
        bottom=QHBoxLayout();outer.addLayout(bottom);self.edit=QPushButton("Уточнить вручную");self.edit.setEnabled(False);self.edit.clicked.connect(self.pick_edit);bottom.addWidget(self.edit);bottom.addStretch()
        self.close_btn=QPushButton("Закрыть");self.close_btn.clicked.connect(self.reject);bottom.addWidget(self.close_btn)
        self.tmp=None;self.proc=QProcess(self);self.timer=QTimer(self);self.timer.setSingleShot(True)
        self.proc.finished.connect(self.finished_job);self.proc.errorOccurred.connect(self.process_error);self.timer.timeout.connect(self.timeout)
        self.display('first');QTimer.singleShot(0,self.start)
    def zoom(self,k):
        if not k:self.view.fitInView(self.scene.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)
        elif .05<self.view.transform().m11()*k<30:self.view.scale(k,k)
    def display(self,mode):
        if mode=='marks' and self.marks is None:return
        a=self.inputs['source' if mode=='source' else 'first']
        if mode=='marks':
            a=a.copy();a[self.marks]=((a[self.marks].astype('i2')*1+np.array([255,132,28])*3)//4).astype('u1')
        h,w=a.shape[:2];raw=np.ascontiguousarray(a).tobytes();pix=QPixmap.fromImage(QImage(raw,w,h,3*w,QImage.Format.Format_RGB888).copy())
        self.scene.clear();self.scene.addPixmap(pix);self.scene.setSceneRect(0,0,w,h)
        for k,b in self.modes.items():b.setChecked(k==mode)
    def start(self):
        if self._closing:return
        self.zoom(0)
        try:
            self.tmp=tempfile.TemporaryDirectory(prefix='neon-review-');wd=Path(self.tmp.name)
            np.savez(wd/'inputs.npz',**self.inputs)
            env=QProcessEnvironment.systemEnvironment()
            for k,v in {'CUDA_VISIBLE_DEVICES':'-1','OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1','OPENCV_OPENCL_RUNTIME':'disabled','PYTHONDONTWRITEBYTECODE':'1'}.items():env.insert(k,v)
            self.proc.setProcessEnvironment(env)
            args=['--residual-review-worker',str(wd),str(self.models)]
            if not getattr(sys,'frozen',False):args=['-B',str(Path(__file__).resolve().parents[1] / 'manga_studio.py')]+args
            self.proc.setProgram(sys.executable);self.proc.setArguments(args);self.proc.setWorkingDirectory(str(wd));self.proc.start();self.timer.start(90000)
        except Exception:self.fail("Не удалось запустить локальную проверку.")
    def fail(self,message):
        if self._closing:return
        self._done=True;self.timer.stop();self.status.setText(message+" Метки не получены. Страница не изменена.");self.edit.setEnabled(False)
    def timeout(self):
        self.fail("Истекло время проверки.");self.proc.kill()
    def process_error(self,err):
        if not self._done:self.fail("Фоновая проверка недоступна или прервана.")
    def finished_job(self,exitcode,status):
        if self._closing or self._done:return
        self.timer.stop()
        try:
            wd=Path(self.tmp.name)
            data=json.loads((wd/'result.json').read_text('utf8'))
            if exitcode!=0 or status!=QProcess.ExitStatus.NormalExit or data.get('status')!='ok':
                reason=data.get('reason');self.fail({"model_hash":"Установленная модель не совпала с проверенной версией.","model_missing":"Не найдена нужная локальная модель."}.get(reason,"Не удалось проверить эту область."));return
            m=np.load(wd/'marks.npy',allow_pickle=False);allowed=self.inputs['support']&~self.inputs['protect']
            if m.dtype!=np.bool_ or m.shape!=allowed.shape or np.any(m&~allowed) or int(m.sum())!=data.get('count'):raise ValueError('invalid')
            self.marks=m;self._done=True;self.modes['marks'].setEnabled(True);self.display('marks')
            n=int(m.sum())
            self.status.setText((f"Подозрительные пиксели: {n}. Сравните с оригиналом и чистым фоном." if n else "Подозрительных пикселей не отмечено. Это не гарантия чистого фона."))
            self.edit.setEnabled(True)
        except Exception:self.fail("Недействительный или неполный результат.")
    def pick_edit(self):
        if self.marks is None:return
        ys,xs=np.where(self.marks)
        if len(ys):
            i=int(np.argmin((ys-np.median(ys))**2+(xs-np.median(xs))**2));self.edit_point=(int(xs[i]),int(ys[i]))
        else:
            x,y,r,d=self.inputs['box'];self.edit_point=((int(x)+int(r))//2,(int(y)+int(d))//2)
        self.accept()
    def shutdown(self):
        self._closing=True;self.timer.stop()
        if self.proc.state()!=QProcess.ProcessState.NotRunning:
            self.proc.kill();self.proc.waitForFinished(3000)
        if self.tmp is not None:
            self.tmp.cleanup();self.tmp=None
    def done(self,code):
        self.shutdown();super().done(code)
