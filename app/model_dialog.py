"""First-run wizard and model installation dialog."""
from pathlib import Path
from threading import Event
from PySide6.QtCore import QThread,Signal,Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QRadioButton,QComboBox,
    QCheckBox,QPushButton,QProgressBar,QLineEdit,QFileDialog,QMessageBox,QFrame)
import model_manager as mm

def human(n):return f"{n/2**30:.2f} ГБ" if n>=2**30 else f"{n/2**20:.0f} МБ"

class Installer(QThread):
    progress=Signal(object,object)
    status=Signal(str)
    outcome=Signal(bool,str)
    def __init__(self,keys,root,kind):
        super().__init__();self.keys=keys;self.root=root;self.kind=kind;self.cancel=Event()
    def run(self):
        try:
            mm.install(self.keys,self.root,self.kind,self.cancel,self.progress.emit,self.status.emit)
            self.outcome.emit(True,"Выбранные модели установлены.")
        except mm.Cancelled:self.outcome.emit(False,"Загрузка остановлена. Можно продолжить позже.")
        except Exception as e:
            # no raw URL/path/traceback shown; record only safe technical type in log.
            msg=str(e) if isinstance(e,RuntimeError) and str(e).startswith(("Недостаточно","PyTorch","OCR","Проверка","Библиотеки","Downloaded","Unexpected")) else type(e).__name__
            self.outcome.emit(False,"Не удалось завершить установку: "+msg)

