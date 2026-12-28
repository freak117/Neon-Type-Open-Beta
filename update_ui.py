from __future__ import annotations
import ctypes,json,os,shutil,subprocess,sys
from pathlib import Path
from threading import Event
from PySide6.QtCore import QThread,Signal,QTimer,Qt
from PySide6.QtWidgets import QMessageBox,QProgressDialog
import model_manager as mm
import update_core as uc

class CheckThread(QThread):
    result=Signal(object,str)
    def __init__(self,url,current,parent):
        super().__init__(parent);self.url=url;self.current=current
    def run(self):
        try:self.result.emit(uc.check(self.url,self.current),"")
        except Exception as e:self.result.emit(None,type(e).__name__)

class DownloadThread(QThread):
    progress=Signal(object)
    result=Signal(bool,str)
    def __init__(self,manifest,dest,parent):
        super().__init__(parent);self.m=manifest;self.dest=dest;self.cancel=Event()
    def run(self):
        try:
            mm.fetch(self.m["url"],self.dest,self.m["size"],self.m["sha256"],self.cancel,self.progress.emit)
            self.result.emit(True,"")
        except mm.Cancelled:self.result.emit(False,"Загрузка остановлена")
        except Exception as e:self.result.emit(False,type(e).__name__)

class UpdateController:
    def __init__(self,window,button,current):
        self.window=window;self.button=button;self.current=current;self.manifest=None;self.checker=None;self.downloader=None
        self.url=uc.feed(mm.HERE)
        button.clicked.connect(self.clicked)
        if self.url:QTimer.singleShot(2000,lambda:self.check(False))
        else:button.setToolTip("Сервер обновлений ещё не подключён")
    def check(self,interactive):
        if not self.url:
            if interactive:QMessageBox.information(self.window,"Neon Type","Механизм обновлений готов. Адрес сервера будет добавлен перед публичным релизом.")
            return
        if self.checker:return
        self.button.setText("Проверка…")
        self.checker=CheckThread(self.url,self.current,self.window)
        self.checker.result.connect(lambda m,err:self.checked(m,err,interactive))
        self.checker.finished.connect(self.check_finished)
        self.checker.start()
    def check_finished(self):self.checker=None
    def checked(self,m,err,interactive):
        self.manifest=m
        self.button.setText("↑ Обновить" if m else "Обновления")
        self.button.setProperty("primary",bool(m));self.button.style().unpolish(self.button);self.button.style().polish(self.button)
        mm.log("update_check",status="error" if err else "available" if m else "latest",error=err)
        if interactive and (err or not m):
            QMessageBox.information(self.window,"Neon Type","Не удалось проверить обновления. Попробуйте позже." if err else "Установлена последняя версия.")
        self.button.setToolTip("Доступна версия "+m["version"] if m else "Проверить обновления")
    def clicked(self):
        if not self.manifest:self.check(True);return
        if self.downloader:return
        m=uc.verify(self.manifest,self.current)
        if not m:return
        if QMessageBox.question(self.window,"Обновить Neon Type",f'Доступна версия {m["version"]} ({m["size"]/2**20:.0f} МБ).\nБудет сохранена резервная копия программы. Модели и проекты не удаляются.\nСкачать и обновить?')!=QMessageBox.StandardButton.Yes:return
        if not self.window.confirm_switch():return
        if not getattr(sys,"frozen",False):QMessageBox.information(self.window,"Neon Type","Обновления запускаются только из готового EXE.");return
        cache=mm.storage_root()/"updates";cache.mkdir(parents=True,exist_ok=True)
        if shutil.disk_usage(cache).free<m["size"]+512*1024**2:
            QMessageBox.warning(self.window,"Neon Type","Недостаточно места для загрузки обновления.");return
        dest=cache/("NeonType_Setup_"+m["version"]+".exe")
        diag=QProgressDialog("Загрузка обновления…","Отменить",0,100,self.window);diag.setWindowModality(Qt.WindowModality.WindowModal);diag.setAutoClose(False);diag.setAutoReset(False);diag.setValue(0)
        self.downloader=DownloadThread(m,dest,self.window)
        self.downloader.progress.connect(lambda n:diag.setValue(int(100*n/m["size"])))
        self.downloader.result.connect(lambda ok,msg:self.downloaded(ok,msg,m,dest,cache,diag))
        self.downloader.finished.connect(self.download_finished);diag.canceled.connect(self.downloader.cancel.set)
        self.downloader.start();diag.show()
    def download_finished(self):self.downloader=None
    def downloaded(self,ok,msg,m,dest,cache,diag):
        diag.close()
        if not ok:
            mm.log("update_download",status="error",error=msg if msg.isascii() else "Cancelled")
            QMessageBox.information(self.window,"Neon Type","Обновление не установлено. Текущая версия не изменена.");return
        if not self.window.confirm_switch():return
        try:
            helper=mm.HERE/"NeonTypeUpdater.exe"
            if not helper.is_file():raise RuntimeError("Updater helper missing")
            copy=cache/"NeonTypeUpdater.exe";shutil.copy2(helper,copy)
            job=cache/"update_job.json"
            job.write_text(json.dumps({"app":str(Path(sys.executable).resolve().parent),"backups":str(cache/"backups"),"manifest":m,"installer":str(dest),"current":self.current,"pid":os.getpid()}),encoding="utf-8")
            env=os.environ.copy();env["PYINSTALLER_RESET_ENVIRONMENT"]="1"
            if self.downloader:self.downloader.wait(2000)
            if os.name=="nt":ctypes.windll.kernel32.SetDllDirectoryW(None)
            try:subprocess.Popen([str(copy),str(job)],cwd=str(cache),env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            finally:
                if os.name=="nt" and getattr(sys,"_MEIPASS",None):ctypes.windll.kernel32.SetDllDirectoryW(str(sys._MEIPASS))
            mm.log("update_dispatch",status="ok")
            # confirm_switch() just succeeded. Avoid a second prompt for the same approved exit.
            self.window.dirty=False;self.window.close()
        except Exception as e:
            mm.log("update_dispatch",status="error",error=type(e).__name__)
            QMessageBox.warning(self.window,"Neon Type","Не удалось запустить обновление. Текущая версия сохранена.")

