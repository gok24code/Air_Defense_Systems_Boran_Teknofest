"""
HSV Ayar Paneli (Dock Widget) + Maske/Kenar/Kontur önizleme widget'ları.
"""
from typing import Optional

import cv2
import numpy as np

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter, QPen, QImage, QPixmap
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QGridLayout, QGroupBox,
    QSlider, QLabel, QPushButton,
)

from core.constants import COL_BG, COL_PANEL_EDGE
from detection.hsv_detector import HSVAyarlari


class MaskeOnizleme(QWidget):
    """Küçük görüntü önizleme kutusu (maske / kenar / kontur)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap: Optional[QPixmap] = None
        self.setFixedSize(200, 150)

    def image_guncelle(self, img: Optional[np.ndarray]):
        if img is None:
            self._pixmap = None; self.update(); return
        kucuk = cv2.resize(img, (200, 150))
        if len(kucuk.shape) == 2 or kucuk.shape[2] == 1:
            rgb = cv2.cvtColor(kucuk, cv2.COLOR_GRAY2RGB)
        else:
            rgb = cv2.cvtColor(kucuk, cv2.COLOR_BGR2RGB)
        h2, w2 = rgb.shape[:2]
        qi = QImage(rgb.data, w2, h2, 3*w2, QImage.Format.Format_RGB888)
        self._pixmap = QPixmap.fromImage(qi)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(0, 0, self.width(), self.height(), COL_BG)
        if self._pixmap:
            x = (self.width()  - self._pixmap.width())  // 2
            y = (self.height() - self._pixmap.height()) // 2
            p.drawPixmap(x, y, self._pixmap)
        p.setPen(QPen(COL_PANEL_EDGE, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(0, 0, self.width()-1, self.height()-1)
        p.end()


class HSVAyarPaneli(QWidget):
    """
    Canlı HSV eşik ayarı paneli.
    İki kırmızı aralık + mavi/yeşil dost renkleri + filtre ayarları.
    """

    def __init__(self, ayarlar: HSVAyarlari, parent=None):
        super().__init__(parent)
        self.ayarlar = ayarlar
        self._sliderlar = {}
        self._olustur()

    def _slider_olustur(self, ad, min_v, max_v, baslangic, yer, satir):
        lbl = QLabel(ad); lbl.setFixedWidth(50)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(min_v, max_v); slider.setValue(baslangic)
        val_lbl = QLabel(str(baslangic)); val_lbl.setFixedWidth(35)
        def degisti(v): val_lbl.setText(str(v)); self._ayar_uygula()
        slider.valueChanged.connect(degisti)
        yer.addWidget(lbl, satir, 0)
        yer.addWidget(slider, satir, 1)
        yer.addWidget(val_lbl, satir, 2)
        self._sliderlar[ad] = slider

    def _olustur(self):
        ana = QVBoxLayout(self)
        ana.setContentsMargins(6, 6, 6, 6); ana.setSpacing(4)

        kirmizi_style = "QGroupBox{color:#FF6666;font-weight:bold;font-size:10px;}"
        cyan_style    = "QGroupBox{color:#00FFFF;font-weight:bold;font-size:10px;}"
        a = self.ayarlar

        # Kırmızı Aralık 1
        g1 = QGroupBox("KIRMIZI ARALIK 1 (H ≈ 0°)"); g1.setStyleSheet(kirmizi_style)
        y1 = QGridLayout(g1); y1.setSpacing(3)
        for i, (n, mi, ma, v) in enumerate([
            ("H1 Min",0,180,a.h1_min),("H1 Max",0,180,a.h1_max),
            ("S1 Min",0,255,a.s1_min),("S1 Max",0,255,a.s1_max),
            ("V1 Min",0,255,a.v1_min),("V1 Max",0,255,a.v1_max),
        ]): self._slider_olustur(n, mi, ma, v, y1, i)
        ana.addWidget(g1)

        # Kırmızı Aralık 2
        g2 = QGroupBox("KIRMIZI ARALIK 2 (H ≈ 165-180°)"); g2.setStyleSheet(kirmizi_style)
        y2 = QGridLayout(g2); y2.setSpacing(3)
        for i, (n, mi, ma, v) in enumerate([
            ("H2 Min",0,180,a.h2_min),("H2 Max",0,180,a.h2_max),
            ("S2 Min",0,255,a.s2_min),("S2 Max",0,255,a.s2_max),
            ("V2 Min",0,255,a.v2_min),("V2 Max",0,255,a.v2_max),
        ]): self._slider_olustur(n, mi, ma, v, y2, i)
        ana.addWidget(g2)

        # Filtre & Kalibrasyon
        g3 = QGroupBox("FİLTRE & KALİBRASYON"); g3.setStyleSheet(cyan_style)
        y3 = QGridLayout(g3); y3.setSpacing(3)
        for i, (n, mi, ma, v) in enumerate([
            ("Çekirdek",3,15,a.cekirdek_boyut),
            ("Min Alan",50,5000,a.min_alan),
        ]): self._slider_olustur(n, mi, ma, v, y3, i)
        ana.addWidget(g3)

        # Sıfırla butonu
        btn = QPushButton("⟲ VARSAYILAN AYARLARA SIFIRLA")
        btn.setStyleSheet(
            "QPushButton{background:#FF6666;color:white;font-weight:bold;"
            "padding:8px;border-radius:4px;}"
            "QPushButton:hover{background:#FF4444;}")
        btn.clicked.connect(self._varsayilan)
        ana.addWidget(btn)

        # Önizleme widget'ları
        for baslik, attr in [
            ("◆ MASKE ÖNİZLEME",   "maske_widget"),
            ("◆ KENAR ÖNİZLEME",   "kenar_widget"),
            ("◆ KONTUR ÖNİZLEME",  "kontur_widget"),
        ]:
            lbl = QLabel(baslik)
            lbl.setStyleSheet("color:#00FFFF;font-weight:bold;font-size:10px;")
            ana.addWidget(lbl)
            w = MaskeOnizleme()
            setattr(self, attr, w)
            ana.addWidget(w, alignment=Qt.AlignmentFlag.AlignHCenter)

        ana.addStretch()

    def _ayar_uygula(self):
        a = self.ayarlar
        sl = self._sliderlar
        a.h1_min = sl["H1 Min"].value(); a.h1_max = sl["H1 Max"].value()
        a.s1_min = sl["S1 Min"].value(); a.s1_max = sl["S1 Max"].value()
        a.v1_min = sl["V1 Min"].value(); a.v1_max = sl["V1 Max"].value()
        a.h2_min = sl["H2 Min"].value(); a.h2_max = sl["H2 Max"].value()
        a.s2_min = sl["S2 Min"].value(); a.s2_max = sl["S2 Max"].value()
        a.v2_min = sl["V2 Min"].value(); a.v2_max = sl["V2 Max"].value()
        a.cekirdek_boyut = sl["Çekirdek"].value()
        a.min_alan       = sl["Min Alan"].value()
        a.invalidate()

    def _varsayilan(self):
        a = self.ayarlar
        # Tuğla kırmızısı baz alınarak ölçülen değerler
        a.h1_min,a.h1_max = 0,15;   a.s1_min,a.s1_max = 180,255; a.v1_min,a.v1_max = 50,180
        a.h2_min,a.h2_max = 165,180; a.s2_min,a.s2_max = 180,255; a.v2_min,a.v2_max = 50,180
        a.cekirdek_boyut = 5; a.min_alan = 800
        sl = self._sliderlar
        for key, val in [
            ("H1 Min",0),("H1 Max",15),("S1 Min",180),("S1 Max",255),
            ("V1 Min",50),("V1 Max",180),("H2 Min",165),("H2 Max",180),
            ("S2 Min",180),("S2 Max",255),("V2 Min",50),("V2 Max",180),
            ("Çekirdek",5),("Min Alan",800),
        ]: sl[key].setValue(val)
        a.invalidate()
