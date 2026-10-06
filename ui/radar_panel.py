"""
Radar widget ve sistem durum paneli.
"""
import math
import time
from typing import List

from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import (
    QPainter, QPen, QBrush, QRadialGradient, QLinearGradient, QColor,
)
from PyQt6.QtWidgets import QWidget

from core.constants import (
    COL_CYAN, COL_CYAN_DIM,
    COL_RED, COL_RED_MID,
    COL_GREEN, COL_AMBER, COL_BLUE, COL_BLUE_DIM,
    COL_TEXT, COL_PANEL, COL_PANEL_EDGE,
    _FONT_MONO_7, _FONT_MONO_9, _FONT_MONO_10B,
    MIN_AZIMUT, MAX_AZIMUT, MERKEZ_AZIMUT, VARSAYILAN_GOV,
    ANIMASYON_ADIM_HZ,
)
from core.models import Hedef


class RadarWidget(QWidget):
    """
    Dairesel radar / mini harita.
    Açı dönüşümü: ekran_açısı = 157.5° − dünya_açısı
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.azimut = MERKEZ_AZIMUT
        self.gov    = VARSAYILAN_GOV
        self._hedefler: List[Hedef] = []
        self._tik = 0
        self._t0 = time.monotonic()
        self.setFixedSize(260, 260)

    def hedefleri_ayarla(self, lst): self._hedefler = lst

    def paintEvent(self, _event):
        # Tarama hızı çizim sayısına değil gerçek zamana bağlı (bkz. ANIMASYON_ADIM_HZ)
        self._tik = int((time.monotonic() - self._t0) * ANIMASYON_ADIM_HZ)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s  = min(self.width(), self.height())
        cx, cy = self.width()//2, self.height()//2
        r  = s//2 - 14

        # Arka plan
        gr = QRadialGradient(QPointF(cx, cy), r)
        gr.setColorAt(0, QColor(5, 12, 5, 230))
        gr.setColorAt(1, QColor(2, 5, 2, 250))
        p.setBrush(QBrush(gr))
        p.setPen(QPen(COL_CYAN_DIM, 1.5))
        p.drawEllipse(QPointF(cx, cy), r, r)

        # Halkalar
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 255, 255, 18), 1))
        for o in (0.25, 0.5, 0.75, 1.0):
            p.drawEllipse(QPointF(cx, cy), r*o, r*o)
        p.setPen(QPen(QColor(0, 255, 255, 12), 1))
        p.drawLine(cx-r, cy, cx+r, cy)
        p.drawLine(cx, cy-r, cx, cy+r)

        # 135° operasyonel alan
        dikd = QRectF(cx-r, cy-r, r*2, r*2)
        p.setBrush(QBrush(QColor(0, 255, 255, 12)))
        p.setPen(QPen(QColor(0, 255, 255, 28), 1))
        p.drawPie(dikd, int(22.5*16), int(135*16))

        # GÖV konisi
        qt_s = 157.5 - self.azimut - self.gov/2
        p.setBrush(QBrush(QColor(0, 255, 255, 40)))
        p.setPen(QPen(QColor(0, 255, 255, 100), 1.5))
        p.drawPie(dikd, int(qt_s*16), int(self.gov*16))

        # Tarama çizgisi
        ta = MIN_AZIMUT + (self._tik*0.8) % (MAX_AZIMUT - MIN_AZIMUT)
        ea = math.radians(157.5 - ta)
        sx, sy = cx + r*math.cos(ea), cy - r*math.sin(ea)
        lg = QLinearGradient(QPointF(cx, cy), QPointF(sx, sy))
        lg.setColorAt(0, QColor(0, 255, 255, 0))
        lg.setColorAt(1, QColor(0, 255, 255, 50))
        p.setPen(QPen(QBrush(lg), 2))
        p.drawLine(QPointF(cx, cy), QPointF(sx, sy))

        # Hedef noktaları
        maks = 500.0
        olcek = r / maks
        for h in self._hedefler:
            alpha_c = 1.0
            if h.vuruldu:
                if h.yok_olma_sayaci <= 0: continue
                alpha_c = h.yok_olma_sayaci / 45.0
            mes = h.mesafe_tahmini if h.mesafe_tahmini > 0 else h.sim_mesafe
            d   = min(mes, maks) * olcek
            ea2 = math.radians(157.5 - h.aci)
            nx  = cx + d*math.cos(ea2)
            ny  = cy - d*math.sin(ea2)
            grn = abs(h.aci - self.azimut) <= self.gov/2
            if h.tehdit:
                rk = COL_RED if grn else COL_RED_MID
                nr = 5 if grn else 3
            elif h.dost:
                rk = COL_BLUE if grn else COL_BLUE_DIM
                nr = 4 if grn else 2.5
            else:
                rk = COL_CYAN if grn else COL_CYAN_DIM
                nr = 4 if grn else 2.5
            fc = QColor(rk)
            fc.setAlpha(int(fc.alpha() * alpha_c))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(fc))
            p.drawEllipse(QPointF(nx, ny), nr, nr)
            if h.tehdit and grn and not h.vuruldu:
                nf  = (self._tik*3 + h.id*19) % 360
                nb  = 1.0 + 0.35*math.sin(math.radians(nf))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(COL_RED, 1))
                p.drawEllipse(QPointF(nx, ny), nr*nb+4, nr*nb+4)

        # Merkez nokta
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(COL_CYAN))
        p.drawEllipse(QPointF(cx, cy), 4, 4)

        # Yön etiketleri
        p.setPen(QPen(COL_TEXT, 1))
        p.setFont(_FONT_MONO_7)
        for et, ac in [("İLERİ", MERKEZ_AZIMUT), ("0°", MIN_AZIMUT), ("135°", MAX_AZIMUT)]:
            ea3 = math.radians(157.5 - ac)
            p.drawText(int(cx + (r+13)*math.cos(ea3) - 10),
                       int(cy - (r+13)*math.sin(ea3) + 4), et)
        p.end()


class DurumPaneli(QWidget):
    """Sistem durumu bilgi paneli — sağ alt köşe."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.azimut      = MERKEZ_AZIMUT
        self.gov         = VARSAYILAN_GOV
        self._hedefler: List[Hedef] = []
        self.kamera_modu = False
        self.imha_sayisi = 0
        self.yarisma_basladi = False
        self._baslangic  = 0.0
        self.servo_pan   = MERKEZ_AZIMUT
        self.servo_tilt  = 0.0
        self._ates_hazir = False
        self.setFixedHeight(280)

    def hedefleri_ayarla(self, lst): self._hedefler = lst

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        p.fillRect(0, 0, w, h, COL_PANEL)
        p.setPen(QPen(COL_PANEL_EDGE, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(1, 1, w-2, h-2)

        p.setPen(QPen(COL_CYAN, 1))
        p.setFont(_FONT_MONO_10B)
        p.drawText(12, 20, "◆ SİSTEM DURUMU")
        p.setPen(QPen(COL_PANEL_EDGE, 1))
        p.drawLine(10, 28, w-10, 28)

        p.setFont(_FONT_MONO_9)
        ts  = sum(1 for t in self._hedefler if t.tehdit)
        ds  = sum(1 for t in self._hedefler if t.dost)
        gi  = sum(1 for t in self._hedefler if abs(t.aci - self.azimut) <= self.gov/2)
        gt  = sum(1 for t in self._hedefler
                  if t.tehdit and abs(t.aci - self.azimut) <= self.gov/2)
        sure = "00:00"
        if self.yarisma_basladi:
            sn   = int(time.time() - self._baslangic)
            sure = f"{sn//60:02d}:{sn%60:02d}"

        en_oncelikli = None
        for h in self._hedefler:
            if h.tehdit and not h.vuruldu:
                if en_oncelikli is None or h.oncelik_puani > en_oncelikli.oncelik_puani:
                    en_oncelikli = h
        oncelik_str  = f"{en_oncelikli.oncelik_puani:.2f}" if en_oncelikli else "—"
        ates_str     = "✓ HAZIR" if self._ates_hazir else "✗ BEKLE"
        ates_renk    = COL_GREEN  if self._ates_hazir else COL_RED

        rows = [
            ("TAKİP",      f"{len(self._hedefler)} NESNE", COL_CYAN),
            ("GÖV İÇİ",   f"{gi}",                        COL_CYAN),
            ("TEHDİT",     f"{ts}",   COL_RED if ts else COL_GREEN),
            ("DOST",       f"{ds}",   COL_BLUE if ds else COL_CYAN),
            ("GÖV THD",   f"{gt}",   COL_RED if gt else COL_GREEN),
            ("İMHA",       f"{self.imha_sayisi}",          COL_GREEN),
            ("SERVO PAN",  f"{self.servo_pan:.1f}°",       COL_AMBER),
            ("SERVO TİLT", f"{self.servo_tilt:.1f}°",      COL_AMBER),
            ("ÖNCELİK",   oncelik_str,                     COL_AMBER),
            ("ATEŞ",       ates_str,                        ates_renk),
            ("SÜRE",       sure,                            COL_AMBER),
            ("DURUM",      "⚠ ALARM" if gt else "✓ TARAMA",
             COL_RED if gt else COL_GREEN),
        ]
        y = 44
        for et, dg, rk in rows:
            p.setPen(QPen(COL_TEXT, 1)); p.drawText(14, y, et)
            p.setPen(QPen(rk, 1))
            dw = p.fontMetrics().horizontalAdvance(dg)
            p.drawText(w-dw-14, y, dg)
            y += 19
        p.end()
