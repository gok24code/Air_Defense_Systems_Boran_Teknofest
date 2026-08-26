"""
HSV Ayar Paneli — Canlı renk filtreleme ve maske önizleme.
"""
from typing import Optional

import numpy as np
import cv2
from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QImage, QPainter, QColor
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QGridLayout, QLabel,
    QSlider, QGroupBox, QPushButton
)

from detection.hsv_detector import HSVAyarlari


class MaskeOnizleme(QWidget):
    """Küçük maske/kenar önizleme alanı."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(220, 160)
        self._img: Optional[QImage] = None

    def guncelle(self, mat: Optional[np.ndarray]):
        if mat is None:
            self._img = None
        else:
            # Grayscale veya BGR
            if len(mat.shape) == 2:
                h, w = mat.shape
                qi = QImage(mat.data, w, h, w, QImage.Format.Format_Grayscale8)
            else:
                h, w, c = mat.shape
                qi = QImage(mat.data, w, h, w*c, QImage.Format.Format_BGR888)
            self._img = qi.scaled(220, 160, Qt.AspectRatioMode.KeepAspectRatio)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(15, 20, 30))
        if self._img:
            r = self._img.rect()
            r.moveCenter(self.rect().center())
            p.drawImage(r, self._img)
        p.end()


class HSVAyarPaneli(QWidget):
    """Canlı HSV ayarları ve önizleme katmanları."""

    def __init__(self, hsv_ayar: HSVAyarlari, parent=None):
        super().__init__(parent)
        self.ayarlar = hsv_ayar
        self._sliderlar = {}
        self._olustur()

    def _slider_olustur(self, ad, min_v, max_v, baslangic, yer, satir):
        lbl = QLabel(ad); lbl.setStyleSheet("color:#AAAAAA;font-size:10px;")
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(min_v, max_v); slider.setValue(baslangic)
        slider.setFixedHeight(12)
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

        beyaz_style = "QGroupBox{color:#FFFFFF;font-weight:bold;font-size:10px;}"
        cyan_style    = "QGroupBox{color:#00FFFF;font-weight:bold;font-size:10px;}"
        a = self.ayarlar

        # Beyaz Hedef Ayarları
        g1 = QGroupBox("BEYAZ HEDEF (HSV)"); g1.setStyleSheet(beyaz_style)
        y1 = QGridLayout(g1); y1.setSpacing(3)
        for i, (n, mi, ma, v) in enumerate([
            ("H Min", 0, 180, a.beyaz_h_min), ("H Max", 0, 180, a.beyaz_h_max),
            ("S Min", 0, 255, a.beyaz_s_min), ("S Max", 0, 255, a.beyaz_s_max),
            ("V Min", 0, 255, a.beyaz_v_min), ("V Max", 0, 255, a.beyaz_v_max),
        ]): self._slider_olustur(n, mi, ma, v, y1, i)
        ana.addWidget(g1)

        # Filtre & Kalibrasyon
        g3 = QGroupBox("FİLTRE & KALİBRASYON"); g3.setStyleSheet(cyan_style)
        y3 = QGridLayout(g3); y3.setSpacing(3)
        for i, (n, mi, ma, v) in enumerate([
            ("Çekirdek", 3, 15, a.cekirdek_boyut),
            ("Min Alan", 10, 5000, a.min_alan),
        ]): self._slider_olustur(n, mi, ma, v, y3, i)
        ana.addWidget(g3)

        # Sıfırla butonu
        btn = QPushButton("⟲ VARSAYILANLARA SIFIRLA")
        btn.setStyleSheet(
            "QPushButton{background:#444444;color:white;font-weight:bold;"
            "padding:8px;border-radius:4px;}"
            "QPushButton:hover{background:#555555;}")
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
        a.beyaz_h_min = sl["H Min"].value(); a.beyaz_h_max = sl["H Max"].value()
        a.beyaz_s_min = sl["S Min"].value(); a.beyaz_s_max = sl["S Max"].value()
        a.beyaz_v_min = sl["V Min"].value(); a.beyaz_v_max = sl["V Max"].value()
        a.cekirdek_boyut = sl["Çekirdek"].value()
        a.min_alan       = sl["Min Alan"].value()
        a.invalidate()

    def _varsayilan(self):
        a = self.ayarlar
        # Beyaz için varsayılan değerler
        a.beyaz_h_min, a.beyaz_h_max = 0, 180
        a.beyaz_s_min, a.beyaz_s_max = 0, 60
        a.beyaz_v_min, a.beyaz_v_max = 200, 255
        a.cekirdek_boyut = 5; a.min_alan = 200
        sl = self._sliderlar
        for key, val in [
            ("H Min", 0), ("H Max", 180), ("S Min", 0), ("S Max", 60),
            ("V Min", 200), ("V Max", 255), ("Çekirdek", 5), ("Min Alan", 200),
        ]: sl[key].setValue(val)
        a.invalidate()
