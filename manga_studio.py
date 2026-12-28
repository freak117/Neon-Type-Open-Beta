from __future__ import annotations
import copy,csv,json,sys,time
from pathlib import Path

# Source checkout: runtime modules and resources live together in app/.
# Frozen builds resolve these modules from the PyInstaller archive.
if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))
from PySide6.QtCore import Qt,QRectF,QSignalBlocker,QSize,QPointF,QRect,QUrl
from PySide6.QtGui import QPen,QColor,QImage,QPixmap,QKeySequence,QShortcut,QIcon,QDragEnterEvent,QFontDatabase,QPolygonF,QPainterPath,QPainter,QFont,QFontMetrics,QBrush,QPalette,QDesktopServices
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QHBoxLayout,QVBoxLayout,QLabel,QPushButton,QListWidget,
QGraphicsView,QGraphicsScene,QGraphicsRectItem,QGraphicsItem,QPlainTextEdit,QComboBox,QSpinBox,QCheckBox,QFileDialog,QMessageBox,
QSplitter,QFormLayout,QInputDialog,QToolBar,QScrollArea,QTabWidget,QProgressDialog,QColorDialog,QAbstractItemView,QLineEdit,QTextEdit,QProgressBar,QMenu,QListWidgetItem,QSizePolicy,QDialog,QStyledItemDelegate,QStyle,QButtonGroup,QToolButton)
from editor_core import *
from editor_core import _overlap, _intersect as _intersect_for_ui
import chapter_tools as ct
import model_manager as models_manager
from model_dialog import ModelDialog
from update_ui import UpdateController

class ImageView(QGraphicsView):
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.setScene(QGraphicsScene(self));self.start=None;self.drag=None;self.resize_state=None
        self.shape_points=[];self.shape_item=None;self.vertex_state=None;self.brush_state=None
        self.setMouseTracking(True);self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setBackgroundBrush(QColor('#151719'))
    def wheelEvent(self,e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            s=1.15 if e.angleDelta().y()>0 else 1/1.15
            if .08<self.transform().m11()*s<4:self.scale(s,s)
            self.owner.update_zoom();e.accept()
        else:super().wheelEvent(e)
    def _selected(self):
        if not self.owner.pages:return None
        j=self.owner.reg_list.currentRow();p=self.owner.pages[self.owner.idx]
        return (j,p.regions[j]) if 0<=j<len(p.regions) else None
    def _handle(self,p):
        selected=self._selected()
        if selected is None:return None
        j,r=selected
        if r.polygon:return None
        x1,y1,x2,y2=r.box;cx=(x1+x2)/2;cy=(y1+y2)/2
        scale=max(.01,self.transform().m11());tol=9/scale
        handles=[('nw',x1,y1),('n',cx,y1),('ne',x2,y1),('e',x2,cy),('se',x2,y2),('s',cx,y2),('sw',x1,y2),('w',x1,cy)]
        near=[(abs(p.x()-x)+abs(p.y()-y),mode) for mode,x,y in handles if abs(p.x()-x)<=tol and abs(p.y()-y)<=tol]
        return (j,min(near)[1]) if near else None
    def _resize_box(self,p):
        j,mode,original=self.resize_state;x1,y1,x2,y2=original
        dx=p.x()-self.start.x();dy=p.y()-self.start.y()
        im=self.owner.pages[self.owner.idx].image;w,h=im.size
        if mode=='move':
            ww=x2-x1;hh=y2-y1;x1=max(0,min(w-ww,x1+dx));y1=max(0,min(h-hh,y1+dy));x2=x1+ww;y2=y1+hh
        else:
            if 'w' in mode:x1=max(0,min(x2-12,x1+dx))
            if 'e' in mode:x2=min(w,max(x1+12,x2+dx))
            if 'n' in mode:y1=max(0,min(y2-12,y1+dy))
            if 's' in mode:y2=min(h,max(y1+12,y2+dy))
        return [round(x1),round(y1),round(x2),round(y2)]
    def cancel_tool(self):
        if self.shape_item is not None:
            try:self.scene().removeItem(self.shape_item)
            except RuntimeError:pass
        self.shape_item=None;self.shape_points=[];self.vertex_state=None;self.brush_state=None

    def _point(self,p):
        im=self.owner.pages[self.owner.idx].image
        return [max(0,min(im.width,round(p.x()))),max(0,min(im.height,round(p.y())))]

    def _guide(self,points,closed=False,brush=False,erase=False):
        if self.shape_item is not None:
            try:self.scene().removeItem(self.shape_item)
            except RuntimeError:pass
        if not points:return
        path=QPainterPath(QPointF(*points[0]))
        if len(points)==1:path.lineTo(QPointF(points[0][0]+.01,points[0][1]))
        for pt in points[1:]:path.lineTo(QPointF(*pt))
        if closed:path.closeSubpath()
        pen=QPen(QColor(210,240,255,140) if erase else QColor(255,60,145,145) if brush else QColor("#78b5ff"))
        pen.setWidthF(2*self.owner.brush_radius.value() if brush else 2);pen.setCosmetic(not brush);pen.setCapStyle(Qt.PenCapStyle.RoundCap);pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        self.shape_item=self.scene().addPath(path,pen);self.shape_item.setZValue(100)

    def finish_polygon(self):
        if self.owner.tool_combo.currentData()!="polygon":return
        pts=list(self.shape_points)
        self.cancel_tool()
        if len(pts)>=3:self.owner.add_polygon(pts)
        else:self.owner.statusBar().showMessage("Нужно минимум три точки.",5000)

    def _special_press(self,e,p):
        tool=self.owner.tool_combo.currentData()
        if tool=="rect":return False
        pt=self._point(p);selected=self._selected()
        if tool=="polygon":
            if self.shape_points and len(self.shape_points)>=3 and math.dist(pt,self.shape_points[0])<10/max(.01,self.transform().m11()):
                self.finish_polygon();return True
            if len(self.shape_points)<128 and (not self.shape_points or self.shape_points[-1]!=pt):
                self.shape_points.append(pt);self._guide(self.shape_points)
            return True
        if selected is None:
            self.owner.select_at(*pt)
            self.owner.statusBar().showMessage("Выберите область, затем редактируйте.",4000)
            return True
        j,r=selected
        if tool=="vertices":
            pts=region_points(r);tol=11/max(.01,self.transform().m11())
            near=min(range(len(pts)),key=lambda i:math.dist(pt,pts[i]))
            if math.dist(pt,pts[near])<=tol:
                if e.modifiers() & Qt.KeyboardModifier.AltModifier:
                    if len(pts)>3:self.owner.commit_polygon(j,pts[:near]+pts[near+1:])
                    return True
                self.vertex_state=(j,near,pts);self._guide(pts,True);return True
            # Click an edge to insert a new vertex; drag the new point afterwards.
            def distance(a,b):
                ax,ay=a;bx,by=b;dx,dy=bx-ax,by-ay
                t=max(0,min(1,((pt[0]-ax)*dx+(pt[1]-ay)*dy)/max(1,dx*dx+dy*dy)))
                q=[round(ax+t*dx),round(ay+t*dy)]
                return math.dist(pt,q),q
            dist,i,q=min((dist,i,q) for i in range(len(pts)) for dist,q in [distance(pts[i],pts[(i+1)%len(pts)])])
            if dist<=tol and len(pts)<128:
                pts.insert(i+1,q);self.vertex_state=(j,i+1,pts);self._guide(pts,True)
            else:self.owner.select_at(*pt)
            return True
        if tool in ("brush","erase"):
            if not region_contains(r,*pt):
                self.owner.statusBar().showMessage("Кисть действует только внутри выбранного контура.",3000);return True
            self.brush_state=(j,r.region_id,[pt],tool=="erase");self._guide([pt],brush=True,erase=tool=="erase");return True
        return False

    def keyPressEvent(self,e):
        if e.key()==Qt.Key.Key_Escape:
            self.cancel_tool();return
        if e.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and self.owner.tool_combo.currentData()=="polygon":
            self.finish_polygon();return
        super().keyPressEvent(e)

    def mouseDoubleClickEvent(self,e):
        if self.owner.tool_combo.currentData()=="polygon":
            self.finish_polygon();return
        super().mouseDoubleClickEvent(e)

    def mousePressEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton and self.owner.pages:
            pos=self.mapToScene(e.position().toPoint())
            if self._special_press(e,pos):return
            self.start=pos;self.resize_state=None
            hit=self._handle(self.start)
            if hit:
                j,mode=hit;self.resize_state=(j,mode,list(self.owner.pages[self.owner.idx].regions[j].box))
            elif not e.modifiers() & Qt.KeyboardModifier.AltModifier:
                selected=self._selected()
                if selected:
                    j,r=selected;x1,y1,x2,y2=r.box
                    if region_contains(r,self.start.x(),self.start.y()):self.resize_state=(j,"move",list(r.box))
            self.drag=QGraphicsRectItem()
            pen=QPen(QColor('#ffbd56'),2);pen.setCosmetic(True);self.drag.setPen(pen);self.drag.setZValue(100);self.scene().addItem(self.drag)
            if self.resize_state:
                x1,y1,x2,y2=self.resize_state[2];self.drag.setRect(x1,y1,x2-x1,y2-y1)
            return
        super().mousePressEvent(e)
    def mouseMoveEvent(self,e):
        pos=self.mapToScene(e.position().toPoint())
        if self.vertex_state is not None:
            j,i,pts=self.vertex_state;trial=[q[:] for q in pts];trial[i]=self._point(pos);self._guide(trial,True);return
        if self.brush_state is not None:
            j,rid,pts,erase=self.brush_state;pt=self._point(pos)
            if pt!=pts[-1] and len(pts)<4000:pts.append(pt)
            self._guide(pts,brush=True,erase=erase);return
        if self.owner.tool_combo.currentData()=="polygon" and self.shape_points:
            self._guide(self.shape_points+[self._point(pos)]);return
        if self.start is not None and self.drag:
            if self.resize_state:
                x1,y1,x2,y2=self._resize_box(pos);self.drag.setRect(x1,y1,x2-x1,y2-y1)
            else:self.drag.setRect(QRectF(self.start,pos).normalized())
            return
        hit=self._handle(pos)
        cursors={'nw':Qt.CursorShape.SizeFDiagCursor,'se':Qt.CursorShape.SizeFDiagCursor,'ne':Qt.CursorShape.SizeBDiagCursor,'sw':Qt.CursorShape.SizeBDiagCursor,'n':Qt.CursorShape.SizeVerCursor,'s':Qt.CursorShape.SizeVerCursor,'e':Qt.CursorShape.SizeHorCursor,'w':Qt.CursorShape.SizeHorCursor}
        self.viewport().setCursor(cursors[hit[1]] if hit else Qt.CursorShape.CrossCursor)
        super().mouseMoveEvent(e)
    def mouseReleaseEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton and self.vertex_state is not None:
            j,i,pts=self.vertex_state;pts[i]=self._point(self.mapToScene(e.position().toPoint()));self.cancel_tool();self.owner.commit_polygon(j,pts);return
        if e.button()==Qt.MouseButton.LeftButton and self.brush_state is not None:
            j,rid,pts,erase=self.brush_state;pt=self._point(self.mapToScene(e.position().toPoint()))
            if pt!=pts[-1]:pts.append(pt)
            self.cancel_tool();self.owner.paint_mask(j,rid,pts,erase);return
        if self.owner.tool_combo.currentData()=="polygon":return
        if self.start is not None and e.button()==Qt.MouseButton.LeftButton:
            p=self.mapToScene(e.position().toPoint());r=QRectF(self.start,p).normalized()
            changed=self._resize_box(p) if self.resize_state else None
            sel=self.resize_state[0] if self.resize_state else -1
            if self.drag is not None:self.scene().removeItem(self.drag)
            self.start=None;self.drag=None;self.resize_state=None
            if changed is not None:self.owner.resize_region(sel,changed)
            elif r.width()<12 or r.height()<12:self.owner.select_at(p.x(),p.y())
            else:self.owner.add_box([r.left(),r.top(),r.right(),r.bottom()])
            return
        super().mouseReleaseEvent(e)


# Paper Graphite: an editing workspace, not a reskinned dashboard.
GRAPHITE={"background":"#181a1d","panel":"#222427","input":"#1c1e21","line":"#3b3e43","text":"#e8e3da","muted":"#a8a8a6","accent":"#d4b17b","green":"#7bc992","warning":"#efb36c"}
def tool_icon(name,color="#e6d9c5"):
    pix=QPixmap(56,56);pix.fill(Qt.GlobalColor.transparent)
    p=QPainter(pix);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.scale(2,2)
    pen=QPen(QColor(color),1.7);pen.setCapStyle(Qt.PenCapStyle.RoundCap);pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin);p.setPen(pen);p.setBrush(Qt.BrushStyle.NoBrush)
    def line(x,y,r,d):p.drawLine(QPointF(x,y),QPointF(r,d))
    def poly(pts):p.drawPolygon(QPolygonF([QPointF(*q) for q in pts]))
    if name=="rect":
        poly([(5,4),(22,18),(14,18),(10,25)])
    elif name=="polygon":
        pts=[(5,9),(16,4),(24,11),(20,23),(7,22)];poly(pts)
        for x,y in pts:p.drawRect(QRectF(x-1.6,y-1.6,3.2,3.2))
    elif name=="vertices":
        line(5,22,22,6);line(7,6,22,6);line(5,22,22,23)
        for x,y in [(5,22),(22,6),(7,6),(22,23)]:p.drawRect(QRectF(x-2,y-2,4,4))
    elif name=="brush":
        poly([(9,17),(20,4),(24,8),(13,21)]);p.drawArc(QRectF(3,14,12,11),180*16,190*16)
    elif name=="erase":
        poly([(4,17),(15,5),(24,14),(13,25)]);line(9,12,19,21);line(13,25,25,25)
    elif name=="rotate":
        p.drawArc(QRectF(5,5,18,18),40*16,275*16);line(20,5,23,11);line(23,11,16,11)
    elif name=="finish":
        line(5,15,12,22);line(12,22,24,7)
    elif name=="book":
        p.drawRoundedRect(QRectF(2,3,24,22),4,4);line(14,8,14,22);line(14,9,6,6);line(14,9,22,6);line(6,6,6,18);line(22,6,22,18);line(6,18,14,22);line(22,18,14,22)
    elif name=="export":
        p.drawRoundedRect(QRectF(4,12,20,12),2,2);line(14,3,14,17);line(9,8,14,3);line(14,3,19,8)
    elif name=="undo":
        p.drawArc(QRectF(5,8,19,15),-80*16,210*16);line(5,9,11,9);line(5,9,5,15)
    p.end();return QIcon(pix)