class ModelDialog(QDialog):
    def __init__(self,parent=None,hw=None):
        super().__init__(parent);self.setWindowTitle("Neon Type · Настройка моделей")
        self.setMinimumWidth(700);self.setFont(QFont("Segoe UI",10));self.setStyleSheet("""
        QDialog {background:#232529;color:#e8e3da;}
        QLabel {color:#e8e3da;}
        QRadioButton,QCheckBox {color:#e8e3da;spacing:9px;padding:4px;}
        QRadioButton:disabled,QCheckBox:disabled {color:#a7a5a1;}
        QComboBox,QLineEdit {background:#191b1e;color:#e8e3da;border:1px solid #494b4e;border-radius:5px;padding:7px;}
        QPushButton {background:#343638;color:#e8e3da;border:1px solid #535456;border-radius:6px;padding:8px 18px;}
        QPushButton[primary="true"] {background:#d4b17b;color:#201c17;font-weight:600;}
        QPushButton:disabled {color:#777;background:#292b2e;}
        QProgressBar {border:1px solid #3e4043;background:#1a1b1e;color:#e8e3da;border-radius:5px;text-align:center;}
        QProgressBar::chunk {background:#d4b17b;border-radius:4px;}
        """);self.worker=None;self.hw=hw or mm.hardware();self.kind=mm.runtime_kind(self.hw)
        self.recommend=mm.recommended(self.hw);outer=QVBoxLayout(self)
        heading=QLabel("Подготовим Neon Type к работе");heading.setStyleSheet("font-size:22px;font-weight:700");outer.addWidget(heading)
        gpu=(self.hw.get("gpu") or {}).get("name","CPU / без поддерживаемой CUDA")
        ram=self.hw.get("ram",0);vram=(self.hw.get("gpu") or {}).get("vram",0)
        self.hardware=QLabel(f"{gpu} · RAM {ram:g} ГБ"+(f" · VRAM {vram/1024:.1f} ГБ" if vram else ""))
        self.hardware.setWordWrap(True);outer.addWidget(self.hardware)
        intro=QLabel("Выберите комплект или отдельные модели. Все необходимые библиотеки установятся автоматически. После установки интернет для локальной обработки не нужен.")
        intro.setWordWrap(True);outer.addWidget(intro)
        row=QHBoxLayout();self.auto=QRadioButton("Автоматический набор");self.manual=QRadioButton("Ручной выбор");self.auto.setChecked(True);row.addWidget(self.auto);row.addWidget(self.manual);row.addStretch();outer.addLayout(row)
        self.profile=QComboBox()
        for key in mm.PROFILES:
            self.profile.addItem(mm.PROFILE_NAMES[key]+(" · рекомендован" if key==self.recommend else ""),key)
        self.profile.setCurrentIndex(self.profile.findData(self.recommend));outer.addWidget(self.profile)
        self.checks={}
        for key,item in mm.CATALOG.items():
            n=sum(f["bytes"] for f in item["files"])
            checkbox=QCheckBox(f'{item["title"]}  ·  {item["description"]}  ·  {human(n)}')
            checkbox.setToolTip(item['version']);checkbox.setText(checkbox.text()+(' · установлен' if mm.installed(key) else ''))
            self.checks[key]=checkbox;outer.addWidget(checkbox);checkbox.toggled.connect(self.refresh)
        pathrow=QHBoxLayout();self.path=QLineEdit(str(mm.storage_root()));self.browse=QPushButton("Выбрать папку")
        self.browse.clicked.connect(self.choose_folder);pathrow.addWidget(self.path,1);pathrow.addWidget(self.browse);outer.addWidget(QLabel("Папка локальных моделей и библиотек"));outer.addLayout(pathrow)
        self.use_existing=QPushButton("Подключить готовую папку Data без загрузки")
        self.use_existing.setToolTip("Только выбрать уже установленные модели. Файлы Data не изменятся.")
        self.use_existing.clicked.connect(self.use_existing_data);outer.addWidget(self.use_existing)
        self.summary=QLabel();self.summary.setWordWrap(True);outer.addWidget(self.summary)
        self.progress=QProgressBar();self.progress.setRange(0,100);self.progress.setValue(0);outer.addWidget(self.progress)
        self.message=QLabel("Загрузки начнутся только после нажатия «Далее».");self.message.setWordWrap(True);outer.addWidget(self.message)
        bottom=QHBoxLayout();self.skip=QPushButton("Позже");self.skip.clicked.connect(self.defer)
        self.cancel=QPushButton("Остановить");self.cancel.clicked.connect(self.stop);self.cancel.setEnabled(False)
        self.next=QPushButton("Далее");self.next.setProperty("primary",True);self.next.clicked.connect(self.start)
        bottom.addWidget(self.skip);bottom.addStretch();bottom.addWidget(self.cancel);bottom.addWidget(self.next);outer.addLayout(bottom)
        self.profile.currentIndexChanged.connect(self.apply_profile);self.auto.toggled.connect(self.apply_profile);self.manual.toggled.connect(self.apply_profile)
        self.path.textChanged.connect(self.refresh);self.apply_profile()
    def keys(self):return [k for k,v in self.checks.items() if v.isChecked()]
    def apply_profile(self,*args):
        auto=self.auto.isChecked();self.profile.setEnabled(auto)
        if auto:
            selected=mm.PROFILES[self.profile.currentData()]
            for key,box in self.checks.items():
                box.blockSignals(True);box.setChecked(key in selected);box.blockSignals(False)
        self.checks["rapid"].setChecked(True)
        for k,box in self.checks.items():box.setEnabled(not auto and k!="rapid")
        self.refresh()
    def choose_folder(self):
        p=QFileDialog.getExistingDirectory(self,"Папка моделей",self.path.text())
        if p:self.path.setText(p)
    def use_existing_data(self):
        if self.worker:return
        root=Path(self.path.text()).expanduser()
        if not (root/"models").is_dir():
            p=QFileDialog.getExistingDirectory(self,"Выберите готовую Data с подпапкой models",str(root))
            if not p:return
            root=Path(p)
        if not (root/"models").is_dir() or not any((root/"models"/f["path"]).is_file() for entry in mm.CATALOG.values() for f in entry["files"]):
            self.message.setText("В папке не найдены модели Neon Type. Настройки не изменены.");return
        mm.save_settings(storage=str(root.resolve()),storage_mode="manual",configured=True,
                         runtime="cuda" if (root/"runtime-cuda"/"python.exe").is_file() else "cpu")
        self.accept()
    def refresh(self,*args):
        if not hasattr(self,"summary"):return
        keys=self.keys();n=sum(f["bytes"] for k in keys for f in mm.CATALOG[k]["files"])
        needs=any(mm.CATALOG[k]["runtime"]!="builtin" for k in keys)
        extra=(" · дополнительно локальная среда (резерв до 12 ГБ на диске)" if self.kind=="cuda" else " · дополнительно локальная среда (резерв до 5 ГБ на диске)") if needs else ""
        statuses={k:mm.model_status(k) for k in keys};ready=sum(v=="ready" for v in statuses.values())
        corrupt=[mm.CATALOG[k]["title"] for k,v in statuses.items() if v=="corrupt"]
        self.summary.setText(f"Модели: {human(n)}{extra}. Уже доступно: {ready}/{len(keys)}. "+("GPU CUDA" if self.kind=="cuda" else "CPU")+("\nПовреждены: "+", ".join(corrupt)+". Нажмите «Далее» для восстановления." if corrupt else ""))
        if hasattr(self,"next"):self.next.setEnabled(bool(keys and self.path.text().strip()) and self.worker is None)
    def set_running(self,b):
        for w in (self.auto,self.manual,self.profile,self.path,self.browse,self.use_existing,self.skip):w.setEnabled(not b)
        for k,w in self.checks.items():w.setEnabled(not b and self.manual.isChecked() and k!="rapid")
        self.next.setEnabled(not b);self.cancel.setEnabled(b)
    def start(self):
        if self.worker or not self.keys():return
        self.set_running(True);self.progress.setRange(0,100);self.progress.setValue(0)
        self.worker=Installer(self.keys(),Path(self.path.text()),self.kind)
        self.worker.progress.connect(self.on_progress);self.worker.status.connect(self.on_status)
        self.worker.outcome.connect(self.on_outcome);self.worker.finished.connect(self.finished_worker)
        self.worker.start()
    def on_progress(self,n,total):self.progress.setRange(0,100);self.progress.setValue(int(100*n/max(total,1)))
    def on_status(self,text):
        self.message.setText(text)
        if not text.startswith("Загрузка:"):self.progress.setRange(0,0)
    def on_outcome(self,ok,msg):
        self.message.setText(msg);self.progress.setRange(0,100)
        if ok:self.progress.setValue(100);self.next.setText("Готово")
        self.completed=ok
    def finished_worker(self):
        self.worker=None;self.set_running(False);self.apply_profile()
        if getattr(self,"completed",False):
            self.next.clicked.disconnect(self.start);self.next.clicked.connect(self.accept);self.next.setEnabled(True);self.skip.setEnabled(False)
    def stop(self):
        if self.worker:self.worker.cancel.set();self.message.setText("Останавливаем…")
    def defer(self):
        mm.defer_setup();mm.log("model_setup",status="skipped");self.reject()
    def reject(self):
        if self.worker:
            self.stop();return
        super().reject()
    def closeEvent(self,e):
        if self.worker:
            self.stop();e.ignore()
        else:super().closeEvent(e)