class PageCardDelegate(QStyledItemDelegate):
    def paint(self,painter,option,index):
        painter.save();painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r=QRectF(option.rect.adjusted(3,3,-3,-3))
        selected=bool(option.state & QStyle.StateFlag.State_Selected)
        painter.setBrush(QColor("#302c27" if selected else "#222427"));painter.setPen(QPen(QColor("#cba971" if selected else "#3c3e42"),1.2));painter.drawRoundedRect(r,7,7)
        data=index.data(Qt.ItemDataRole.UserRole) or {}
        icon=index.data(Qt.ItemDataRole.DecorationRole)
        thumb=QRectF(r.x()+9,r.y()+9,61,r.height()-18)
        if icon and not icon.isNull():
            pm=icon.pixmap(QSize(math.ceil(thumb.width()*2),math.ceil(thumb.height()*2)))
            pm=pm.scaled(int(thumb.width()),int(thumb.height()),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(int(thumb.x()+(thumb.width()-pm.width())/2),int(thumb.y()+(thumb.height()-pm.height())/2),pm)
        left=r.x()+80;right=r.right()-11;span=max(20,right-left)
        count=data.get("count",0);done=data.get("done",0);pct=round(done*100/count) if count else 0
        color=QColor("#7bc992" if count and done==count else "#efb36c" if count else "#85888b")
        font=QFont("Segoe UI",10);font.setWeight(QFont.Weight.DemiBold);painter.setFont(font);painter.setPen(QColor("#f1e8db"))
        painter.drawText(QRectF(left,r.y()+12,max(35,span-36),22),Qt.AlignmentFlag.AlignVCenter,"Стр. %02d"%(index.row()+1))
        ring=QRectF(right-32,r.y()+11,31,31);painter.setPen(QPen(QColor("#47484a"),2.7));painter.setBrush(Qt.BrushStyle.NoBrush);painter.drawEllipse(ring)
        if pct:painter.setPen(QPen(color,2.7));painter.drawArc(ring,90*16,-pct*360*16//100)
        painter.setFont(QFont("Segoe UI",8));painter.setPen(QColor("#e7e2d9"));painter.drawText(ring,Qt.AlignmentFlag.AlignCenter,f"{pct}%")
        painter.setFont(QFont("Segoe UI",9));painter.setPen(color)
        status="Утверждена" if count and done==count else "К проверке" if count else "Не обработана"
        painter.drawText(QRectF(left,r.y()+45,span,20),Qt.AlignmentFlag.AlignVCenter,painter.fontMetrics().elidedText(status,Qt.TextElideMode.ElideRight,int(span)))
        painter.setPen(QColor("#a8a8a6"));name=data.get("name","")
        painter.drawText(QRectF(left,r.y()+66,span,20),Qt.AlignmentFlag.AlignVCenter,painter.fontMetrics().elidedText(name,Qt.TextElideMode.ElideRight,int(span)))
        painter.restore()
    def sizeHint(self,option,index):return QSize(185,102)

class RegionRowDelegate(QStyledItemDelegate):
    def paint(self,painter,option,index):
        painter.save();painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r=QRectF(option.rect.adjusted(2,2,-2,-2));selected=bool(option.state & QStyle.StateFlag.State_Selected)
        painter.setPen(Qt.PenStyle.NoPen)
        if selected:painter.setBrush(QColor("#40382d"));painter.drawRoundedRect(r,5,5)
        elif index.row()%2:painter.setBrush(QColor("#282a2d"));painter.drawRoundedRect(r,3,3)
        data=index.data(Qt.ItemDataRole.UserRole) or {};status=data.get("status","Черновик")
        painter.setFont(QFont("Segoe UI",9));painter.setPen(QColor("#d4b17b" if selected else "#a8a8a6"))
        painter.drawText(QRectF(r.x()+8,r.y(),28,r.height()),Qt.AlignmentFlag.AlignVCenter,f"{index.row()+1:02}")
        badge="Готово" if status=="Готово" else "Ошибка" if status=="Ошибка" else "К проверке" if status.startswith("Применено") or status.startswith("Утверждено") else "Черновик"
        bc="#7bc992" if status=="Готово" else "#efb36c" if status=="Ошибка" or badge=="К проверке" else "#aaa7a1"
        bw=84;tx=r.x()+36;end=r.right()-bw-8
        painter.setPen(QColor("#e8e3da"));text=data.get("label",index.data() or "")
        painter.drawText(QRectF(tx,r.y(),max(5,end-tx),r.height()),Qt.AlignmentFlag.AlignVCenter,painter.fontMetrics().elidedText(text,Qt.TextElideMode.ElideRight,max(5,int(end-tx))))
        painter.setPen(QColor(bc));painter.drawText(QRectF(r.right()-bw-4,r.y(),bw,r.height()),Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignRight,badge)
        painter.restore()
    def sizeHint(self,option,index):return QSize(200,32)

class PageList(QListWidget):
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.setAcceptDrops(True);self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setToolTip("Перетащите изображения/ZIP из Проводника. Ctrl/Shift — выбор нескольких страниц.")
    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls():e.acceptProposedAction()
        else:super().dragEnterEvent(e)
    def dragMoveEvent(self,e):
        if e.mimeData().hasUrls():e.acceptProposedAction()
        else:super().dragMoveEvent(e)
    def dropEvent(self,e):
        if e.mimeData().hasUrls():
            self.owner.append_paths([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]);e.acceptProposedAction()
        else:super().dropEvent(e)

class WarningText(QPlainTextEdit):
    def text(self):return self.toPlainText()

class Window(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle(f'Neon Type {ct.VERSION} — рабочая область главы');self.resize(1440,900)
        self.pages=[];self.overlay_items=[];self.source='';self.idx=0;self.undo=[];self.preview=False;self.loading=False;self.dirty=False;self.project='';self.view_mode='translated';self.busy=False;self.qa_items=[];self.apply_errors={};self.editor_region_id=None;self.editor_page=None;self.draft_edit_key=None
        # Windows offscreen QA has no font database until the system font is registered.
        if 'Segoe UI' not in QFontDatabase.families():
            for name in ('segoeui.ttf','segoeuib.ttf','seguisb.ttf'):
                QFontDatabase.addApplicationFont(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/name))
        if 'Noto Sans JP' not in QFontDatabase.families():
            QFontDatabase.addApplicationFont(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'NotoSansJP-VF.ttf'))
        if 'Malgun Gothic' not in QFontDatabase.families():
            QFontDatabase.addApplicationFont(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/'malgun.ttf'))
        self.setStyleSheet("""
            QMainWindow,QWidget{background:#181a1d;color:#e8e3da;font-family:'Segoe UI';font-size:13px}
            QWidget[panel="true"]{background:#222427;border:1px solid #3b3e43;border-radius:8px}
            QWidget#toolbarPanel{background:#222427;border:1px solid #3b3e43;border-radius:7px}
            QLabel{background:transparent}
            QLabel[role="muted"]{color:#aaa9a5;font-size:12px}
            QLabel[role="heading"]{color:#f0e9dd;font-weight:600;font-size:15px}
            QLabel[role="badge"]{background:#34302a;color:#d4b17b;font-size:11px;font-weight:600;border-radius:5px;padding:4px 8px}
            QListWidget,QPlainTextEdit,QComboBox,QSpinBox,QLineEdit{background:#1c1e21;border:1px solid #3b3e43;border-radius:6px;padding:5px;color:#e8e3da;selection-background-color:#62513a;selection-color:#fff1dc}
            QListWidget#pageCards,QListWidget#regionRows{padding:1px;border:0;background:#222427;outline:0}
            QPlainTextEdit:focus,QComboBox:focus,QSpinBox:focus,QLineEdit:focus{border:1px solid #d4b17b}
            QListWidget::item{padding:5px 5px;border-radius:4px} QListWidget::item:selected{background:#40382d;color:#f4e6d1;border-left:3px solid #d4b17b}
            QPushButton,QToolButton{background:#27292d;border:1px solid #414348;border-radius:6px;padding:6px 9px;color:#e8e3da}
            QPushButton:hover,QToolButton:hover{background:#333336;border-color:#a98d65}
            QPushButton:focus,QToolButton:focus{border:1px solid #d4b17b}
            QPushButton:disabled,QToolButton:disabled{color:#747575;background:#222427;border-color:#36383b}
            QPushButton[primary="true"],QPushButton:checked,QToolButton:checked{background:#d4b17b;color:#201c17;font-weight:600;border:1px solid #d4b17b}
            QPushButton[primary="true"]:hover,QPushButton:checked:hover,QToolButton:checked:hover{background:#e2c392}
            QPushButton[step="true"]{border-radius:15px;padding:6px 13px}
            QToolButton[rail="true"]{background:transparent;border:1px solid transparent;padding:4px}
            QToolButton[rail="true"]:hover{background:#39342d;border-color:#6a5945}
            QToolButton[rail="true"]:checked{background:#4b4032;border:1px solid #cba971}
            QToolButton[rail="true"]:disabled{background:transparent;border:0}
            QMenu{background:#25272a;border:1px solid #514b43;padding:5px} QMenu::item{padding:7px 20px} QMenu::item:selected{background:#473d30}
            QTabWidget::pane{background:#222427;border:1px solid #3b3e43;border-radius:7px} QTabBar::tab{background:#222427;color:#b9b8b2;padding:8px 11px;border-bottom:2px solid transparent}
            QTabBar::tab:selected{color:#e6c793;border-bottom:2px solid #d4b17b;font-weight:600}
            QProgressBar{border:0;background:#3e4043;border-radius:4px;text-align:center;color:#fff;height:6px} QProgressBar::chunk{background:#d4b17b;border-radius:4px}
            QScrollArea{border:0} QSplitter::handle{background:#34363a;width:5px} QStatusBar{background:#181a1d;color:#b6b3ae}
            QGraphicsView{border:1px solid #3b3e43;border-radius:5px;background:#151719}
            QScrollBar:vertical{background:#1c1e21;width:9px;margin:0} QScrollBar::handle:vertical{background:#555452;border-radius:4px;min-height:20px} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
            QScrollBar:horizontal{background:#1c1e21;height:9px;margin:0} QScrollBar::handle:horizontal{background:#555452;border-radius:4px;min-width:20px} QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0}
            QCheckBox{spacing:7px} QCheckBox::indicator{width:15px;height:15px}
            QToolTip{background:#33302b;color:#f2e7d5;border:1px solid #806c50;padding:5px}
            """)
        self.setMinimumSize(1080,680)
        self.setCentralWidget(QWidget()); outer=QVBoxLayout(self.centralWidget());outer.setContentsMargins(8,7,8,5);outer.setSpacing(6)
        header=QHBoxLayout();outer.addLayout(header)
        logo=QLabel();logo.setPixmap(QIcon(str(models_manager.HERE/'app.ico')).pixmap(29,29));header.addWidget(logo)
        title=QLabel("Neon Type");title.setStyleSheet("font-size:22px;font-weight:700;color:#f0e9dd")
        header.addWidget(title);brand=QLabel("by Neon Anime");brand.setProperty("role","muted");header.addWidget(brand);version=QLabel(f"{ct.VERSION} · OPEN BETA");version.setProperty("role","badge");header.addWidget(version)
        header.addSpacing(8)
        caption=QLabel("Перевод и очистка манги");caption.setProperty("role","muted");header.addWidget(caption);header.addStretch()
        def menu_button(text, items):
            b=QPushButton(text);menu=QMenu(b)
            for label, fn in items:
                action=menu.addAction(label);action.triggered.connect(fn)
            b.setMenu(menu);header.addWidget(b);return b
        self.project_menu=menu_button("Проект",[("Открыть файл / ZIP",self.open_file),("Открыть папку",self.open_folder),("Открыть сохранённый проект",self.open_project),("Сохранить проект",self.save_project),("Открыть папку журналов",self.open_logs),("Экспорт диагностики",self.export_diagnostics)])
        self.models_button=QPushButton("Модели");self.models_button.clicked.connect(self.open_model_manager);header.addWidget(self.models_button)
        self.update_button=QPushButton("Обновления");header.addWidget(self.update_button);self.update_controller=UpdateController(self,self.update_button,ct.VERSION)
        self.undo_button=QPushButton(tool_icon("undo"),"Отменить");self.undo_button.setToolTip("Ctrl+Z");self.undo_button.clicked.connect(self.undo_action);header.addWidget(self.undo_button)
        header.addStretch()
        self.chapter_summary=QLabel("Нет открытой главы");self.chapter_summary.setProperty("role","heading");header.addWidget(self.chapter_summary)
        self.export_menu=menu_button("Экспорт",[("PNG страницы",self.export_page),("PNG главы",self.export_pngs),("Готовая глава ZIP",self.export)])
        self.export_menu.setProperty("primary",True);self.export_menu.setIcon(tool_icon("export","#201c17"));self.export_menu.setText("Экспорт ZIP")
        workflow=QHBoxLayout();outer.addLayout(workflow)
        workflow.addWidget(self.project_menu)
        self.workflow_buttons=[]
        for t,fn in [("1. Страницы / OCR",lambda:self.tabs.setCurrentIndex(0)),("2. Импорт текста",lambda:self.run_import_step()),("3. Редактура",lambda:self.tabs.setCurrentIndex(1)),("4. Проверка",lambda:self.tabs.setCurrentIndex(2))]:
            b=QPushButton(t);b.setProperty("step",True);b.setCheckable(True);b.clicked.connect(fn);workflow.addWidget(b);self.workflow_buttons.append(b)
        self.workflow_buttons[0].setChecked(True)
        workflow.addStretch()
        self.workspace_hint=QLabel("Оригиналы защищены");self.workspace_hint.setProperty("role","muted");workflow.addWidget(self.workspace_hint)
        splitter=QSplitter();outer.addWidget(splitter,1);self.workspace_splitter=splitter
        left=QWidget();left.setProperty("panel",True);left.setMinimumWidth(188);ll=QVBoxLayout(left);ll.setContentsMargins(8,8,8,8);ll.setSpacing(6)
        page_head=QHBoxLayout();ll.addLayout(page_head)
        l=QLabel("Страницы");l.setProperty("role","heading");page_head.addWidget(l)
        self.page_count=QLabel("0");self.page_count.setProperty("role","badge");page_head.addWidget(self.page_count)
        page_head.addStretch()
        add=QPushButton("+ Импорт");add.clicked.connect(self.add_files);page_head.addWidget(add)
        self.chapter_progress=QProgressBar();self.chapter_progress.setTextVisible(False);ll.addWidget(self.chapter_progress)
        drop=QLabel("Файлы / ZIP можно перетащить");drop.setProperty("role","muted");drop.setWordWrap(True);ll.addWidget(drop)
        self.page_list=PageList(self);self.page_list.setObjectName("pageCards");self.page_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.page_list.setIconSize(QSize(120,174));self.page_list.setItemDelegate(PageCardDelegate(self.page_list));self.page_list.setTextElideMode(Qt.TextElideMode.ElideRight);ll.addWidget(self.page_list,1);self.page_list.currentRowChanged.connect(self.change_page)
        moves=QHBoxLayout();ll.addLayout(moves)
        for t,d in [("↑",-1),("↓",1)]:
            b=QPushButton(t);b.setToolTip("Переместить страницу");b.clicked.connect(lambda checked=False,d=d:self.move_page(d));moves.addWidget(b)
        self.remove_pages_button=QPushButton("Убрать");self.remove_pages_button.setToolTip("Убрать выбранные страницы из главы, не удаляя оригиналы");self.remove_pages_button.clicked.connect(self.remove_selected_pages);moves.addWidget(self.remove_pages_button)
        self.clear_pages_button=QPushButton("Очистить");self.clear_pages_button.clicked.connect(self.clear_pages);moves.addWidget(self.clear_pages_button)
        self.page_info=QLabel("Откройте изображения, папку или архив");self.page_info.setWordWrap(True);self.page_info.setProperty("role","muted");ll.addWidget(self.page_info);splitter.addWidget(left)
        middle=QWidget();middle.setMinimumWidth(300);middle.setProperty("panel",True);ml=QVBoxLayout(middle);ml.setContentsMargins(6,5,6,5);ml.setSpacing(5)
        row=QHBoxLayout();row.setSpacing(4);ml.addLayout(row)
        self.preview_select=QComboBox(middle)
        for label,mode in [("Оригинал","original"),("Перевод","translated"),("Чистый фон","clean"),("Маска","mask"),("Все черновики","drafts")]:self.preview_select.addItem(label,mode)
        self.preview_select.setToolTip("Перевод показывает сохранённый утверждённый растр. Чистый фон, Маска и Все черновики показывают текущий расчёт, который может отличаться до нового утверждения.")
        self.preview_select.hide()
        self.preview_buttons={}
        for label,mode in [("Оригинал","original"),("Перевод","translated"),("Маска","mask")]:
            b=QPushButton(label);b.setCheckable(True);b.setMinimumWidth(b.fontMetrics().horizontalAdvance(label)+20);b.clicked.connect(lambda checked=False,mode=mode:self.set_preview_mode(mode));row.addWidget(b);self.preview_buttons[mode]=b
        more=QPushButton("⋯");more.setFixedWidth(30);more.setToolTip("Чистый фон / все черновики")
        mm=QMenu(more)
        for label,mode in [("Чистый фон","clean"),("Все черновики","drafts")]:mm.addAction(label,lambda mode=mode:self.set_preview_mode(mode))
        more.setMenu(mm);row.addWidget(more);self.preview_more=more
        row.addStretch()
        for label,val in [("−",.85),("+",1.18)]:
            if val>1:
                self.zoom_label=QLabel("100%");self.zoom_label.setMinimumWidth(36);self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter);row.addWidget(self.zoom_label)
            b=QPushButton(label);b.setFixedWidth(30);b.clicked.connect(lambda checked=False,val=val:self.zoom_by(val));row.addWidget(b)
        fit=QPushButton("Вписать");fit.setToolTip("По ширине страницы");fit.clicked.connect(self.fit_width);row.addWidget(fit)
        tools=QHBoxLayout();tools.setSpacing(4);ml.addLayout(tools)
        find=QPushButton("Найти области");find.clicked.connect(self.auto_find);tools.addWidget(find)
        self.detector=QComboBox();self.detector.addItem("Целые реплики · RT-DETR","bubble");self.detector.addItem("Реплики · справа налево","bubble_rtl");self.detector.addItem("RapidOCR · точный","rapid");self.detector.addItem("Comic Text Detector","ctd");self.detector.addItem("Rapid + CTD · проверка","ensemble");self.detector.setToolTip("Целые реплики: RT-DETR анализирует облачка, RapidOCR и CTD дополняют его. Если RT-DETR не установлен, используется геометрия; точность будет ниже. Сомнительный текст и звуки — к проверке. Для японской манги можно выбрать порядок справа налево.");self.detector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon);self.detector.setMinimumContentsLength(8);self.detector.setMaximumWidth(195);tools.addWidget(self.detector)
        tools.addStretch()
        self.brush_radius=QSpinBox();self.brush_radius.setRange(1,250);self.brush_radius.setValue(8);self.brush_radius.setPrefix("Кисть ");self.brush_radius.setSuffix(" px");self.brush_radius.setMaximumWidth(104);tools.addWidget(self.brush_radius)
        canvas=QHBoxLayout();canvas.setSpacing(7);ml.addLayout(canvas,1)
        rail=QWidget();rail.setObjectName("toolbarPanel");rail.setFixedWidth(48);rail_layout=QVBoxLayout(rail);rail_layout.setContentsMargins(3,5,3,5);rail_layout.setSpacing(4)
        self.tool_combo=QComboBox(middle)
        for label,mode in [("Рамка / сдвиг","rect"),("Новый контур","polygon"),("Редактор точек","vertices"),("Кисть маски","brush"),("Ластик маски","erase")]:self.tool_combo.addItem(label,mode)
        self.tool_combo.hide();self.rail_buttons={}
        for label,mode in [("Рамка / сдвиг","rect"),("Новый контур","polygon"),("Редактор точек","vertices"),("Кисть маски","brush"),("Ластик маски","erase")]:
            b=QToolButton();b.setProperty("rail",True);b.setCheckable(True);b.setIcon(tool_icon(mode));b.setIconSize(QSize(25,25));b.setFixedSize(40,40);b.setToolTip(label);b.setAccessibleName(label);b.clicked.connect(lambda checked=False,mode=mode:self.select_tool_mode(mode));rail_layout.addWidget(b);self.rail_buttons[mode]=b
        self.finish_contour=QToolButton();self.finish_contour.setProperty("rail",True);self.finish_contour.setIcon(tool_icon("finish"));self.finish_contour.setIconSize(QSize(25,25));self.finish_contour.setFixedSize(40,40);self.finish_contour.setToolTip("Замкнуть контур (Enter)");self.finish_contour.setAccessibleName("Замкнуть контур");rail_layout.addWidget(self.finish_contour)
        rotate=QToolButton();rotate.setProperty("rail",True);rotate.setIcon(tool_icon("rotate"));rotate.setIconSize(QSize(25,25));rotate.setFixedSize(40,40);rotate.setToolTip("Поворот контура");rotate.setAccessibleName("Поворот контура");rail_layout.addWidget(rotate);rotate.clicked.connect(self.rotate_contour)
        rail_layout.addStretch();canvas.addWidget(rail,0)
        self.view=ImageView(self);canvas.addWidget(self.view,1)
        self.finish_contour.clicked.connect(self.view.finish_polygon)
        self.tool_combo.currentIndexChanged.connect(self.change_tool)
        self.finish_contour.setEnabled(False);self.rail_buttons["rect"].setChecked(True)
        self.preview_select.currentIndexChanged.connect(self.change_preview);self.sync_preview()
        self.canvas_hint=QLabel("Рамка: перетащите для сдвига; Alt+перетаскивание создаёт новую.");self.canvas_hint.setProperty("role","muted");self.canvas_hint.setWordWrap(True);ml.addWidget(self.canvas_hint);splitter.addWidget(middle)
        self.tabs=QTabWidget();self.tabs.setMinimumWidth(320);splitter.addWidget(self.tabs)
        chapter=QWidget();cl=QVBoxLayout(chapter)
        heading=QLabel("Работа с целой главой");heading.setProperty("role","heading");cl.addWidget(heading)
        self.chapter_overview=QLabel("Добавьте страницы, чтобы начать.");self.chapter_overview.setWordWrap(True);cl.addWidget(self.chapter_overview)
        for t,fn in [("1. Обнаружить и распознать всю главу",self.scan_chapter),("2. Экспорт оригинальных реплик JSON",self.export_source_text),("3. Импорт переводов",self.import_text),("4. Открыть редактуру",lambda:self.tabs.setCurrentIndex(1)),("5. Утвердить проверенные переводы",self.approve_chapter),("6. Контроль качества",lambda:self.tabs.setCurrentIndex(2)),("Сохранить прогресс",self.save_project),("Экспорт диагностики",self.export_diagnostics)]:
            b=QPushButton(t);b.clicked.connect(fn);cl.addWidget(b)
            if t.startswith("1."):b.setProperty("primary",True)
        note=QLabel("Переводы импортируются из TXT / JSON / CSV. Проверьте текст и утвердите перед экспортом. Звуки остаются без изменений.");note.setWordWrap(True);note.setProperty("role","muted");cl.addWidget(note);cl.addStretch()
        self.tabs.addTab(chapter,"Глава")
        right=QWidget();rl=QVBoxLayout(right);rl.setContentsMargins(7,7,7,7);rl.setSpacing(5)
        region_head=QHBoxLayout();rl.addLayout(region_head);heading=QLabel("Области");heading.setProperty("role","heading");region_head.addWidget(heading)
        self.region_count=QLabel("0");self.region_count.setProperty("role","badge");region_head.addWidget(self.region_count);region_head.addStretch()
        filters=QHBoxLayout();filters.setSpacing(4);rl.addLayout(filters);self.region_filter="all";self.filter_buttons={}
        for label,mode in [("Все","all"),("Готово","ready"),("К проверке","review")]:
            b=QPushButton(label);b.setCheckable(True);b.clicked.connect(lambda checked=False,mode=mode:self.set_region_filter(mode));filters.addWidget(b);self.filter_buttons[mode]=b
        self.filter_buttons["all"].setChecked(True)
        self.inspector_splitter=QSplitter(Qt.Orientation.Vertical);self.inspector_splitter.setObjectName("inspectorSplit")
        self.inspector_splitter.setChildrenCollapsible(False);self.inspector_splitter.setHandleWidth(9)
        self.inspector_splitter.setStyleSheet("QSplitter#inspectorSplit::handle:vertical {background:#44413b;height:9px;border-radius:3px;} QSplitter#inspectorSplit::handle:vertical:hover {background:#d4b17b;}")
        rl.addWidget(self.inspector_splitter,1)
        self.reg_list=QListWidget();self.reg_list.setObjectName("regionRows");self.reg_list.setItemDelegate(RegionRowDelegate(self.reg_list));self.reg_list.setMinimumHeight(65);self.reg_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);self.reg_list.setTextElideMode(Qt.TextElideMode.ElideRight);self.inspector_splitter.addWidget(self.reg_list);self.reg_list.currentRowChanged.connect(self.selection_changed)
        self.inspector_tabs=QTabWidget();self.inspector_tabs.setMinimumHeight(128);self.inspector_splitter.addWidget(self.inspector_tabs);self.inspector_splitter.setStretchFactor(0,0);self.inspector_splitter.setStretchFactor(1,1)
        text_panel=QWidget();tl=QVBoxLayout(text_panel);tl.setContentsMargins(5,5,5,5);tl.setSpacing(5)
        text_scroll=QScrollArea();text_scroll.setWidgetResizable(True);text_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);text_scroll.setWidget(text_panel)
        self.inspector_tabs.addTab(text_scroll,"Текст")
        selected=QHBoxLayout();tl.addLayout(selected);self.selected_title=QLabel("Область не выбрана");self.selected_title.setProperty("role","heading");selected.addWidget(self.selected_title);selected.addStretch();self.selected_status=QLabel("");self.selected_status.setProperty("role","badge");selected.addWidget(self.selected_status)
        source_row=QHBoxLayout();tl.addLayout(source_row)
        self.crop_preview=QLabel("Фрагмент");self.crop_preview.setAlignment(Qt.AlignmentFlag.AlignCenter);self.crop_preview.setFixedSize(96,100);self.crop_preview.setStyleSheet("background:#1c1e21;border:1px solid #3b3e43;border-radius:5px;color:#a8a8a6");source_row.addWidget(self.crop_preview)
        source_col=QVBoxLayout();source_col.setSpacing(3);source_row.addLayout(source_col,1)
        source_col.addWidget(QLabel("Оригинал"))
        self.source_text=QPlainTextEdit();self.source_text.setStyleSheet("font-family: 'Noto Sans JP','Malgun Gothic','Meiryo','Segoe UI';");self.source_text.setReadOnly(True);self.source_text.setMaximumHeight(76);self.source_text.setPlaceholderText("Распознанный оригинал");source_col.addWidget(self.source_text)
        self.recognize_button=QPushButton("Распознать оригинал");self.recognize_button.clicked.connect(self.recognize_source);tl.addWidget(self.recognize_button)
        tl.addWidget(QLabel("Перевод (RU)"))
        self.text=QPlainTextEdit();self.text.setPlaceholderText("Русский текст на проверку");self.text.setMinimumHeight(55);tl.addWidget(self.text,1);self.text.textChanged.connect(self.draft_text_changed)
        def inspector_page(label):
            scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            panel=QWidget();layout=QVBoxLayout(panel);layout.setContentsMargins(5,5,5,5);scroll.setWidget(panel);self.inspector_tabs.addTab(scroll,label)
            form=QFormLayout();form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows);form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            layout.addLayout(form);return layout,form
        clean_layout,cleanform=inspector_page("Очистка")
        sl,form=inspector_page("Стиль")
        typeform=QFormLayout();tl.addLayout(typeform)
        self.kind=QComboBox();self.kind.addItems(["Реплика","Мысли","Повествование","Название","Звук",BLOCK_KIND,REVIEW_KIND]);self.kind.setToolTip("Плашка: восстановить весь выбранный прямоугольник; Проверка: не очищать и не переводить до уточнения типа.");typeform.addRow("Тип",self.kind)
        self.align=QComboBox();self.align.addItems(["center","left","right"]);form.addRow("Выравнивание",self.align)
        self.valign=QComboBox();self.valign.addItem("Сверху","top");self.valign.addItem("По центру","center");self.valign.addItem("Снизу","bottom");self.valign.setCurrentIndex(1);form.addRow("Вертикально",self.valign)
        self.size_mode=QComboBox();self.size_mode.addItem("Авто","auto");self.size_mode.addItem("Фиксированный","fixed");self.size_mode.addItem("До максимума","fit_max");self.size_mode.setCurrentIndex(2);form.addRow("Размер текста",self.size_mode)
        self.size=QSpinBox();self.size.setRange(8,160);self.size.setValue(40);form.addRow("Кегль / максимум, px",self.size);self.size_mode.currentIndexChanged.connect(lambda _:self.size.setEnabled(self.size_mode.currentData()!='auto'))
        self.color=QComboBox()
        for name,value in [("Чёрный","#151515"),("Белый","#ffffff"),("Красный","#e53935"),("Синий","#3275c6"),("Зелёный","#36a66a"),("Серый","#777777"),("Розовый","#eaa1c7"),("Жёлтый","#f4ce56")]:self.add_color(name,value)
        self.color.addItem("Другой цвет…","custom");self.color.activated.connect(self.custom_color);form.addRow("Цвет текста",self.color)
        self.background=QComboBox();self.background.addItems(["auto","white","black"]);self.background.setToolTip("Auto удаляет буквы. White/black — явная заливка всей рамки без ручной маски; проверьте площадь.");cleanform.addRow("Фон",self.background)
        self.cleanup_model=QComboBox()
        for name,key in [("Умная очистка (прежняя)","smart"),("OpenCV","opencv"),("Big-LaMa","lama"),("Anime Manga Big-LaMa","anime_lama"),("Адаптивный клинер · BETA","adaptive"),("Умный подбор клина · BETA","smart_adaptive")]:self.cleanup_model.addItem(name,key)
        self.cleanup_model.setCurrentIndex(1);self.cleanup_model.setToolTip("Умный подбор: на сложном фоне сравнивает до 2–3 безопасных вариантов, простые фоны — один проход. Адаптивный: прежний режим; расширение 0–2 px, без ручных двух проходов. Ручная маска и явная заливка имеют приоритет. Сложный фон требует просмотра.");cleanform.addRow("Модель очистки",self.cleanup_model)
        self.mask_model=QComboBox();self.mask_model.addItem("Классическая маска","legacy");self.mask_model.addItem("Comic Text Detector","ctd");self.mask_model.addItem("Гибридная (с резервом CTD)","hybrid");self.mask_model.addItem("Ручная маска с нуля","manual");cleanform.addRow("Маска текста",self.mask_model)
        reset_mask=QPushButton("Сбросить ручные правки маски");reset_mask.clicked.connect(self.reset_manual_mask);cleanform.addRow(reset_mask)
        self.mask_expand=QSpinBox();self.mask_expand.setRange(0,16);self.mask_expand.setSuffix(" px");self.mask_expand.setToolTip("Начните с 0 px; расширяйте только если осталась обводка. Проверьте маску и соседние детали. Для явной заливки действует вся рамка.");cleanform.addRow("Расширение маски",self.mask_expand)
        self.two_pass=QCheckBox("Два прохода (эксп.)");cleanform.addRow(self.two_pass)
        self.ocr_model=QComboBox();self.ocr_model.addItem("RapidOCR","rapid");self.ocr_model.addItem("Hayai OCR v2.7","hayai");self.ocr_model.addItem("PaddleOCR-VL 1.8 · точнее","paddle");self.ocr_model.setToolTip("PaddleOCR-VL точнее на нашем тесте. Доступность зависит от выбранного набора моделей. Для скорости можно выбрать RapidOCR.");self.ocr_model.setCurrentIndex(max(0,self.ocr_model.findData(models_manager.preferred_ocr())));cleanform.addRow("Распознавание",self.ocr_model)
        self.font=QPushButton("Стандартный");self.font.clicked.connect(self.choose_font);self.fontvalue="";form.addRow("Шрифт TTF/OTF",self.font)
        self.bold=QCheckBox("Жирный");self.italic=QCheckBox("Курсив");self.underline=QCheckBox("Подчёркнутый");style_row=QHBoxLayout();style_row.addWidget(self.bold);style_row.addWidget(self.italic);style_row.addWidget(self.underline);form.addRow(style_row)
        self.outline=QCheckBox("Обводка");self.glow=QCheckBox("Свечение");self.glow_color="#ae667a";self.glow_radius=3;self.force=QCheckBox("Восстановить сложный фон")
        form.addRow(self.outline);form.addRow(self.glow);cleanform.addRow(self.force);clean_layout.addStretch()
        for t,fn in [("Подобрать стиль оригинала",self.auto_style),("Добавить лицензированный шрифт",self.import_font),("Сохранить стиль как пресет",self.save_style),("Применить пресет по типу",self.apply_style_batch),("Автоподбор для всей главы",self.auto_styles_chapter)]:
            b=QPushButton(t);b.clicked.connect(fn);sl.addWidget(b)
        sl.addStretch()
        self.approve=QCheckBox("Утверждено для экспорта");rl.addWidget(self.approve)
        b=QPushButton("Применить к области");b.setProperty("primary",True);b.clicked.connect(self.apply_region);rl.addWidget(b)
        actions=QHBoxLayout();rl.addLayout(actions);b=QPushButton("Удалить область");b.setToolTip("Del");b.clicked.connect(self.remove_region);actions.addWidget(b)
        b=QPushButton("Восстановить блок");b.setToolTip("Только для разрешённых к редактированию материалов, без автоматического утверждения.");b.clicked.connect(self.mark_block);actions.addWidget(b)
        self.warning_button=QPushButton("Предупреждения (0)")
        self.warning_button.setToolTip("Открыть список предупреждений по текущей странице");self.warning_button.setStyleSheet("QPushButton:enabled{color:#efb36c;background:#322b23;border-color:#705337}")
        self.warning_button.setEnabled(False);rl.addWidget(self.warning_button)
        self.warning_window=QDialog(self,Qt.WindowType.Window)
        self.warning_window.setWindowTitle("Предупреждения страницы")
        self.warning_window.setModal(False);self.warning_window.resize(420,280);self.warning_window.setMinimumSize(250,160)
        warn_layout=QVBoxLayout(self.warning_window)
        self.warnings=WarningText();self.warnings.setReadOnly(True);self.warnings.setStyleSheet("color:#ffc792")
        self.warnings.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.warning_scroll=self.warnings;warn_layout.addWidget(self.warning_scroll,1)
        close_warn=QPushButton("Закрыть");close_warn.clicked.connect(self.warning_window.hide);warn_layout.addWidget(close_warn)
        self.warning_button.clicked.connect(self.show_warnings)
        self.warning_shown_once=False
        self.inspector_splitter.setSizes([115,360])
        self.inspector_splitter.handle(1).setToolTip("Перетащите вверх или вниз, чтобы изменить высоту списка областей.")
        self.tabs.addTab(right,"Области")
        qa=QWidget();ql=QVBoxLayout(qa);heading=QLabel("Очередь проверки");heading.setProperty("role","heading");ql.addWidget(heading)
        self.qa_summary=QLabel("Проверяйте только спорные места.");self.qa_summary.setWordWrap(True);ql.addWidget(self.qa_summary)
        for t,fn in [("Проверить главу",lambda:self.check_chapter(False)),("Глубокая проверка клина / OCR",lambda:self.check_chapter(True)),("Повторить умную очистку области",self.retry_smart),("Перепроверить черновики страницы",self.rescan_drafts)]:
            b=QPushButton(t);b.clicked.connect(fn);ql.addWidget(b)
        self.qa_list=QListWidget();self.qa_list.itemActivated.connect(self.open_issue);ql.addWidget(self.qa_list,1)
        help=QLabel("Двойной щелчок по проблеме открывает область. Режимы маски и чистого фона доступны над холстом. Проверка не утверждает перевод автоматически.");help.setWordWrap(True);help.setProperty("role","muted");ql.addWidget(help)
        self.residual_button=QPushButton("Проверить остатки текста…")
        self.residual_button.setObjectName("residualReviewButton")
        self.residual_button.setToolTip("Выбранная область: экспериментальная подсветка после первого клина. Без стирания, OCR и утверждения.")
        self.residual_button.clicked.connect(self.open_residual_review);ql.insertWidget(2,self.residual_button)
        mm.addSeparator();mm.addAction("Проверить остатки текста…",self.open_residual_review)
        self.tabs.addTab(qa,"Проверка")
        self.tabs.setCurrentIndex(0);self.tabs.currentChanged.connect(self.sync_workflow);splitter.setSizes([245,770,400]);splitter.setStretchFactor(1,1);splitter.setChildrenCollapsible(False)
        self.shortcut=QShortcut(QKeySequence("Ctrl+Z"),self);self.shortcut.activated.connect(self.undo_action)
        self.delete_keys=[]
        for widget in (self.view,self.reg_list):
            key=QShortcut(QKeySequence("Delete"),widget);key.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut);key.activated.connect(self.remove_region);self.delete_keys.append(key)
        key=QShortcut(QKeySequence("Delete"),self.page_list);key.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut);key.activated.connect(self.remove_selected_pages);self.delete_keys.append(key)
        self.statusBar().showMessage("Локальная рабочая область · оригиналы не изменяются")
        ct.event("start",os="Windows")
    def error(self,e):
        ct.event('error',error=type(e).__name__,status='error');QMessageBox.warning(self,'Внимание',str(e))
    def confirm_switch(self):
        return not self.dirty or QMessageBox.question(self,'Несохранённые изменения','Открыть другой проект без сохранения?')==QMessageBox.StandardButton.Yes
    def load(self,source,pages,project=''):
        self.source=str(source);self.pages=pages;self.project=project;self.idx=0;self.undo=[];self.dirty=False;self.preview=False;self.apply_errors.clear();self.qa_items=[];self.qa_list.clear()
        self.loading=True;self.rebuild_pages()
        self.page_list.setCurrentRow(0);self.loading=False;self.refresh();self.fit_width();self.preview_select.setCurrentIndex(0);self.tabs.setCurrentIndex(1 if any(p.regions for p in pages) else 0);ct.event('open',pages=len(pages))
    def open_file(self):
        files,_=QFileDialog.getOpenFileNames(self,'Открыть','', 'Изображения и ZIP (*.png *.jpg *.jpeg *.webp *.bmp *.zip)')
        if files and self.confirm_switch():
            try:self.load(files[0],append_sources([],files))
            except Exception as e:self.error(e)
    def open_folder(self):
        f=QFileDialog.getExistingDirectory(self,'Папка изображений')
        if f and self.confirm_switch():
            try:self.load(f,open_source(f))
            except Exception as e:self.error(e)
    def open_project(self):
        f,_=QFileDialog.getOpenFileName(self,'Открыть проект','','Neon Type (*.json)')
        if f and self.confirm_switch():
            try:
                try:src,pages=load_project(f)
                except LegacyApprovalMismatch:
                    if QMessageBox.question(self,"Восстановление копии","В старом проекте есть утверждённые слои, не соответствующие текущей редакции. Открыть копию с сохранённым текстом, но снять только неподтверждённые утверждения? Исходный файл будет сохранён.",QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
                    src,pages=load_project(f,recover_legacy=True)
                    self.load(src,pages,str(Path(f).with_name(Path(f).stem+"-восстановлено.json")));self.dirty=True
                    self.statusBar().showMessage("Восстановлена копия: проверьте затронутые черновики и сохраните под новым именем.",20000);return
                self.load(src,pages,f)
                if any(getattr(p,"_legacy_unverified",False) for p in pages):
                    self.statusBar().showMessage("Старый проект без контрольных сумм: утверждения сброшены. Проверьте и сохраните заново.",15000)
                elif any(has_export_result(r) and (not (r.approved_patch if export_ready(r) else (r.saved_approved or {}).get("approved_patch"))) for p in pages for r in p.regions):
                    self.statusBar().showMessage("В старом проекте нет утверждённых растров. Проверьте и утвердите затронутые области заново перед экспортом.",20000)
            except Exception as e:self.error(e)
    def save_project(self):
        if not self.pages and not self.source:return
        f,_=QFileDialog.getSaveFileName(self,'Сохранить проект',self.project or 'project.json','Neon Type (*.json)')
        if not f:return
        try:
            if Path(f).resolve()==Path(self.source).resolve() or any(Path(f).resolve()==Path(p.source or self.source).resolve() for p in self.pages):raise ValueError('Нельзя изменить исходный файл')
            save_project_file(f,self.source,self.pages)
            self.project=f;self.dirty=False;self.statusBar().showMessage('Проект сохранён',4000)
        except Exception as e:self.error(e)
    def snapshot(self):
        self.undo.append((self.idx,list(self.pages),[copy.deepcopy(p.regions) for p in self.pages],[(copy.deepcopy(p.protected_boxes),copy.deepcopy(p.import_boxes),copy.deepcopy(p.txt_imports)) for p in self.pages]));self.undo=self.undo[-25:];self.dirty=True;self.draft_edit_key=None
    def undo_action(self):
        if self.busy or not self.undo:return
        focus=QApplication.focusWidget()
        if isinstance(focus,(QPlainTextEdit,QTextEdit)) and focus.isVisible() and focus.document().isUndoAvailable():focus.undo();return
        if isinstance(focus,QLineEdit) and focus.isVisible() and focus.isUndoAvailable():focus.undo();return
        idx,pages,state,metadata=self.undo.pop();self.pages=pages;self.apply_errors.clear();self.qa_items=[];self.qa_list.clear()
        for p,r,(protected,original,tokens) in zip(self.pages,state,metadata):
            p.regions=r;p.protected_boxes=protected;p.import_boxes=original;p.txt_imports=tokens
        self.loading=True;self.idx=min(idx,max(0,len(self.pages)-1));self.rebuild_pages();self.page_list.setCurrentRow(self.idx);self.loading=False;self.refresh();self.dirty=True
    def change_page(self,index):
        if self.loading or not 0<=index<len(self.pages):return
        self.idx=index;self.refresh();self.view.verticalScrollBar().setValue(0)
    def refresh(self,select=-1):
        self._residual_tap=None;self._residual_key=None
        if not self.pages:
            self.idx=0;self.view.cancel_tool();self.view.scene().clear();self.view.scene().setSceneRect(0,0,0,0);self.overlay_items=[]
            self.loading=True;self.reg_list.clear();self.region_count.setText('0');self.loading=False;self.edit_region(-1);self.page_info.setText('Откройте изображения, папку или архив');self.set_warnings('');self.update_summary();return
        p=self.pages[self.idx]
        notices=[];rendered=set()
        ids=None
        if self.view_mode=="translated":
            ids={r.region_id for r in p.regions if has_export_result(r)}
        elif self.view_mode in ("mask","clean") and 0<=select<len(p.regions):
            ids={p.regions[select].region_id}
        mode="translated" if self.view_mode=="drafts" else self.view_mode
        # Pure capture for a manually requested, single-region clean preview. No detection here.
        tap={} if self.preview and mode=="clean" and 0<=select<len(p.regions) and len(ids or ())==1 else None
        im,w=render_page(p,preview=self.view_mode!="translated",notices=notices,mode=mode,region_ids=ids,rendered_ids=rendered,use_saved=self.view_mode=="translated",capture_clean=tap) if self.preview else (p.image,[])
        if tap and not w and p.regions[select].region_id in tap:
            from residual_review import fingerprint,permitted
            if permitted(p.regions[select]):
                self._residual_key=fingerprint(p,p.regions[select]);self._residual_tap=tap[p.regions[select].region_id]
        current_errors={}
        for warning in w:
            number,_,msg=warning.partition(": ")
            if number.isdigit() and 1<=int(number)<=len(p.regions):
                current_errors[p.regions[int(number)-1].region_id]=msg
        for i,r in enumerate(p.regions,1):
            if r.region_id in self.apply_errors and r.region_id not in current_errors:
                current_errors[r.region_id]=self.apply_errors[r.region_id]
                w.append(f"{i}: {current_errors[r.region_id]}")
        self.view.cancel_tool()
        s=self.view.scene();scroll=self.view.verticalScrollBar().value();hscroll=self.view.horizontalScrollBar().value();s.clear()
        raw=im.tobytes();q=QImage(raw,im.width,im.height,im.width*3,QImage.Format.Format_RGB888).copy();s.addPixmap(QPixmap.fromImage(q));s.setSceneRect(0,0,im.width,im.height)
        self.overlay_items=[]
        self.loading=True;self.reg_list.clear()
        for i,r in enumerate(p.regions,1):
            status="Утверждено, не проверено" if pending_legacy_approval(p,r) else "Ошибка" if r.region_id in current_errors else ("Готово" if r.approved and (r.applied or r.region_id in rendered) else ("Утверждено, не проверено" if r.approved else ("Применено, не утверждено" if r.applied else "Черновик")))
            self.reg_list.addItem(f"{status} · {i:02} {r.kind} | {r.text[:30] or 'Без текста'}")
            self.reg_list.item(i-1).setData(Qt.ItemDataRole.UserRole,{"status":status,"label":r.text.strip() or r.source_text.strip() or r.kind})
            self.reg_list.item(i-1).setToolTip(f"{i:02} · {r.kind}\n{r.text or 'Без текста'}"+("\nСтарое утверждение без сохранённого растра; проверьте заново." if pending_legacy_approval(p,r) else "\nВ экспорт попадёт предыдущий утверждённый перевод." if r.saved_approved else ""))
        self.region_count.setText(str(len(p.regions)))
        self.apply_region_filter(select)
        if 0<=select<len(p.regions):self.reg_list.setCurrentRow(select)
        self.loading=False;self.edit_region(select);self.draw_overlays(select);self.sync_preview()
        self.page_info.setText(f'{p.image.width} × {p.image.height} px\n{len(p.regions)} областей, {sum(r.approved and not pending_legacy_approval(p,r) for r in p.regions)} подтверждено\nРежим: {"предпросмотр" if self.preview else "оригинал"}')
        if mode=="mask" and any("Предварительная базовая маска" in n for n in notices):
            self.page_info.setText(self.page_info.text()+"\nПредварительная маска · без восстановления/утверждения")
        self.set_warnings('\n'.join(w+notices));self.view.verticalScrollBar().setValue(scroll);self.view.horizontalScrollBar().setValue(hscroll);self.update_summary()
    def open_residual_review(self):
        from residual_review import open_review
        return open_review(self)

    def show_warnings(self):
        self.warning_window.show();self.warning_window.raise_();self.warning_window.activateWindow()
    def set_warnings(self,message):
        self.warnings.setPlainText(message)
        n=len([line for line in message.splitlines() if line.strip()])
        self.warning_button.setText(f"Предупреждения ({n})");self.warning_button.setEnabled(bool(n))
        if n and not self.warning_shown_once:
            self.warning_shown_once=True;self.warning_window.show()
        elif not n:self.warning_window.hide()
    def set_region_filter(self,mode):
        self.region_filter=mode;self.apply_region_filter()
        selected=self.reg_list.currentRow()
        if selected>=0 and self.reg_list.item(selected).isHidden():
            self.reg_list.setCurrentRow(next((i for i in range(self.reg_list.count()) if not self.reg_list.item(i).isHidden()),-1))
    def apply_region_filter(self,select=-1):
        ready=0;count=self.reg_list.count()
        for i in range(count):
            if (self.reg_list.item(i).data(Qt.ItemDataRole.UserRole) or {}).get("status")=="Готово":ready+=1
        self.filter_buttons["all"].setText("Все")
        self.filter_buttons["ready"].setText(f"Готово {ready}")
        self.filter_buttons["review"].setText(f"К проверке {count-ready}")
        if 0<=select<count:
            good=(self.reg_list.item(select).data(Qt.ItemDataRole.UserRole) or {}).get("status")=="Готово"
            if (self.region_filter=="ready" and not good) or (self.region_filter=="review" and good):self.region_filter="all"
        for mode,btn in self.filter_buttons.items():btn.setChecked(mode==self.region_filter)
        for i in range(count):
            item=self.reg_list.item(i);good=(item.data(Qt.ItemDataRole.UserRole) or {}).get("status")=="Готово"
            item.setHidden((self.region_filter=="ready" and not good) or (self.region_filter=="review" and good))
    def selection_changed(self,j):
        if self.loading:return
        if 0<=j<self.reg_list.count() and self.reg_list.item(j).isHidden():
            self.apply_region_filter(j)
        if self.preview and self.view_mode in ("mask","clean"):
            self.refresh(j)
        else:self.edit_region(j);self.draw_overlays(j)
    def draw_overlays(self,select):
        if not self.pages:return
        scene=self.view.scene()
        for item in self.overlay_items:scene.removeItem(item)
        self.overlay_items=[]
        for j,r in enumerate(self.pages[self.idx].regions):
            x1,y1,x2,y2=r.box
            color=QColor('#ee78ff' if j==select else ('#43db91' if r.approved else '#ffc35d'))
            pen=QPen(color,2.4 if j==select else 1.5);pen.setCosmetic(True)
            item=scene.addPolygon(QPolygonF([QPointF(*v) for v in region_points(r)]),pen) if r.polygon else scene.addRect(x1,y1,x2-x1,y2-y1,pen)
            item.setZValue(1);self.overlay_items.append(item)
            if j==select and self.tool_combo.currentData() in ("brush","erase") and r.mask_strokes and self.view_mode!="mask":
                # The overlay shows the net manual additions only, clipped to
                # the selected shape. The actual generated mask is in Mask view.
                b=list(normalized_box(r.box,self.pages[self.idx].image))
                m=stroke_mask(r.mask_strokes,b);m[shape_mask(r,b)==0]=0
                rgba=np.zeros((*m.shape,4),np.uint8);rgba[:,:,:3]=[255,50,140];rgba[:,:,3]=m//2
                q=QImage(rgba.tobytes(),rgba.shape[1],rgba.shape[0],rgba.shape[1]*4,QImage.Format.Format_RGBA8888).copy()
                overlay=scene.addPixmap(QPixmap.fromImage(q));overlay.setPos(b[0],b[1]);overlay.setZValue(2);self.overlay_items.append(overlay)
            if j==select:
                cx=(x1+x2)/2;cy=(y1+y2)/2
                for x,y in (region_points(r) if r.polygon else [(x1,y1),(cx,y1),(x2,y1),(x2,cy),(x2,y2),(cx,y2),(x1,y2),(x1,cy)]):
                    item=QGraphicsRectItem(-4,-4,8,8)
                    item.setPen(QPen(QColor('#fff2ff'),1));item.setBrush(QColor('#d84bed'))
                    item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
                    item.setPos(x,y);item.setZValue(5);scene.addItem(item);self.overlay_items.append(item)
    def select_tool_mode(self,mode):
        i=self.tool_combo.findData(mode)
        if i==self.tool_combo.currentIndex():self.change_tool(i)
        else:self.tool_combo.setCurrentIndex(i)
    def set_preview_mode(self,mode):
        i=self.preview_select.findData(mode)
        if i==self.preview_select.currentIndex():self.change_preview(i)
        else:self.preview_select.setCurrentIndex(i)
    def sync_preview(self):
        mode=self.preview_select.currentData()
        for key,b in self.preview_buttons.items():b.setChecked(key==mode)
        self.preview_more.setToolTip(("Текущий режим: "+self.preview_select.currentText()) if mode not in self.preview_buttons else "Чистый фон / все черновики")
        self.preview_more.setText("⋯" if mode in self.preview_buttons else "⋯ ●")
    def run_import_step(self):
        self.import_text();self.sync_workflow(self.tabs.currentIndex())
    def sync_workflow(self,index):
        for i,b in enumerate(self.workflow_buttons):b.setChecked(i==[0,2,3][index] if 0<=index<=2 else False)
    def update_zoom(self):
        if hasattr(self,"zoom_label"):self.zoom_label.setText(f"{round(self.view.transform().m11()*100)}%")
    def zoom_by(self,val):
        if .08<self.view.transform().m11()*val<4:self.view.scale(val,val)
        self.update_zoom()
    def change_tool(self,index):
        self.view.cancel_tool();mode=self.tool_combo.currentData()
        self.finish_contour.setEnabled(mode=="polygon")
        for key,b in self.rail_buttons.items():b.setChecked(key==mode)
        if self.pages:self.draw_overlays(self.reg_list.currentRow())
        tips={"rect":"Перетащите рамку или её маркер.","polygon":"Ставьте точки, затем Enter или Замкнуть. Esc отменяет.","vertices":"Тяните точки. Щелчок по ребру добавляет точку; Alt+точка удаляет.","brush":"Рисуйте добавления внутри выбранной области.","erase":"Удаляйте пиксели маски, не затрагивая оригинал."}
        self.canvas_hint.setText(tips.get(mode,""));self.statusBar().showMessage(tips.get(mode,""),8000)

    def add_polygon(self,pts):
        try:
            p=self.pages[self.idx];pts,b=validate_polygon(pts,p.image)
            self.snapshot();p.regions.append(Region(b,polygon=pts));self.tabs.setCurrentIndex(1);self.refresh(len(p.regions)-1)
            self.tool_combo.setCurrentIndex(self.tool_combo.findData("vertices"))
        except Exception as e:self.error(e)

    def commit_polygon(self,j,pts):
        if not self.pages or j<0:return
        try:
            pts,b=validate_polygon(pts,self.pages[self.idx].image);self.resize_region(j,b,polygon=pts)
        except Exception as e:self.error(e)

    def rotate_contour(self):
        j=self.reg_list.currentRow()
        if not self.pages or j<0:return
        angle,ok=QInputDialog.getDouble(self,"Поворот контура","Угол поворота контура (градусы)",0,-180,180,1)
        if not ok or not angle:return
        r=self.pages[self.idx].regions[j];x,y,z,d=r.box;cx=(x+z)/2;cy=(y+d)/2
        a=math.radians(angle);co=math.cos(a);si=math.sin(a)
        pts=[[cx+(px-cx)*co-(py-cy)*si,cy+(px-cx)*si+(py-cy)*co] for px,py in region_points(r)]
        self.commit_polygon(j,pts)

    def paint_mask(self,j,rid,pts,erase):
        if not self.pages or not 0<=j<len(self.pages[self.idx].regions):return
        r=self.pages[self.idx].regions[j]
        if r.region_id!=rid or self.reg_list.currentRow()!=j:return
        if len(r.mask_strokes)>=2000:self.statusBar().showMessage("Слишком много штрихов. Сбросьте маску.",5000);return
        previous=copy.deepcopy(r);self.snapshot();remember_approved(r);r.mask_strokes.append({"points":pts,"erase":erase,"radius":self.brush_radius.value()})
        # The mask is independent of geometry, in original image coordinates.
        # Store selected backend/mask model before refreshing the inspector.
        r.text=self.text.toPlainText();r.kind=self.kind.currentText();r.align=self.align.currentText();r.valign=self.valign.currentData();r.size_mode=self.size_mode.currentData();r.size=self.size.value();r.color=self.color.currentData() or "#151515";r.background=self.background.currentText();r.cleanup_model=self.cleanup_model.currentData();r.mask_model=self.mask_model.currentData();r.mask_expand=self.mask_expand.value();r.two_pass=self.two_pass.isChecked();r.ocr_model=self.ocr_model.currentData();r.font=self.fontvalue;r.bold=self.bold.isChecked();r.italic=self.italic.isChecked();r.underline=self.underline.isChecked();r.outline=self.outline.isChecked();r.glow=self.glow.isChecked();r.glow_color=self.glow_color;r.glow_radius=self.glow_radius;r.force=self.force.isChecked();r.approved=False;r.applied=False
        if not self.validate_mask_edit(j,r,previous):return
        self.apply_errors.pop(r.region_id,None)
        with QSignalBlocker(self.preview_select):self.preview_select.setCurrentIndex(3)
        self.preview=True;self.view_mode="mask";self.refresh(j)

    def reset_manual_mask(self):
        j=self.reg_list.currentRow()
        if not self.pages or j<0:return
        r=self.pages[self.idx].regions[j]
        if not r.mask_strokes:return
        previous=copy.deepcopy(r);self.snapshot();remember_approved(r);r.mask_strokes=[];r.text=self.text.toPlainText();r.kind=self.kind.currentText();r.align=self.align.currentText();r.valign=self.valign.currentData();r.size_mode=self.size_mode.currentData();r.size=self.size.value();r.color=self.color.currentData() or "#151515";r.background=self.background.currentText();r.cleanup_model=self.cleanup_model.currentData();r.mask_model=self.mask_model.currentData();r.mask_expand=self.mask_expand.value();r.two_pass=self.two_pass.isChecked();r.ocr_model=self.ocr_model.currentData();r.font=self.fontvalue;r.bold=self.bold.isChecked();r.italic=self.italic.isChecked();r.underline=self.underline.isChecked();r.outline=self.outline.isChecked();r.glow=self.glow.isChecked();r.glow_color=self.glow_color;r.glow_radius=self.glow_radius;r.force=self.force.isChecked();r.approved=False;r.applied=False
        if not self.validate_mask_edit(j,r,previous):return
        self.apply_errors.pop(r.region_id,None);self.refresh(j)

    def validate_mask_edit(self,j,r,previous):
        if not (previous.applied or previous.approved):return True
        completed=set()
        if r.kind==BLOCK_KIND:r.approved=True
        _,errors=render_page(self.pages[self.idx],preview=True,region_ids={r.region_id},rendered_ids=completed)
        r.approved=False
        if errors or r.region_id not in completed:
            r.__dict__.update(copy.deepcopy(previous.__dict__))
            self.apply_errors[r.region_id]="Маска не применена; сохранён последний результат. "+(errors[0] if errors else "Область не обработана")
            with QSignalBlocker(self.preview_select):self.preview_select.setCurrentIndex(1)
            self.preview=True;self.view_mode="translated";self.refresh(j);return False
        r.applied=True;return True

    def resize_region(self,j,box,polygon=None):
        if not self.pages or j<0:return
        p=self.pages[self.idx];r=p.regions[j]
        try:
            b=list(normalized_box(box,p.image))
            if polygon is None and r.polygon:
                x,y,z,d=r.box
                polygon=[[b[0]+(px-x)*(b[2]-b[0])/(z-x),b[1]+(py-y)*(b[3]-b[1])/(d-y)] for px,py in r.polygon]
                polygon,b=validate_polygon(polygon,p.image)
            if b==r.box and (polygon is None or polygon==r.polygon):return
            # Preserve the just-edited content and styles in the right pane.
            self.snapshot();remember_approved(r)
            if self.reg_list.currentRow()==j:
                r.text=self.text.toPlainText();r.kind=self.kind.currentText();r.align=self.align.currentText();r.valign=self.valign.currentData();r.size_mode=self.size_mode.currentData();r.size=self.size.value();r.color=self.color.currentData() or '#151515';r.background=self.background.currentText();r.cleanup_model=self.cleanup_model.currentData();r.mask_model=self.mask_model.currentData();r.mask_expand=self.mask_expand.value();r.two_pass=self.two_pass.isChecked();r.ocr_model=self.ocr_model.currentData();r.font=self.fontvalue;r.bold=self.bold.isChecked();r.italic=self.italic.isChecked();r.underline=self.underline.isChecked();r.outline=self.outline.isChecked();r.glow=self.glow.isChecked();r.glow_color=self.glow_color;r.glow_radius=self.glow_radius;r.force=self.force.isChecked()
            r.box=b
            if polygon is not None:r.polygon=polygon
            r.approved=False;r.applied=False;self.apply_errors.pop(r.region_id,None)
            self.refresh(j);self.statusBar().showMessage('Область изменена. Проверьте предпросмотр и подтвердите заново.',6000)
        except Exception as e:self.error(e)
    def fit_width(self):
        if not self.pages:return
        self.view.resetTransform();ratio=max(.08,min(2,(self.view.viewport().width()-24)/self.pages[self.idx].image.width));self.view.scale(ratio,ratio);self.update_zoom()
    def select_at(self,x,y):
        hits=[]
        for i,r in enumerate(self.pages[self.idx].regions):
            x1,y1,x2,y2=r.box
            if region_contains(r,x,y):hits.append(((x2-x1)*(y2-y1),i))
        if hits:self.tabs.setCurrentIndex(1);self.reg_list.setCurrentRow(min(hits)[1])
    def add_box(self,box):
        try:
            p=self.pages[self.idx];b=list(normalized_box(box,p.image));self.snapshot();p.regions.append(Region(b));self.tabs.setCurrentIndex(1);self.refresh(len(p.regions)-1)
        except Exception as e:self.error(e)
    def draft_text_changed(self):
        if self.loading or self.editor_page is None or self.editor_region_id is None:return
        page=self.editor_page
        if not self.pages or page is not self.pages[self.idx]:return
        j=next((i for i,r in enumerate(page.regions) if r.region_id==self.editor_region_id),-1)
        if j<0:return
        r=page.regions[j];text=self.text.toPlainText()
        if text==r.text:return
        key=(id(page),r.region_id)
        if key!=self.draft_edit_key:self.snapshot();self.draft_edit_key=key
        was_ready=r.approved or r.applied
        remember_approved(r)
        r.text=text;r.approved=False;r.applied=False;self.apply_errors.pop(r.region_id,None);self.dirty=True
        if was_ready:
            cursor=self.text.textCursor();pos=cursor.position()
            self.refresh(j)
            cursor=self.text.textCursor();cursor.setPosition(min(pos,len(text)));self.text.setTextCursor(cursor)
            self.draft_edit_key=key
        else:
            item=self.reg_list.item(j)
            if item:
                item.setText(f"Черновик · {j+1:02} {r.kind} | {text[:30] or 'Без текста'}")
                item.setData(Qt.ItemDataRole.UserRole,{"status":"Черновик","label":text.strip() or r.source_text.strip() or r.kind})
                item.setToolTip(f"{j+1:02} · {r.kind}\n{text or 'Без текста'}")
            self.selected_status.setText("Черновик");self.apply_region_filter(j);self.update_summary()
        self.statusBar().showMessage("Черновик сохранён. Предыдущий утверждённый перевод остаётся в экспорте до нового утверждения." if r.saved_approved else "Черновик сохранён, примените и утвердите после проверки.",6000)
    def edit_region(self,j):
        if self.loading:return
        self.draft_edit_key=None
        with QSignalBlocker(self.text):self.text.clear()
        self.source_text.clear();self.approve.setChecked(False);self.editor_region_id=None;self.editor_page=None;self.crop_preview.clear();self.crop_preview.setText("Фрагмент");self.selected_title.setText("Область не выбрана");self.selected_status.clear()
        if not self.pages or j<0 or j>=len(self.pages[self.idx].regions):return
        r=self.pages[self.idx].regions[j];self.editor_region_id=r.region_id;self.editor_page=self.pages[self.idx]
        with QSignalBlocker(self.text):self.text.setPlainText(r.text)
        self.kind.setCurrentText(r.kind);self.align.setCurrentText(r.align);self.valign.setCurrentIndex(max(0,self.valign.findData(r.valign)));self.size_mode.setCurrentIndex(max(0,self.size_mode.findData(r.size_mode)));self.size.setValue(r.size);self.select_color(r.color);self.background.setCurrentText(r.background);self.cleanup_model.setCurrentIndex(max(0,self.cleanup_model.findData(r.cleanup_model)));self.mask_model.setCurrentIndex(max(0,self.mask_model.findData(r.mask_model)));self.ocr_model.setCurrentIndex(max(0,self.ocr_model.findData(r.ocr_model)));self.source_text.setPlainText(r.source_text);self.mask_expand.setValue(r.mask_expand);self.two_pass.setChecked(r.two_pass)
        self.selected_title.setText(f"Область {j+1:02}")
        item=self.reg_list.item(j);status=(item.data(Qt.ItemDataRole.UserRole) or {}).get("status","Черновик") if item else "Черновик";self.selected_status.setText(status if len(status)<22 else "К проверке")
        self.selected_status.setStyleSheet("background:#263a30;color:#93d4a0;border-radius:5px;padding:4px 6px" if status=="Готово" else "background:#3a3125;color:#e8c38b;border-radius:5px;padding:4px 6px")
        crop=self.pages[self.idx].image.crop(normalized_box(r.box,self.pages[self.idx].image));crop.thumbnail((90,94));q=QImage(crop.tobytes(),crop.width,crop.height,crop.width*3,QImage.Format.Format_RGB888).copy();self.crop_preview.setPixmap(QPixmap.fromImage(q))
        self.bold.setChecked(r.bold);self.italic.setChecked(r.italic);self.underline.setChecked(r.underline);self.outline.setChecked(r.outline);self.glow.setChecked(r.glow);self.glow_color=r.glow_color;self.glow_radius=r.glow_radius;self.force.setChecked(r.force);self.approve.setChecked(r.approved);self.fontvalue=r.font;self.font.setText(Path(r.font).name if r.font else 'Стандартный')
    def choose_font(self):
        f,_=QFileDialog.getOpenFileName(self,'Выбрать шрифт','','Fonts (*.ttf *.otf)')
        if f:self.fontvalue=f;self.font.setText(Path(f).name)
    def apply_region(self):
        j=self.reg_list.currentRow()
        if not self.pages or not 0<=j<len(self.pages[self.idx].regions):return
        p=self.pages[self.idx];r=p.regions[j]
        if self.editor_page is not p or self.editor_region_id!=r.region_id:
            self.refresh(j);self.set_warnings("Выбор области изменился. Проверьте текст и повторите применение.");return
        if self.draft_edit_key!=(id(p),r.region_id):self.snapshot()
        previous=copy.deepcopy(r)
        remember_approved(r)
        self.draft_edit_key=None;self.apply_errors.pop(r.region_id,None);r.applied=False
        r.text=self.text.toPlainText();r.kind=self.kind.currentText();r.align=self.align.currentText();r.valign=self.valign.currentData();r.size_mode=self.size_mode.currentData();r.size=self.size.value();r.color=self.color.currentData() or '#151515';r.background=self.background.currentText();r.cleanup_model=self.cleanup_model.currentData();r.mask_model=self.mask_model.currentData();r.mask_expand=self.mask_expand.value();r.two_pass=self.two_pass.isChecked();r.ocr_model=self.ocr_model.currentData();r.font=self.fontvalue;r.bold=self.bold.isChecked();r.italic=self.italic.isChecked();r.underline=self.underline.isChecked();r.outline=self.outline.isChecked();r.glow=self.glow.isChecked();r.glow_color=self.glow_color;r.glow_radius=self.glow_radius;r.force=self.force.isChecked();r.approved=self.approve.isChecked() and bool(r.text.strip()) and r.kind!='Звук' and not r.text.lstrip().startswith('[Звук]')
        if r.kind==BLOCK_KIND:
            r.text="";r.force=True
            if r.cleanup_model not in ("lama","anime_lama"):r.cleanup_model="lama"
            r.approved=False
            if self.approve.isChecked():
                r.approved=QMessageBox.question(self,"Утвердить восстановление блока","Вся выделенная область будет восстановлена. Проверьте границы и наличие разрешения на изменение. Продолжить?")==QMessageBox.StandardButton.Yes
                if not r.approved:
                    accepted=saved_result(previous) if previous.kind==BLOCK_KIND and not previous.approved else None
                    r.__dict__.update(copy.deepcopy((accepted or previous).__dict__))
                    self.refresh(j);self.statusBar().showMessage("Отменено: прежняя область и перевод сохранены.",6000);return
        elif r.kind==REVIEW_KIND:r.approved=False
        rejected=self.approve.isChecked() and not r.approved
        should_render=export_ready(r) or (is_translatable(r) and bool(r.text.strip()) and not r.text.lstrip().startswith("[Звук]"))
        if should_render:
            completed=set();notices=[];accepted={}
            _,errors=render_page(p,preview=True,notices=notices,region_ids={r.region_id},rendered_ids=completed,capture_approval=accepted,approval_checks=True)
            if errors or r.region_id not in completed or r.region_id not in accepted:
                reason=errors[0].partition(": ")[2] if errors else "Область не обработана"
                if previous.approved or previous.applied:
                    r.__dict__.update(copy.deepcopy(previous.__dict__))
                    self.apply_errors[r.region_id]="Новые настройки не применены. Последний успешный результат сохранён. Причина: "+reason
                else:
                    r.approved=False;r.applied=False;self.apply_errors[r.region_id]=reason
            else:
                r.applied=True
                if r.approved and requires_visual_review(notices):
                    r.approved=False;r._candidate_patch=accepted[r.region_id]
                    # Show the actual result before asking for a deliberate
                    # per-region approval; batch approval never asks this.
                    with QSignalBlocker(self.preview_select):self.preview_select.setCurrentIndex(self.preview_select.findData("drafts"))
                    self.preview=True;self.view_mode="drafts";self.sync_preview();self.refresh(j)
                    try:
                        reasons="\n".join(n.partition(": ")[2] for n in notices if "Требуется ручная проверка" in n)
                        r.approved=QMessageBox.question(self,"Ручная проверка результата","Проверьте именно показанный результат: нет ли исходных букв, повреждений рисунка и нечитаемого текста?\n"+reasons+"\nУтвердить эту проверенную область?")==QMessageBox.StandardButton.Yes
                    finally:
                        if hasattr(r,"_candidate_patch"):del r._candidate_patch
                if r.approved:r.approved_patch=accepted[r.region_id]
            view_mode="drafts" if r.applied and not r.approved else "translated"
            with QSignalBlocker(self.preview_select):self.preview_select.setCurrentIndex(self.preview_select.findData(view_mode))
            self.preview=True;self.view_mode=view_mode;self.sync_preview()
        if r.approved and r.applied and r.approved_patch is not None:r.saved_approved=None
        self.refresh(j)
        if r.saved_approved and not r.approved:self.statusBar().showMessage("В экспорт попадёт прежний утверждённый перевод; новый вариант требует утверждения.",9000)
        if rejected:self.set_warnings('Утверждение требует непустого перевода; звуки и спорные области не заменяются. Для плашки нужно отдельное подтверждение.')
        self.statusBar().showMessage("Новые настройки не применены; проверьте предупреждение" if r.region_id in self.apply_errors else ("В экспорт попадёт прежний утверждённый перевод; новый вариант требует утверждения." if r.saved_approved and not r.approved else ("Область применена" if r.applied else "Черновик сохранён")),9000)
        ct.event('apply',page=self.idx+1,region=j+1,model=r.cleanup_model,mask=r.mask_model,expand=r.mask_expand,two_pass=r.two_pass,status='approved' if r.approved else 'draft')
    def mark_block(self):
        j=self.reg_list.currentRow()
        if not self.pages or j<0:self.statusBar().showMessage("Выделите прямоугольник или выберите плашку",6000);return
        self.snapshot();r=self.pages[self.idx].regions[j];remember_approved(r)
        r.kind=BLOCK_KIND;r.text="";r.approved=False;r.applied=False;r.cleanup_model="anime_lama";r.force=True
        self.preview_select.setCurrentIndex(3);self.refresh(j)
        self.statusBar().showMessage("Проверьте границы маски, затем чистый фон и утвердите блок отдельно.",9000)
    def remove_region(self):
        j=self.reg_list.currentRow()
        if self.pages and j>=0:self.snapshot();self.pages[self.idx].regions.pop(j);self.refresh()
    def recognize_source(self):
        j=self.reg_list.currentRow()
        if not self.pages or j<0:return
        p=self.pages[self.idx];r=p.regions[j]
        mode=self.ocr_model.currentData()
        self.statusBar().showMessage("Распознавание оригинала…");QApplication.processEvents()
        old=copy.deepcopy(r)
        try:
            with ct.timed('ocr'):texts=recognize_originals(p.image,[r],mode)
            self.undo.append((self.idx,list(self.pages),[copy.deepcopy(q.regions) for q in self.pages],[(copy.deepcopy(q.protected_boxes),copy.deepcopy(q.import_boxes),copy.deepcopy(q.txt_imports)) for q in self.pages]))
            self.undo[-1][2][self.idx][j]=old
            self.undo=self.undo[-25:];self.dirty=True
            self.refresh(j);self.refresh(j);self.source_text.setPlainText(texts[0]);self.statusBar().showMessage(getattr(r,"_ocr_warning","") or "Оригинал распознан",7000)
        except Exception as e:self.error(e)
    def sort_detected(self,p,detector=None):
        mode=detector or self.detector.currentData()
        if mode in ("bubble","bubble_rtl"):
            from dialogue_detector import reading_order
            p.regions=reading_order(p.image,p.regions,mode=="bubble_rtl")
        else:p.regions.sort(key=lambda r:(r.box[1],r.box[0]))
    def rescan_drafts(self):
        if not self.pages or self.busy:return
        p=self.pages[self.idx]
        if QMessageBox.question(self,"Перепроверка черновиков","Заменить пустые неутверждённые области текущей страницы новыми результатами поиска? Переводы, утверждённые области и звуки сохранятся. Можно отменить Ctrl+Z.")!=QMessageBox.StandardButton.Yes:return
        try:
            with ct.timed("rescan"):new=suggest_regions(p.image,self.detector.currentData(),self.ocr_model.currentData())
            keep=[r for r in p.regions if has_export_result(r) or r.text.strip() or r.kind=="Звук"]
            detected=len(new);new=[r for r in new if not any(_intersect_for_ui(r.box,q.box) for q in keep)]
            for r in new:
                if is_translatable(r):r.cleanup_model="smart_adaptive";r.mask_model="hybrid";r.mask_expand=0
            self.snapshot();p.regions=keep+new;self.sort_detected(p);self.refresh();self.statusBar().showMessage(f"Перепроверено: {len(new)} новых, {detected-len(new)} пересекаются с сохранённой работой; они не изменены.",8000)
        except Exception as e:self.error(e)
    def auto_find(self):
        if not self.pages:return
        try:
            p=self.pages[self.idx]
            with ct.timed('detect'):new=suggest_regions(p.image,self.detector.currentData(),self.ocr_model.currentData())
            def overlap(a,b):
                return min(a[2],b[2])>max(a[0],b[0]) and min(a[3],b[3])>max(a[1],b[1])
            count_detected=len(new);new=[r for r in new if not any(overlap(r.box,s.box) for s in p.regions)]
            for r in new:
                if is_translatable(r):r.cleanup_model="smart_adaptive";r.mask_model="hybrid";r.mask_expand=0
            if new:self.snapshot();p.regions.extend(new);self.sort_detected(p);self.refresh()
            self.tabs.setCurrentIndex(1)
            self.statusBar().showMessage(f"Найдено {len(new)} областей, к проверке: {sum(r.kind==REVIEW_KIND for r in new)}. Пересечений со старыми: {count_detected-len(new)}, старые не изменены."+(" RT-DETR не установлен: использована геометрия и доступный OCR." if self.detector.currentData() in ("bubble","bubble_rtl") and not models_manager.installed("rt_detr") else ""),10000)
        except Exception as e:self.error(e)
    def confirm_import_mapping(self,entries):
        if not entries:return True
        msg=QMessageBox(self);msg.setIcon(QMessageBox.Icon.Warning)
        msg.setWindowTitle("Подтверждение привязки перевода")
        msg.setText(f"Нет надёжной исходной привязки или импортируется TXT. Проверьте {len(entries)} назначений до изменения проекта.")
        msg.setInformativeText("\n".join(entries[:5])+("\n… Остальные назначения в подробностях." if len(entries)>5 else ""))
        msg.setDetailedText("\n".join(entries));msg.setStandardButtons(QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No);msg.setDefaultButton(QMessageBox.StandardButton.No)
        return msg.exec()==QMessageBox.StandardButton.Yes
    def import_text(self):
        if not self.pages:return
        f,_=QFileDialog.getOpenFileName(self,'Импорт утверждённых реплик','','Текст / JSON / CSV (*.txt *.json *.csv)')
        if not f:return
        old_dirty=self.dirty;old_undo=list(self.undo);self.snapshot()
        try:
            path=Path(f);token=None;page=self.pages[self.idx]
            if path.suffix.lower()=='.json':rows=json.loads(path.read_text(encoding='utf-8-sig'))
            elif path.suffix.lower()=='.csv':
                with path.open(encoding='utf-8-sig',newline='') as inp:rows=[{k:v for k,v in row.items() if v not in ("",None)} for row in csv.DictReader(inp)]
            else:rows,token=txt_rows(path.read_text(encoding='utf-8-sig'),page,self.idx)
            confirm=self.confirm_import_mapping if token is not None or (isinstance(rows,list) and positional_import(rows)) else None
            report={}
            n=import_translations(rows,self.pages,self.idx,refine_boxes=path.suffix.lower()=='.json',refine_report=report,
                progress=lambda i,total:self.statusBar().showMessage(f"Уточнение областей: страница {i+1}/{total}"),confirm=confirm)
            if token is not None:page.txt_imports.append(token)
            self.apply_errors.clear();self.refresh();self.dirty=True
            msg=f'Импортировано {n} реплик.'
            if report:msg+=f" Уточнено: {report['changed']}; без уверенного совпадения: {report['unresolved']}."
            self.statusBar().showMessage(msg+' Проверьте области и подтвердите.',12000)
        except ImportCancelled:
            self.undo=old_undo;self.dirty=old_dirty;self.statusBar().showMessage("Импорт отменён. Проект не изменён.",6000)
        except Exception as e:
            self.undo=old_undo;self.dirty=old_dirty;self.refresh();self.error(e)
    def toggle_preview(self):
        if self.pages:self.preview_select.setCurrentIndex(0 if self.preview else 1)
    def export_page(self):
        if not self.pages:return
        page=self.pages[self.idx]
        if any(pending_legacy_approval(page,r) for r in page.regions):
            self.error("Старые утверждения без сохранённого растра: сначала проверьте и утвердите затронутые области.");return
        if not any(has_export_result(r) for r in page.regions):
            self.error('Нет утверждённых областей на текущей странице');return
        f,_=QFileDialog.getSaveFileName(self,'Сохранить копию текущей страницы',f'page_{self.idx+1:03}_ru.png','PNG (*.png)')
        if not f:return
        try:
            path=Path(f)
            if path.suffix.lower()!='.png':path=path.with_suffix('.png')
            if path.exists():raise FileExistsError('Выберите новое имя; существующий файл не изменён')
            notices=[]
            with ct.timed('export_page'):result,warnings=render_page(page,notices=notices)
            if warnings:raise ValueError('; '.join(warnings))
            with path.open('xb') as out:result.save(out,format='PNG')
            QMessageBox.information(self,'Готово',f'Копия сохранена:\n{path}'+('\n\n'+'\n'.join(notices) if notices else ''))
        except Exception as e:self.error(e)
    def export(self):
        if not self.pages:return
        if any(pending_legacy_approval(p,r) for p in self.pages for r in p.regions):
            self.error("Старые утверждения без сохранённого растра: сначала проверьте и утвердите затронутые области.");return
        total=sum(has_export_result(r) for p in self.pages for r in p.regions)
        if not total:self.error('Нет утверждённых областей');return
        if QMessageBox.question(self,'Экспорт',f'Экспортировать {len(self.pages)} страниц, обработать {total} утверждённых областей?')!=QMessageBox.StandardButton.Yes:return
        f,_=QFileDialog.getSaveFileName(self,'Экспорт ZIP','localized.zip','ZIP (*.zip)')
        if not f:return
        try:
            if Path(f).resolve()==Path(self.source).resolve() or any(Path(f).resolve()==Path(p.source or self.source).resolve() for p in self.pages):raise ValueError('Нельзя перезаписать оригинал')
            notices=[]
            with ct.timed('export_zip'):export_zip(self.pages,f,notices=notices)
            QMessageBox.information(self,'Готово',f'Архив сохранён:\n{f}'+('\n\n'+'\n'.join(notices) if notices else ''))
        except Exception as e:self.error(e)
    def add_color(self,name,value):
        px=QPixmap(16,16);px.fill(QColor(value));self.color.addItem(QIcon(px),name,value)
    def select_color(self,value):
        idx=self.color.findData(value)
        if idx<0:
            self.add_color("Свой цвет",value);idx=self.color.count()-1
        self.color.setCurrentIndex(idx)
    def custom_color(self,index):
        if self.color.itemData(index)!="custom":return
        color=QColorDialog.getColor(QColor("#151515"),self,"Цвет текста")
        self.select_color(color.name() if color.isValid() else "#151515")
    def rebuild_pages(self):
        old=self.loading;self.loading=True;self.page_list.clear()
        for i,p in enumerate(self.pages,1):
            thumb=p.image.copy();thumb.thumbnail((120,174))
            thumb=thumb.convert("RGB");raw=thumb.tobytes()
            icon=QIcon(QPixmap.fromImage(QImage(raw,thumb.width,thumb.height,thumb.width*3,QImage.Format.Format_RGB888).copy()))
            item=QListWidgetItem(icon,f"{i:02}  {Path(p.name).name}");item.setSizeHint(QSize(185,102));self.page_list.addItem(item)
        self.loading=old
    def add_files(self):
        files,_=QFileDialog.getOpenFileNames(self,"Добавить страницы","","Изображения и ZIP (*.png *.jpg *.jpeg *.webp *.bmp *.zip)")
        if files:self.append_paths(files)
    def append_paths(self,paths):
        if self.busy:return
        try:
            if not paths:return
            pages=append_sources(self.pages,paths);n=len(pages)-len(self.pages)
            if not n:self.statusBar().showMessage("Выбранные исходные файлы или записи архива уже добавлены",5000);return
            if not self.pages and not self.source:self.load(paths[0],pages)
            else:
                self.snapshot();self.pages=pages;self.rebuild_pages();self.page_list.setCurrentRow(self.idx);self.refresh()
            self.dirty=True;ct.event("append",count=n,pages=len(pages))
            self.statusBar().showMessage(f"Добавлено: {n} страниц",5000)
        except Exception as e:self.error(e)
    def remove_selected_pages(self):
        rows=sorted({self.page_list.row(item) for item in self.page_list.selectedItems()})
        if not rows and self.page_list.currentRow()>=0:rows=[self.page_list.currentRow()]
        self.remove_pages(rows)
    def clear_pages(self):
        self.remove_pages(range(len(self.pages)))
    def remove_pages(self,rows):
        if self.busy:return
        rows=sorted({i for i in rows if 0<=i<len(self.pages)})
        if not rows:return
        if QMessageBox.question(self,'Убрать страницы',f'Убрать {len(rows)} стр. из текущей главы? Исходные файлы останутся на диске. Действие можно отменить Ctrl+Z.')!=QMessageBox.StandardButton.Yes:return
        self.snapshot();old=self.idx;removed=set(rows)
        ids={r.region_id for i in rows for r in self.pages[i].regions}
        self.pages=[p for i,p in enumerate(self.pages) if i not in removed]
        for rid in ids:self.apply_errors.pop(rid,None)
        self.qa_items=[];self.qa_list.clear();self.qa_summary.setText('Список страниц изменился. Повторите проверку главы.')
        self.idx=max(0,min(old-sum(i<old for i in rows),len(self.pages)-1));self.loading=True;self.rebuild_pages();self.page_list.setCurrentRow(self.idx if self.pages else -1);self.loading=False;self.refresh();self.fit_width()
        self.statusBar().showMessage(f'Убрано страниц: {len(rows)}. Оригиналы сохранены.',6000)
    def move_page(self,d):
        if self.busy:return
        i=self.page_list.currentRow();j=i+d
        if not (0<=i<len(self.pages) and 0<=j<len(self.pages)):return
        self.snapshot();self.pages[i],self.pages[j]=self.pages[j],self.pages[i];self.idx=j;self.qa_items=[];self.qa_list.clear()
        self.rebuild_pages();self.page_list.setCurrentRow(j);self.refresh()
    def change_preview(self,index):
        mode=self.preview_select.currentData();self.preview=mode!="original";self.view_mode=mode if self.preview else "translated";self.sync_preview()
        if self.pages:self.refresh(self.reg_list.currentRow())
    def update_summary(self):
        total=sum(len(p.regions) for p in self.pages);approved=sum(has_export_result(r) and not pending_legacy_approval(p,r) for p in self.pages for r in p.regions)
        translated=sum(bool(r.text.strip()) for p in self.pages for r in p.regions)
        self.chapter_summary.setText(f"{len(self.pages)} стр.   ·   {approved}/{total} утверждено")
        self.page_count.setText(str(len(self.pages)));self.chapter_progress.setRange(0,max(1,total));self.chapter_progress.setValue(approved)
        label=Path(self.project or self.source).stem if self.source else "Нет проекта";self.project_menu.setText("Проект: "+(label[:24]+"…" if len(label)>24 else label));self.project_menu.setToolTip(label)
        for i,p in enumerate(self.pages):
            item=self.page_list.item(i)
            if item is not None:
                count=len(p.regions);done=sum(r.approved and not pending_legacy_approval(p,r) for r in p.regions);item.setText(f"{i+1:02} · {done}/{count}  {Path(p.name).stem}")
                item.setData(Qt.ItemDataRole.UserRole,{"count":count,"done":done,"name":Path(p.name).stem});item.setToolTip(f"{Path(p.name).name} · {done} из {count} областей утверждено")
        review=sum(r.kind=="Проверка" for p in self.pages for r in p.regions)
        required=[r for p in self.pages for r in p.regions if is_translatable(r)]
        missing=sum(not r.text.strip() for r in required)
        complete=sum(bool(p.regions) and not any(r.kind=="Проверка" or (is_translatable(r) and not (r.approved and r.text.strip())) for r in p.regions) for p in self.pages)
        self.chapter_overview.setText(f"Страниц: {len(self.pages)}\nОбластей: {total}\nПереведено: {translated}\nУтверждено: {approved}\nК проверке: {total-approved}\nСпорных кандидатов: {review}\nБез перевода: {missing}\nЛисты без известных пропусков: {complete}/{len(self.pages)}\nПолнота детекции требует проверки.")
    def progress(self,title):
        d=QProgressDialog(title,"Остановить",0,len(self.pages),self);d.setWindowModality(Qt.WindowModality.WindowModal);d.setMinimumDuration(0);d.setAutoClose(False);d.show();return d
    def scan_chapter(self):
        if not self.pages or self.busy:return
        self.busy=True;self.snapshot();d=self.progress("Обнаружение и OCR страниц…");errors=[];found=0;start=time.monotonic()
        mode=self.ocr_model.currentData();detector=self.detector.currentData();pending=[];skipped=0
        try:
            for i,p in enumerate(self.pages):
                d.setValue(i);d.setLabelText(f"Страница {i+1} из {len(self.pages)}");QApplication.processEvents()
                if d.wasCanceled():break
                try:
                    proposed=suggest_regions(p.image,detector,mode)
                    def conflict(r,s):
                        if detector in ("bubble","bubble_rtl") and (s.approved or s.applied or s.text.strip() or s.kind=="Звук"):return _intersect_for_ui(r.box,s.box)>0
                        return _overlap(r.box,s.box)>.4
                    new=[r for r in proposed if not any(conflict(r,s) for s in p.regions)]
                    skipped+=len(proposed)-len(new)
                    for r in new:
                        if is_translatable(r):r.cleanup_model="smart_adaptive";r.mask_model="hybrid";r.mask_expand=0
                    p.regions.extend(new);self.sort_detected(p,detector);found+=len(new)
                    targets=[r for r in p.regions if not r.source_text and not r.approved and is_translatable(r)]
                    if mode=="rapid":
                        if targets:recognize_originals(p.image,targets,mode)
                    else:pending.extend((p.image,r) for r in targets)
                except Exception as e:errors.append(f"Страница {i+1}: {type(e).__name__}");ct.event("scan",page=i+1,error=type(e).__name__)
            if pending and not d.wasCanceled():
                batches=(len(pending)+35)//36;d.setMaximum(len(self.pages)+batches)
                for startidx in range(0,len(pending),36):
                    d.setValue(len(self.pages)+startidx//36);d.setLabelText(f"OCR: {startidx} / {len(pending)} областей");QApplication.processEvents()
                    if d.wasCanceled():break
                    try:recognize_originals_many(pending[startidx:startidx+36],mode)
                    except Exception as e:
                        errors.append(f"OCR {startidx+1}–{min(len(pending),startidx+36)}: {type(e).__name__}");ct.event("scan",error=type(e).__name__);break
        finally:
            d.close();self.busy=False;self.refresh();ct.event("scan_chapter",pages=len(self.pages),regions=found,elapsed_ms=round((time.monotonic()-start)*1000),warning_count=len(errors))
        self.statusBar().showMessage(f"Новых областей: {found}. Пропущено пересечений: {skipped}. Ошибок: {len(errors)}. Сохраните проект.",10000)
        if errors:self.qa_summary.setText("\n".join(errors[:8]))
    def export_source_text(self):
        if not self.pages:return
        f,_=QFileDialog.getSaveFileName(self,"Экспорт оригиналов","chapter_source.json","JSON (*.json)")
        if not f:return
        try:
            rows=export_translation_rows(self.pages)
            with Path(f).open("x",encoding="utf-8") as o:json.dump(rows,o,ensure_ascii=False,indent=2)
            self.statusBar().showMessage("Оригиналы и номера областей сохранены",5000)
        except Exception as e:self.error(e)
    def export_pngs(self):
        if not self.pages:return
        selected=sorted({self.page_list.row(x) for x in self.page_list.selectedItems()})
        mode,ok=QInputDialog.getItem(self,"Экспорт PNG","Страницы",["Вся глава","Выбранные страницы"],0,False)
        if not ok:return
        folder=QFileDialog.getExistingDirectory(self,"Папка для готовых PNG")
        if not folder:return
        try:
            with ct.timed("export_png"):paths=export_png_batch(self.pages,folder,None if mode=="Вся глава" else selected)
            QMessageBox.information(self,"Готово",f"Сохранено PNG: {len(paths)}")
        except Exception as e:self.error(e)
    def auto_style(self):
        j=self.reg_list.currentRow()
        if not self.pages or j<0:return
        try:
            p=self.pages[self.idx];r=copy.deepcopy(p.regions[j])
            if not r.source_text:recognize_originals(p.image,[r],self.ocr_model.currentData())
            r.kind=self.kind.currentText();style,msg=ct.estimate_style(p,r)
            self.fontvalue=style["font"];self.font.setText(Path(self.fontvalue).name);self.size.setValue(style["size"]);self.select_color(style["color"]);self.bold.setChecked(style["bold"]);self.italic.setChecked(style["italic"]);self.outline.setChecked(style.get("outline",False));self.glow.setChecked(style.get("glow",False));self.glow_color=style.get("glow_color","#ae667a");self.glow_radius=style.get("glow_radius",3)
            self.statusBar().showMessage(msg+" · примените к области после проверки",9000)
        except Exception as e:self.error(e)
    def save_style(self):
        if not self.pages or self.reg_list.currentRow()<0:return
        try:
            presets=ct.styles_read();name=self.kind.currentText()
            presets[name]={"font":self.fontvalue,"color":self.color.currentData(),"size":self.size.value(),"align":self.align.currentText(),"valign":self.valign.currentData(),"size_mode":self.size_mode.currentData(),"bold":self.bold.isChecked(),"italic":self.italic.isChecked(),"underline":self.underline.isChecked(),"outline":self.outline.isChecked(),"glow":self.glow.isChecked(),"glow_color":self.glow_color,"glow_radius":self.glow_radius}
            ct.styles_write(presets);self.statusBar().showMessage(f"Пресет «{name}» сохранён",5000)
        except Exception as e:self.error(e)
    def apply_style_batch(self):
        try:
            presets=ct.styles_read()
            if not presets:raise ValueError("Сначала сохраните хотя бы один стиль")
            if QMessageBox.question(self,"Стиль главы","Применить сохранённые стили по типам к неутверждённым областям всей главы?")!=QMessageBox.StandardButton.Yes:return
            self.snapshot();n=0
            for p in self.pages:
                for r in p.regions:
                    if not r.approved and is_translatable(r) and r.kind in presets:ct.apply_style(r,presets[r.kind]);r.applied=False;n+=1
            self.refresh();self.statusBar().showMessage(f"Стиль применён: {n}",5000)
        except Exception as e:self.error(e)
    def import_font(self):
        f,_=QFileDialog.getOpenFileName(self,"Добавить разрешённый шрифт","","Fonts (*.ttf *.otf)")
        if not f:return
        if QMessageBox.question(self,"Разрешение на копирование","Подтвердите, что лицензия шрифта позволяет сохранить его в библиотеке программы.")!=QMessageBox.StandardButton.Yes:return
        try:
            self.fontvalue=str(ct.import_font(f));self.font.setText(Path(f).name);self.statusBar().showMessage("Шрифт с кириллицей добавлен в локальную библиотеку",6000)
        except Exception as e:self.error(e)
    def auto_styles_chapter(self):
        if not self.pages or self.busy:return
        if QMessageBox.question(self,"Автоподбор","Подобрать приблизительные стили для всех неутверждённых областей? Утверждённые правки сохранены.")!=QMessageBox.StandardButton.Yes:return
        self.snapshot();self.busy=True;d=self.progress("Подбор похожих стилей…");n=0;err=0
        try:
            for i,p in enumerate(self.pages):
                d.setValue(i);QApplication.processEvents()
                if d.wasCanceled():break
                for r in p.regions:
                    if r.approved or not is_translatable(r):continue
                    try:
                        style,_=ct.estimate_style(p,r);ct.apply_style(r,style);r.applied=False;n+=1
                    except Exception:err+=1
        finally:d.close();self.busy=False;self.refresh()
        self.statusBar().showMessage(f"Подобрано стилей: {n} · ошибок {err}",7000)
    def approve_chapter(self):
        if not self.pages:return
        targets=[(p,r) for p in self.pages for r in p.regions if (not r.approved or (getattr(p,"_approval_manifest_required",False) and r.approved_patch is None)) and r.text.strip() and is_translatable(r) and not r.text.lstrip().startswith("[Звук]")]
        if not targets:return
        if QMessageBox.question(self,"Утверждение главы",f"Подтвердить, что вы проверили все {len(targets)} непустых переводов? Области с ошибкой восстановления или размещения текста останутся неутверждёнными.")!=QMessageBox.StandardButton.Yes:return
        self.snapshot();n=0;self.busy=True;d=self.progress("Проверка и утверждение областей…");done=0
        try:
            d.setMaximum(len(targets))
            for p,r in targets:
                d.setValue(done);QApplication.processEvents()
                if d.wasCanceled():break
                completed=set();notices=[];accepted={};_,errors=render_page(p,preview=True,notices=notices,region_ids={r.region_id},rendered_ids=completed,capture_approval=accepted,approval_checks=True)
                if not errors and r.region_id in completed and r.region_id in accepted and not requires_visual_review(notices):
                    r.approved=True;r.applied=True;r.approved_patch=accepted[r.region_id];r.saved_approved=None;n+=1;self.apply_errors.pop(r.region_id,None)
                else:
                    r.approved=False;r.applied=not errors and r.region_id in completed
                    self.apply_errors[r.region_id]=errors[0].partition(": ")[2] if errors else ("Требуется ручная проверка результата; откройте область и утвердите отдельно" if requires_visual_review(notices) else "Область не обработана")
                done+=1
        finally:d.close();self.busy=False
        self.refresh();self.statusBar().showMessage(f"Утверждено: {n} из {len(targets)}",6000)
    def check_chapter(self,deep):
        if not self.pages or self.busy:return
        self.busy=True;self.qa_items=[];self.qa_list.clear();d=self.progress("Контроль качества…");start=time.monotonic()
        try:
            for i,p in enumerate(self.pages):
                d.setValue(i);d.setLabelText(f"Проверка страницы {i+1}");QApplication.processEvents()
                if d.wasCanceled():break
                try:issues=ct.inspect_page(p,deep)
                except Exception as e:issues=[(-1,type(e).__name__)]
                for j,msg in issues:
                    self.qa_items.append((i,j,msg));self.qa_list.addItem(f"{i+1:02} · {j+1 if j>=0 else '—'}  {msg}")
        finally:
            d.close();self.busy=False;self.qa_summary.setText(f"Найдено: {len(self.qa_items)} мест для проверки");ct.event("qa",count=len(self.qa_items),elapsed_ms=round((time.monotonic()-start)*1000))
    def open_issue(self,item):
        i=self.qa_list.row(item)
        if not 0<=i<len(self.qa_items):return
        page,reg,_=self.qa_items[i];self.page_list.setCurrentRow(page);self.reg_list.setCurrentRow(reg);self.tabs.setCurrentIndex(1)
    def retry_smart(self):
        j=self.reg_list.currentRow()
        if not self.pages or j<0:self.statusBar().showMessage("Сначала выберите область",5000);return
        r=self.pages[self.idx].regions[j]
        # Never reinterpret a user-drawn mask or explicit fill as an entire
        # rectangle. This button prepares automatic defaults, not consent to
        # discard stored OR uncommitted manual choices.
        if (r.mask_strokes or r.polygon or r.mask_model=="manual" or self.mask_model.currentData()=="manual"
            or r.background in ("white","black") or self.background.currentText() in ("white","black")):
            self.statusBar().showMessage("Сохранены ручная маска, контур и фон. Для автоматического клина измените их явно.",8000)
            return
        model=("anime_lama" if r.cleanup_model!="anime_lama" else "lama") if r.kind==BLOCK_KIND else "smart_adaptive"
        if model=="smart_adaptive":
            cache=getattr(self.pages[self.idx],"_restore_cache",{})
            for key in list(cache):
                if isinstance(key,tuple) and len(key)>2 and key[0]=="smart0933" and key[-1]==r.region_id:
                    cache.pop(key,None)
        self.cleanup_model.setCurrentIndex(self.cleanup_model.findData(model));self.mask_model.setCurrentIndex(self.mask_model.findData("hybrid"));self.mask_expand.setValue(max(4,r.mask_expand) if r.kind==BLOCK_KIND else 0);self.two_pass.setChecked(False);self.tabs.setCurrentIndex(1)
        self.statusBar().showMessage("Настройки умной очистки подготовлены. Нажмите «Применить к области»; предыдущий результат сохранён до проверки.",8000)
    def open_logs(self):
        ct.LOG.mkdir(parents=True,exist_ok=True);QDesktopServices.openUrl(QUrl.fromLocalFile(str(ct.LOG)))
    def open_model_manager(self):
        dialog=ModelDialog(self);dialog.exec()
        if not self.pages:self.ocr_model.setCurrentIndex(max(0,self.ocr_model.findData(models_manager.preferred_ocr())))
    def export_diagnostics(self):
        if QMessageBox.question(self,"Диагностика","В ZIP попадут версия, ОС и технические события. Тексты, картинки, имена файлов и личные пути не записываются. Создать ZIP?")!=QMessageBox.StandardButton.Yes:return
        f,_=QFileDialog.getSaveFileName(self,"Диагностика","NeonType_diagnostics.zip","ZIP (*.zip)")
        if f:
            try:ct.diagnostics(f);self.statusBar().showMessage("Диагностика сохранена",5000)
            except Exception as e:self.error(e)
    def closeEvent(self,e):
        ctrl=getattr(self,"update_controller",None)
        if ctrl and ctrl.checker and ctrl.checker.isRunning():ctrl.checker.wait(16000)
        if ctrl and ctrl.downloader and ctrl.downloader.isRunning():ctrl.downloader.cancel.set();e.ignore();return
        if self.confirm_switch():e.accept()
        else:e.ignore()

def main():
    if len(sys.argv)>1 and sys.argv[1]=='--residual-review-worker':
        from residual_worker import main_worker
        return main_worker(sys.argv[2:])
    app=QApplication(sys.argv);app.setApplicationName('Neon Type');app.setWindowIcon(QIcon(str(models_manager.HERE/'app.ico')))
    ct.event('startup',os=sys.platform,status='started');app.aboutToQuit.connect(lambda:ct.event('shutdown',status='ok'))
    prior=sys.excepthook
    def exception_hook(t,v,tb):
        ct.event('uncaught_exception',error=t.__name__,status='error');prior(t,v,tb)
    sys.excepthook=exception_hook
    win=Window();win.setWindowIcon(app.windowIcon());ct.event('startup',status='ok')
    if '--residual0935-smoke-test' in sys.argv:
        try:
            from tests.test_v0935 import run
            return run(win)
        except Exception:
            import traceback
            Path("residual0935_smoke_error.txt").write_text(traceback.format_exc(),encoding="utf-8");return 45
    if '--guard0934-smoke-test' in sys.argv:
        try:
            from tests.test_v0934 import run
            return run(win)
        except Exception:
            import traceback
            Path("guard0934_smoke_error.txt").write_text(traceback.format_exc(),encoding="utf-8");return 39
    if '--smart0933-smoke-test' in sys.argv:
        try:
            from tests.test_v0933 import run
            return run(win)
        except Exception:
            import traceback
            Path("smart0933_smoke_error.txt").write_text(traceback.format_exc(),encoding="utf-8");return 38
    if '--stabilize0932-smoke-test' in sys.argv:
        try:
            from tests.test_v0932 import run
            return run(win)
        except Exception:
            import traceback
            Path("stabilize0932_smoke_error.txt").write_text(traceback.format_exc(),encoding="utf-8");return 37
    if '--stabilize0931-smoke-test' in sys.argv:
        try:
            from tests.test_v0931 import run
            return run(win)
        except Exception:
            import traceback
            Path("stabilize0931_smoke_error.txt").write_text(traceback.format_exc(),encoding="utf-8");return 36
    if '--adaptive093-smoke-test' in sys.argv:
        try:
            from tests.test_v093 import run
            return run(win)
        except Exception:
            import traceback
            Path("adaptive093_smoke_error.txt").write_text(traceback.format_exc(),encoding="utf-8");return 35
    if '--p1-closure-smoke-test' in sys.argv:
        try:
            from tests.test_v0922 import run
            return run(win)
        except Exception:
            import traceback
            Path("p1_closure_smoke_error.txt").write_text(traceback.format_exc(),encoding="utf-8");return 34
    if '--p1-smoke-test' in sys.argv:
        try:
            from tests.test_v0921 import run
            return run(win)
        except Exception:
            import traceback
            Path("p1_smoke_error.txt").write_text(traceback.format_exc(),encoding="utf-8");return 33
    if '--dialogue-smoke-test' in sys.argv:
        try:
            from tests.test_v092 import run
            return run(win)
        except Exception:
            import traceback
            Path("dialogue_smoke_error.txt").write_text(traceback.format_exc(),encoding="utf-8");return 32
    if '--stability-smoke-test' in sys.argv:
        try:
            from tests.test_v091 import run
            return run(win)
        except Exception:
            import traceback
            Path('stability_smoke_error.txt').write_text(traceback.format_exc(),encoding='utf-8');return 31
    if '--manager-smoke-test' in sys.argv:
        from tests.test_v090 import test_manager
        return test_manager()
    if '--adaptive-smoke-test' in sys.argv:
        try:
            from tests.test_v089 import run
            win.show();app.processEvents();return run(win)
        except Exception:
            import traceback
            traceback.print_exc()
            return 1
    if '--quality-smoke-test' in sys.argv:
        try:
            from tests.test_v088 import run
            win.show();app.processEvents();return run(win)
        except Exception:
            import traceback
            Path('quality_smoke_error.txt').write_text(traceback.format_exc(),encoding='utf-8');return 25
    if '--review-smoke-test' in sys.argv:
        try:
            from tests.test_v087 import run
            win.show();app.processEvents();return run(win)
        except Exception:
            import traceback
            Path('review_smoke_error.txt').write_text(traceback.format_exc(),encoding='utf-8');return 24
    if '--graphite-smoke-test' in sys.argv:
        try:
            from tests.test_v086 import run
            win.show();app.processEvents();return run(win)
        except Exception:
            import traceback
            Path('graphite_smoke_error.txt').write_text(traceback.format_exc(),encoding='utf-8');return 23
    if '--warnings-smoke-test' in sys.argv:
        try:
            from tests.test_warning_dialog import run
            win.show();app.processEvents();return run(win)
        except Exception as e:
            Path('warnings_smoke_error.txt').write_text(repr(e),encoding='utf-8');return 21
    if '--inspector-smoke-test' in sys.argv:
        try:
            from tests.test_inspector_splitter import run
            win.show();app.processEvents();return run(win)
        except Exception as e:
            Path('inspector_smoke_error.txt').write_text(repr(e),encoding='utf-8');return 20
    if '--font-smoke-test' in sys.argv:
        try:
            from tests.test_font_matching import run
            win.show();app.processEvents();return run(win)
        except Exception as e:
            Path('font_smoke_error.txt').write_text(repr(e),encoding='utf-8');return 19
    if '--block-smoke-test' in sys.argv:
        try:
            from tests.test_v071 import run
            win.show();app.processEvents();return run(win)
        except Exception as e:
            Path('block_smoke_error.txt').write_text(repr(e),encoding='utf-8');return 18
    if '--chapter-smoke-test' in sys.argv:
        try:
            from tests.test_v070 import run
            win.show();app.processEvents();return run(win)
        except Exception as e:
            Path('chapter_smoke_error.txt').write_text(repr(e),encoding='utf-8');return 17
    if '--geometry-smoke-test' in sys.argv:
        try:
            from tests.test_v085 import run
            win.show();app.processEvents();return run(win)
        except Exception:
            import traceback
            Path("geometry_smoke_error.txt").write_text(traceback.format_exc(),encoding="utf-8");return 22
    if '--apply-smoke-test' in sys.argv:
        try:
            from tests.test_v084 import run
            win.show();app.processEvents();return run(win)
        except Exception:
            import traceback
            Path("apply_smoke_error.txt").write_text(traceback.format_exc(),encoding="utf-8");return 21
    if '--coverage-smoke-test' in sys.argv:
        try:
            import cv2, tempfile, ctd_adapter
            im=Image.new("RGB",(160,80),"#b2d8e6")
            rgb=np.array(im)
            # Known dense glyph mask, below the base safety limit but above
            # 75 percent after user-requested dilation.
            base=np.zeros((80,160),np.uint8)
            for x in range(6,154,12):base[5:75,x:x+6]=255
            rgb[base>0]=[25,25,25]
            im=Image.fromarray(rgb)
            old=ctd_adapter.glyph_mask
            ctd_adapter.glyph_mask=lambda crop:base.copy()
            try:
                clean,mask=restore_text_background(im,(178,216,230),True,"opencv","ctd",mask_expand=4)
                assert np.mean(mask>0)>.75
                assert np.array_equal(np.array(clean)[mask==0],rgb[mask==0])
                assert np.any(np.array(clean)[mask>0]!=rgb[mask>0])
                reg=Region([0,0,160,80],text="Test",approved=True,force=True,mask_model="ctd",mask_expand=4)
                page=Page("synthetic",im,[reg])
                for _ in range(2):
                    notices=[];result,errors=render_page(page,notices=notices)
                    assert not errors,errors
                    assert notices,notices
                    assert result.tobytes()!=im.tobytes()
                win.load("synthetic",[page]);win.preview=True;win.refresh(0)
                assert win.warnings.toPlainText()
                with tempfile.TemporaryDirectory() as d:
                    notices=[];target=Path(d)/"test.zip"
                    export_zip([page],target,notices=notices)
                    assert target.exists() and notices
            finally:ctd_adapter.glyph_mask=old
            return 0
        except Exception as e:
            Path("coverage_smoke_error.txt").write_text(repr(e),encoding="utf-8");return 16
    if '--mask-smoke-test' in sys.argv:
        try:
            im=Image.new("RGB",(410,180),"#b2d8e6")
            ImageDraw.Draw(im).text((65,60),"ORIGINAL",font=ImageFont.truetype(font_path(),35),fill="black",stroke_width=2,stroke_fill="white")
            bg,_=assess_background(im);before=np.array(im)
            _,base=restore_text_background(im,bg,True,"lama")
            clean,expanded=restore_text_background(im,bg,True,"lama",mask_expand=4,two_pass=True)
            assert np.count_nonzero(expanded)>np.count_nonzero(base)
            assert np.array_equal(before[expanded==0],np.array(clean)[expanded==0])
            assert np.any(before[expanded>0]!=np.array(clean)[expanded>0])
            reg=Region([0,0,410,180],text="Test",approved=True,force=True,cleanup_model="lama",mask_expand=4,two_pass=True)
            p=Page("synthetic",im,[reg]); win.load("synthetic",[p]);win.reg_list.setCurrentRow(0)
            assert win.mask_expand.value()==4 and win.two_pass.isChecked()
            win.mask_expand.setValue(6);win.two_pass.setChecked(False)
            from unittest.mock import patch
            # Explicitly simulate the user's affirmative visual review in
            # this offscreen regression. Never wait for an invisible modal.
            with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes):
                win.apply_region()
            assert reg.mask_expand==6 and not reg.two_pass
            _,warn=render_page(p);assert not warn,warn
            return 0
        except Exception as e:
            Path("mask_smoke_error.txt").write_text(repr(e),encoding="utf-8");return 15
    if '--ai-smoke-test' in sys.argv:
        try:
            from ctd_adapter import detect_regions
            im=Image.new("RGB",(480,180),"white")
            ImageDraw.Draw(im).text((50,55),"HELLO WORLD",font=ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf",40),fill="black")
            assert win.cleanup_model.findData("flux")<0 and win.mask_model.findData("ctd")>=0
            assert win.ocr_model.findData("hayai")>=0 and win.ocr_model.findData("paddle")>=0
            assert detect_regions(im)
            reg=Region([15,20,465,155])
            for mode in ("hayai","paddle"):
                answer=recognize_originals(im,[reg],mode)[0].upper()
                assert "HELLO" in answer and "WORLD" in answer,(mode,answer)
            bg,_=assess_background(im)
            image,mask=restore_text_background(im,bg,True,"lama","ctd")
            a,b=np.array(im),np.array(image)
            assert mask.any() and np.array_equal(a[mask==0],b[mask==0]) and np.any(a[mask>0]!=b[mask>0])
            return 0
        except Exception as e:
            Path('ai_smoke_error.txt').write_text(repr(e),encoding='utf-8')
            return 14
    if '--lama-smoke-test' in sys.argv:
        try:
            im=Image.new('RGB',(320,140),'#b2d8e6');d=ImageDraw.Draw(im)
            d.text((25,45),'ORIGINAL',font=ImageFont.truetype(font_path(),30),fill='black')
            before=np.array(im)
            for mode in ('lama','anime_lama'):
                bg,_=assess_background(im)
                clean,mask=restore_text_background(im,bg,True,mode)
                assert mask.any() and np.array_equal(before[mask==0],np.array(clean)[mask==0])
                assert np.any(before[mask>0]!=np.array(clean)[mask>0])
                r=Region([0,0,320,140],text='Test',approved=True,force=True,cleanup_model=mode)
                p=Page('synthetic',im,[r]);_,warn=render_page(p)
                assert not warn,warn
                win.load('synthetic',[p]);win.reg_list.setCurrentRow(0)
                assert win.cleanup_model.currentData()==mode
            return 0
        except Exception as e:
            Path('lama_smoke_error.txt').write_text(repr(e),encoding='utf-8');return 13
    if '--background-smoke-test' in sys.argv:
        try:
            yy,xx=np.mgrid[:180,:510]
            a=np.stack([135+60*(yy/180)+15*np.sin(xx/30),180+40*(yy/180)+12*np.cos(xx/40),215+20*np.cos((xx+yy)/35)],axis=2).clip(0,255).astype('uint8')
            im=Image.fromarray(a);d=ImageDraw.Draw(im);f=ImageFont.truetype(font_path(),31)
            d.text((255,90),'ORIGINAL',font=f,fill='black',stroke_width=1,stroke_fill='white',anchor='mm')
            before=np.asarray(im);bg,_=assess_background(im)
            clean,mask=restore_text_background(im,bg,True);after=np.asarray(clean)
            glyph=np.any(before!=a,axis=2)
            if not np.array_equal(before[mask==0],after[mask==0]):return 7
            if (mask[glyph]>0).mean()<.8:return 8
            if np.mean(mask>0)>.3:return 9
            p=Page('synthetic',im,[Region([0,0,510,180],text='Проверка',approved=True,force=True)])
            rendered,warn=render_page(p)
            if warn:return 10
            # Corner and background outside the mask MUST stay intact.
            if not np.array_equal(np.asarray(rendered)[:30],before[:30]):return 11
            return 0
        except Exception as e:
            Path('background_smoke_error.txt').write_text(repr(e),encoding='utf-8');return 12
    if '--ocr-smoke-test' in sys.argv:
        im=Image.new('RGB',(720,1600),'#e3a8b8')
        d=ImageDraw.Draw(im);d.rounded_rectangle((100,100,620,340),radius=60,fill='white',outline='black',width=4)
        d.text((230,185),'ORIGINAL',font=ImageFont.truetype(font_path(),33),fill='black')
        try:
            boxes=suggest_regions(im)
            return 0 if len(boxes)==1 else 4
        except Exception as e:
            # Write a local diagnostic only if the caller runs explicit smoke test.
            Path('ocr_smoke_error.txt').write_text(repr(e),encoding='utf-8');return 5
    if '--smoke-test' in sys.argv:
        print('GUI constructed successfully');return 0
    win.show()
    if models_manager.needs_initial_setup():
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0,win.open_model_manager)
    return app.exec()
if __name__=='__main__':sys.exit(main())



