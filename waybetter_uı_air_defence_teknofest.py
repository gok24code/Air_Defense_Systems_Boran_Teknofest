import sys
import math
import random
import time
import os
import glob # Added for serial port listing
import serial.tools.list_ports # Added for robust serial port listing
from dataclasses import dataclass
from typing import List, Optional, Tuple

import cv2
import numpy as np
import serial

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QSlider, QLabel, QPushButton, QSizePolicy, QDockWidget,
    QGroupBox, QGridLayout, QComboBox, QCheckBox, QSpinBox,
    QScrollArea, QFrame,
)
from PyQt6.QtCore import Qt, QTimer, QRectF, QPointF, QSize, QThread, pyqtSignal
from PyQt6.QtGui import (
    QPainter, QColor, QPen, QBrush, QFont, QRadialGradient,
    QLinearGradient, QImage, QPolygonF, QPixmap, QConicalGradient,
    QIcon,
)


# ═══════════════════════════════ SABİTLER ══════════════════════════════

MIN_AZIMUT      = 0.0
MAX_AZIMUT      = 135.0
MERKEZ_AZIMUT   = 67.5
VARSAYILAN_GOV  = 60.0

FONT_MONO = "Consolas"

# ── Renk paleti ──
COL_BG         = QColor("#050505")
COL_CYAN       = QColor("#00FFFF")
COL_CYAN_DIM   = QColor(0, 255, 255, 50)
COL_CYAN_MID   = QColor(0, 255, 255, 110)
COL_RED        = QColor("#FF0000")
COL_RED_DIM    = QColor(255, 0, 0, 45)
COL_RED_MID    = QColor(255, 0, 0, 110)
COL_GREEN      = QColor("#00FF66")
COL_AMBER      = QColor("#FFAA00")
COL_GRID       = QColor(0, 255, 255, 16)
COL_GRID_MAJOR = QColor(0, 255, 255, 32)
COL_TEXT        = QColor(0, 255, 255, 200)
COL_PANEL      = QColor(8, 12, 18, 220)
COL_PANEL_EDGE = QColor(0, 255, 255, 40)

@dataclass
class Hedef:
    """Algılanan veya simüle edilen tek bir hedef."""
    id: int
    x: int = 0
    y: int = 0
    genislik: int = 30
    yukseklik: int = 30
    alan: float = 900.0
    mesafe_tahmini: float = 10.0
    aci: float = 67.5
    yukselti_aci: float = 0.0
    tehdit: bool = True
    kayip_kare: int = 0
    kilitli: bool = False
    vuruldu: bool = False
    yok_olma_sayaci: int = 0
    # Simülasyon
    sim_mesafe: float = 200.0
    sim_hiz: float = 0.1
    sim_yon: float = 1.0
    sim_boyut: float = 20.0


# ══════════════════ HSV AYAR VERİ SINIFI ═══════════════════════════════

class HSVAyarlari:
    """Kırmızı algılama için canlı ayarlanabilir HSV eşik değerleri."""

    def __init__(self):
        # Aralık 1: düşük kırmızı (H ≈ 0°)
        self.h1_min, self.s1_min, self.v1_min = 0,   100, 100
        self.h1_max, self.s1_max, self.v1_max = 10,  255, 255
        # Aralık 2: yüksek kırmızı (H ≈ 170°)
        self.h2_min, self.s2_min, self.v2_min = 160, 100, 100
        self.h2_max, self.s2_max, self.v2_max = 180, 255, 255
        # Morfoloji & filtre
        self.cekirdek_boyut: int = 5
        self.min_alan: int = 300
        self.mesafe_k: float = 15000.0  # mesafe ≈ K / √alan

    def alt1(self) -> np.ndarray:
        return np.array([self.h1_min, self.s1_min, self.v1_min])

    def ust1(self) -> np.ndarray:
        return np.array([self.h1_max, self.s1_max, self.v1_max])

    def alt2(self) -> np.ndarray:
        return np.array([self.h2_min, self.s2_min, self.v2_min])

    def ust2(self) -> np.ndarray:
        return np.array([self.h2_max, self.s2_max, self.v2_max])

class KirmiziAlgilayici:
    """
    Senin orijinal OpenCV HSV renk uzayında kırmızı nesne algılama sınıfın.
    EKLEME: Geometrik şekil ve uçak modeli analizi eklendi.
    """

    def __init__(self, ayarlar: HSVAyarlari):
        self.ayarlar = ayarlar
        self.son_maske: Optional[np.ndarray] = None
        self.son_edges: Optional[np.ndarray] = None
        self.son_konturlar: Optional[np.ndarray] = None

    def algila(self, kare: np.ndarray) -> List[Tuple[int, int, int, int, float, str]]:
        kb = self.ayarlar.cekirdek_boyut
        if kb % 2 == 0: kb += 1
        cekirdek = np.ones((kb, kb), np.uint8)

        # Gürültü Filtreleme
        hsv = cv2.cvtColor(kare, cv2.COLOR_BGR2HSV)
        hsv = cv2.GaussianBlur(hsv, (5, 5), 0) # Daha yumuşak geçiş

        # Renk Maskeleme
        maske1 = cv2.inRange(hsv, self.ayarlar.alt1(), self.ayarlar.ust1())
        maske2 = cv2.inRange(hsv, self.ayarlar.alt2(), self.ayarlar.ust2())
        maske = maske1 | maske2

        # --- YENİ: OBJELERİ BİRLEŞTİRME (Dilation) ---
        # Birbirine yakın kırmızı pikselleri tek bir kütle yapmak için genişletme uyguluyoruz
        maske = cv2.dilate(maske, cekirdek, iterations=2)
        maske = cv2.morphologyEx(maske, cv2.MORPH_OPEN, cekirdek)
        maske = cv2.morphologyEx(maske, cv2.MORPH_CLOSE, cekirdek)
        self.son_maske = maske

        # Kenar ve Kontur Belirleme
        self.son_edges = cv2.Canny(maske, 50, 150)
        konturlar, _ = cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        self.son_konturlar = np.zeros_like(kare)
        cv2.drawContours(self.son_konturlar, konturlar, -1, (0, 255, 0), 2)

        tespitler = []
        for k in konturlar:
            alan = cv2.contourArea(k)
            if alan >= self.ayarlar.min_alan:
                bx, by, bw, bh = cv2.boundingRect(k)
                
                peri = cv2.arcLength(k, True)
                approx = cv2.approxPolyDP(k, 0.02 * peri, True)
                kose = len(approx)
                oran = float(bw) / bh
                
                tip = "BILINMIYOR"
                if kose == 3: tip = "UCGEN"
                elif kose == 4: tip = "KARE" if 0.9 <= oran <= 1.1 else "DIKDORTGEN"
                elif 8 <= kose <= 16: tip = "DAIRE"
                elif 1.3 < oran < 3.5: tip = "UCAK"
                
                tespitler.append((bx, by, bw, bh, alan, tip))
                
        return tespitler

# ═══════════════════════ HEDEF TAKİP MOTORU ════════════════════════════

class HedefTakipMotoru:
    """Centroid tabanlı basit hedef takip sistemi."""

    def __init__(self, hsv_ayar: HSVAyarlari):
        self.hedefler: List[Hedef] = []
        self._id = 0
        self.maks_kayip = 15
        self.esleme_mesafe = 130
        self._hsv = hsv_ayar

    def guncelle(self, tespitler, azimut, gov, gen, yuk):
        eslenmis: set = set()

        for hedef in self.hedefler:
            en_yakin, en_d = -1, float("inf")
            for ti, t in enumerate(tespitler):
                if ti in eslenmis:
                    continue
                cx = t[0] + t[2] // 2
                cy = t[1] + t[3] // 2
                d = math.hypot(cx - hedef.x, cy - hedef.y)
                if d < en_d and d < self.esleme_mesafe:
                    en_d, en_yakin = d, ti

            if en_yakin >= 0:
                t = tespitler[en_yakin]
                hedef.x         = t[0] + t[2] // 2
                hedef.y         = t[1] + t[3] // 2
                hedef.genislik  = t[2]
                hedef.yukseklik = t[3]
                hedef.alan      = t[4]
                hedef.kayip_kare = 0
                hedef.tehdit    = True   # Kırmızı nesne = tehdit
                hedef.aci = self._px_aci(hedef.x, azimut, gov, gen)
                hedef.yukselti_aci = self._px_yukselti(hedef.y, yuk)
                hedef.mesafe_tahmini = self._mesafe(t[4])
                eslenmis.add(en_yakin)
            else:
                hedef.kayip_kare += 1

        self.hedefler = [h for h in self.hedefler if h.kayip_kare < self.maks_kayip]

        for ti, t in enumerate(tespitler):
            if ti in eslenmis:
                continue
            self._id += 1
            cx, cy = t[0] + t[2] // 2, t[1] + t[3] // 2
            yeni = Hedef(
                id=self._id, x=cx, y=cy,
                genislik=t[2], yukseklik=t[3], alan=t[4],
                mesafe_tahmini=self._mesafe(t[4]),
                aci=self._px_aci(cx, azimut, gov, gen),
                yukselti_aci=self._px_yukselti(cy, yuk),
                tehdit=True,  # Kırmızı nesne = tehdit
            )
            self.hedefler.append(yeni)

    @staticmethod
    def _px_aci(px, azimut, gov, gen):
        """Piksel X → dünya açısı. Aynalı görüntüde sol = düşük açı."""
        m = gen / 2.0
        ofset = (px - m) / max(m, 1)
        return azimut + ofset * (gov / 2.0)

    @staticmethod
    def _px_yukselti(py, yuk):
        m = yuk / 2.0
        return ((m - py) / max(m, 1)) * 22.5

    def _mesafe(self, alan):
        return self._hsv.mesafe_k / math.sqrt(max(alan, 1))


# ═══════════════════ SİMÜLASYON MOTORU ═════════════════════════════════

class SimulasyonMotoru:
    def __init__(self, adet=14):
        self.hedefler: List[Hedef] = []
        self._id = 0
        for _ in range(adet):
            self._id += 1
            h = Hedef(
                id=self._id,
                aci=random.uniform(MIN_AZIMUT, MAX_AZIMUT),
                sim_mesafe=random.uniform(60, 400),
                sim_hiz=random.uniform(2.0, 8.0),
                sim_yon=random.choice([-1.0, 1.0]),
                sim_boyut=random.uniform(14, 28),
                mesafe_tahmini=random.uniform(60, 400),
                tehdit=random.random() < 0.45,
            )
            h.yukselti_aci = random.uniform(-15, 25)
            self.hedefler.append(h)

    def guncelle(self, dt):
        for h in self.hedefler:
            h.aci += h.sim_hiz * h.sim_yon * dt
            if h.aci < MIN_AZIMUT:
                h.aci, h.sim_yon = MIN_AZIMUT, 1.0
            elif h.aci > MAX_AZIMUT:
                h.aci, h.sim_yon = MAX_AZIMUT, -1.0
            h.yukselti_aci += math.sin(time.time() * 0.3 + h.id) * 0.04

    @staticmethod
    def goruyor_mu(h, azimut, gov):
        return abs(h.aci - azimut) <= gov / 2.0

        return abs(h.aci - azimut) <= gov / 2.0


# ═══════════════════════ KAMERA GÖRÜNÜMÜ ═══════════════════════════════

class KameraGorunumu(QWidget):
    """Ana ekran — kamera veya simülasyon + HUD katmanı."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(640, 420)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Expanding)
        self.azimut = MERKEZ_AZIMUT
        self.gov    = VARSAYILAN_GOV
        self.kamera_modu = False
        self._kare: Optional[QImage] = None
        self._hedefler: List[Hedef] = []
        self._tik = 0
        self._atis_efekti = 0
        self._kilitli_id: Optional[int] = None  # oto-kilit hedef ID
        self._fps_gercek = 0.0

    def hedefleri_ayarla(self, lst):
        self._hedefler = lst

    def kare_ayarla(self, qimg):
        self._kare = qimg

    def ates_efekti(self):
        self._atis_efekti = 14

    def paintEvent(self, event):
        self._tik += 1
        if self._atis_efekti > 0:
            self._atis_efekti -= 1

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        if self.kamera_modu and self._kare is not None:
            # Görüntüyü ölçekleyerek çizmek yerine drawImage'ın hedef dikdörtgen özelliğini kullanıyoruz (daha hızlı)
            target_rect = QRectF(0, 0, w, h)
            source_rect = QRectF(0, 0, self._kare.width(), self._kare.height())
            p.drawImage(target_rect, self._kare, source_rect)
            p.fillRect(0, 0, w, h, QColor(0, 0, 0, 30))
        else:
            p.fillRect(0, 0, w, h, COL_BG)
            self._izgara(p, w, h)

        self._hedefler_ciz(p, w, h)
        self._nisangah(p, w, h)
        self._hud_cerceve(p, w, h)
        self._telemetri(p, w, h)

        if self._atis_efekti > 0:
            a = int(110 * (self._atis_efekti / 14.0))
            p.fillRect(0, 0, w, h, QColor(255, 60, 0, a))
        p.end()

    def _izgara(self, p, w, h):
        sp = 40
        p.setPen(QPen(COL_GRID, 1))
        for x in range(0, w, sp):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, sp):
            p.drawLine(0, y, w, y)
        p.setPen(QPen(COL_GRID_MAJOR, 1))
        for x in range(0, w, sp * 4):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, sp * 4):
            p.drawLine(0, y, w, y)

    def _nisangah(self, p, w, h):
        cx, cy = w // 2, h // 2
        b, k = 22, 55
        p.setPen(QPen(COL_CYAN_MID, 1))
        p.drawLine(cx - k - b, cy, cx - b, cy)
        p.drawLine(cx + b, cy, cx + k + b, cy)
        p.drawLine(cx, cy - k - b, cx, cy - b)
        p.drawLine(cx, cy + b, cx, cy + k + b)
        d = 5
        pts = QPolygonF([QPointF(cx, cy-d), QPointF(cx+d, cy),
                         QPointF(cx, cy+d), QPointF(cx-d, cy)])
        p.setPen(QPen(COL_CYAN, 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(pts)
        p.setPen(QPen(COL_CYAN_DIM, 1))
        p.drawEllipse(QPointF(cx, cy), 70, 70)

    def _hud_cerceve(self, p, w, h):
        p.setPen(QPen(COL_CYAN_MID, 2))
        kn, m = 35, 6
        for (sx, sy, dx1, dy1, dx2, dy2) in [
            (m, m, kn, 0, 0, kn), (w-m, m, -kn, 0, 0, kn),
            (m, h-m, kn, 0, 0, -kn), (w-m, h-m, -kn, 0, 0, -kn),
        ]:
            p.drawLine(sx, sy, sx+dx1, sy+dy1)
            p.drawLine(sx, sy, sx+dx2, sy+dy2)

    def _hedefler_ciz(self, p, w, h):
        # Oto-kilit: en yakın tehdit
        en_yakin_id = None
        en_yakin_d  = float("inf")
        tehditler_gov = [
            t for t in self._hedefler
            if t.tehdit and abs(t.aci - self.azimut) <= self.gov / 2
        ]
        merkez_x, merkez_y = w / 2, h / 2
        for t in tehditler_gov:
            if self.kamera_modu and self._kare is not None:
                # Koordinatları kameradan (1280x720) ekran boyutuna oranlıyoruz
                kw, kh = self._kare.width(), self._kare.height()
                tx = int(t.x * w / max(kw, 1))
                ty = int(t.y * h / max(kh, 1))
            else:
                if not SimulasyonMotoru.goruyor_mu(t, self.azimut, self.gov):
                    continue
                delta = t.aci - self.azimut
                tx = int(w / 2 + (delta / self.gov) * w)
                ty = int(h / 2 + (-t.yukselti_aci / 25.0) * (h / 2))
            d = math.hypot(tx - merkez_x, ty - merkez_y)
            if d < en_yakin_d:
                en_yakin_d, en_yakin_id = d, t.id
        self._kilitli_id = en_yakin_id

        for hedef in self._hedefler:
            if hedef.vuruldu and hedef.yok_olma_sayaci <= 0:
                continue

            if self.kamera_modu and self._kare is not None:
                kw, kh = self._kare.width(), self._kare.height()
                bx = int(hedef.x * w / max(kw, 1))
                by = int(hedef.y * h / max(kh, 1))
                bw = max(int(hedef.genislik * w / max(kw, 1)), 8)
                bhv = max(int(hedef.yukseklik * h / max(kh, 1)), 8)
            else:
                if not SimulasyonMotoru.goruyor_mu(hedef, self.azimut, self.gov):
                    continue
                delta = hedef.aci - self.azimut
                bx = int(w / 2 + (delta / self.gov) * w)
                by = int(h / 2 + (-hedef.yukselti_aci / 25.0) * (h / 2))
                bw = int(hedef.sim_boyut * 2)
                bhv = int(hedef.sim_boyut * 2)

            renk = COL_RED if hedef.tehdit else COL_CYAN
            kilitli = hedef.id == self._kilitli_id

            # Simülasyonda parlayan gövde
            if not self.kamera_modu:
                dim = QColor(renk); dim.setAlpha(45)
                gr = QRadialGradient(QPointF(bx, by), max(bw, bhv) * 0.8)
                gr.setColorAt(0, renk); gr.setColorAt(0.5, dim)
                gr.setColorAt(1, QColor(0, 0, 0, 0))
                p.setBrush(QBrush(gr)); p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(bx, by), bw * 0.55, bhv * 0.55)

            # Animasyonlu köşe kilidi
            faz = (self._tik * 0.05 + hedef.id) % 1.0
            nabiz = 1.0 + 0.1 * math.sin(faz * math.pi * 2)

            kalinlik = 3.0 if kilitli else 2.0

            if self.kamera_modu:
                sol  = int(bx - bw * 0.55 * nabiz)
                ust  = int(by - bhv * 0.55 * nabiz)
                sag  = int(bx + bw * 0.55 * nabiz)
                alt  = int(by + bhv * 0.55 * nabiz)
                kenar = int(min(bw, bhv) * 0.35 * nabiz)
            else:
                yr = int((max(bw, bhv) / 2 + 14) * nabiz)
                sol, ust, sag, alt = bx - yr, by - yr, bx + yr, by + yr
                kenar = int(12 * nabiz)

            # Kilitli hedef: altın sarısı çerçeve
            cizim_renk = COL_AMBER if kilitli else renk
            p.setPen(QPen(cizim_renk, kalinlik))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for (kx, ky, dx1, dy1, dx2, dy2) in [
                (sol, ust, kenar, 0, 0, kenar),
                (sag, ust, -kenar, 0, 0, kenar),
                (sol, alt, kenar, 0, 0, -kenar),
                (sag, alt, -kenar, 0, 0, -kenar),
            ]:
                p.drawLine(QPointF(kx, ky), QPointF(kx+dx1, ky+dy1))
                p.drawLine(QPointF(kx, ky), QPointF(kx+dx2, ky+dy2))

            # Kilitli hedef: nişan çizgisi + "KİLİTLİ" yazısı
            if kilitli:
                p.setPen(QPen(COL_AMBER, 1)) # Solid line for text border
                p.setFont(QFont(FONT_MONO, 9, QFont.Weight.Bold))
                p.drawText(sol, ust - 30, "► KİLİTLİ ◄")

            # Tehdit halkaları
            if hedef.tehdit:
                dn = (self._tik * 2.5 + hedef.id * 31) % 360
                hr = max(bw, bhv) * 0.55 + 12
                p.setPen(QPen(COL_RED_MID, 1.5))
                for i in range(4):
                    p.drawArc(
                        QRectF(bx - hr, by - hr, hr * 2, hr * 2),
                        int((dn + i * 90) * 16), int(35 * 16),
                    )

            # Etiket
            p.setPen(QPen(renk, 1))
            p.setFont(QFont(FONT_MONO, 8))
            et = f"THD-{hedef.id:03d}" if hedef.tehdit else f"OBJ-{hedef.id:03d}"
            p.drawText(sol, ust - 14, et)
            bl = f"{hedef.aci:.1f}°"
            p.drawText(sol, alt + 16, bl)

    def _telemetri(self, p, w, h):
        p.setFont(QFont(FONT_MONO, 10))
        p.setPen(QPen(COL_TEXT, 1))
        x0, y0 = 18, 28
        mod = "KAMERA" if self.kamera_modu else "SİMÜLASYON"
        ts = sum(1 for t in self._hedefler if t.tehdit)
        gov_t = sum(1 for t in self._hedefler
                    if t.tehdit and abs(t.aci - self.azimut) <= self.gov / 2)
        kilit_str = f"THD-{self._kilitli_id:03d}" if self._kilitli_id else "YOK"
        for i, s in enumerate([
            f"MOD       {mod}",
            f"AZİMUT    {self.azimut:06.2f}°",
            f"GÖV       {self.gov:.0f}°",
            f"ARALIK    {MIN_AZIMUT:.0f}° — {MAX_AZIMUT:.0f}°",
            f"HEDEF     {len(self._hedefler)}  ({ts} TEHDİT)",
            f"GÖV THD   {gov_t}",
            f"KİLİT     {kilit_str}",
            f"FPS       {self._fps_gercek:.0f}",
        ]):
            p.drawText(x0, y0 + i * 18, s)

        # Alt kerteriz
        p.setPen(QPen(COL_CYAN_MID, 1))
        p.setFont(QFont(FONT_MONO, 8))
        cy = h - 20
        yg = self.gov / 2
        for do in range(-30, 31, 10):
            xp = w / 2 + (do / yg) * (w / 2)
            gd = self.azimut + do
            if MIN_AZIMUT <= gd <= MAX_AZIMUT:
                p.drawLine(int(xp), cy, int(xp), cy + 8)
                p.drawText(int(xp) - 12, cy + 20, f"{gd:.0f}°")


# ═══════════════════════ RADAR WİDGET ══════════════════════════════════

class RadarWidget(QWidget):
    """
    Dairesel radar / mini harita.
    Açı dönüşümü:
        ekran_açısı = 157.5° − dünya_açısı
        x = cx + d·cos(ekran_rad),  y = cy − d·sin(ekran_rad)
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.azimut = MERKEZ_AZIMUT
        self.gov    = VARSAYILAN_GOV
        self._hedefler: List[Hedef] = []
        self._tik = 0
        self.setFixedSize(260, 260)

    def hedefleri_ayarla(self, lst):
        self._hedefler = lst

    def paintEvent(self, event):
        self._tik += 1
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = min(self.width(), self.height())
        cx, cy = self.width() // 2, self.height() // 2
        r = s // 2 - 14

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
            p.drawEllipse(QPointF(cx, cy), r * o, r * o)

        p.setPen(QPen(QColor(0, 255, 255, 12), 1))
        p.drawLine(cx - r, cy, cx + r, cy)
        p.drawLine(cx, cy - r, cx, cy + r)

        # 135° operasyonel alan
        p.setBrush(QBrush(QColor(0, 255, 255, 12)))
        p.setPen(QPen(QColor(0, 255, 255, 28), 1))
        dikd = QRectF(cx - r, cy - r, r * 2, r * 2)
        p.drawPie(dikd, int(22.5 * 16), int(135 * 16))

        # GÖV konisi
        qt_s = 157.5 - self.azimut - self.gov / 2
        p.setBrush(QBrush(QColor(0, 255, 255, 40)))
        p.setPen(QPen(QColor(0, 255, 255, 100), 1.5))
        p.drawPie(dikd, int(qt_s * 16), int(self.gov * 16))

        # Tarama çizgisi
        ta = MIN_AZIMUT + (self._tik * 0.8) % (MAX_AZIMUT - MIN_AZIMUT)
        ea = math.radians(157.5 - ta)
        sx, sy = cx + r * math.cos(ea), cy - r * math.sin(ea)
        lg = QLinearGradient(QPointF(cx, cy), QPointF(sx, sy))
        lg.setColorAt(0, QColor(0, 255, 255, 0))
        lg.setColorAt(1, QColor(0, 255, 255, 50))
        p.setPen(QPen(QBrush(lg), 2))
        p.drawLine(QPointF(cx, cy), QPointF(sx, sy))

        # Hedef noktaları
        maks = 500.0
        olcek = r / maks
        for h in self._hedefler:
            alpha_carpan = 1.0
            if h.vuruldu:
                if h.yok_olma_sayaci <= 0:
                    continue
                alpha_carpan = h.yok_olma_sayaci / 45.0

            mes = h.mesafe_tahmini if h.mesafe_tahmini > 0 else h.sim_mesafe
            d = min(mes, maks) * olcek
            ea2 = math.radians(157.5 - h.aci)
            nx = cx + d * math.cos(ea2)
            ny = cy - d * math.sin(ea2)

            grn = abs(h.aci - self.azimut) <= self.gov / 2
            if h.tehdit:
                rk = COL_RED if grn else COL_RED_MID
                nr = 5 if grn else 3
            else:
                rk = COL_CYAN if grn else COL_CYAN_DIM
                nr = 4 if grn else 2.5

            final_color = QColor(rk)
            final_color.setAlpha(int(final_color.alpha() * alpha_carpan))

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(final_color))
            p.drawEllipse(QPointF(nx, ny), nr, nr)

            if h.tehdit and grn:
                nf = (self._tik * 3 + h.id * 19) % 360
                nb = 1.0 + 0.35 * math.sin(math.radians(nf))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(COL_RED, 1))
                if not h.vuruldu:
                    p.drawEllipse(QPointF(nx, ny), nr * nb + 4, nr * nb + 4)

        # Merkez
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(COL_CYAN))
        p.drawEllipse(QPointF(cx, cy), 4, 4)

        # Yön etiketleri
        p.setPen(QPen(COL_TEXT, 1))
        p.setFont(QFont(FONT_MONO, 7))
        for et, ac in [("İLERİ", MERKEZ_AZIMUT), ("0°", MIN_AZIMUT), ("135°", MAX_AZIMUT)]:
            ea3 = math.radians(157.5 - ac)
            p.drawText(int(cx + (r + 13) * math.cos(ea3) - 10),
                       int(cy - (r + 13) * math.sin(ea3) + 4), et)

        p.end()


# ═══════════════════ MASKE ÖNİZLEME WİDGET ════════════════════════════

class MaskeOnizleme(QWidget):
    """Görüntü önizleme widget'ı (debug)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap: Optional[QPixmap] = None
        self.setFixedSize(200, 150)

    def image_guncelle(self, img: Optional[np.ndarray]):
        if img is None:
            self._pixmap = None
            self.update()
            return
        
        # Boyut küçült
        kucuk = cv2.resize(img, (200, 150))

        # Tek kanal ise RGB'ye çevir (gri tonlama için)
        if len(kucuk.shape) == 2 or kucuk.shape[2] == 1: # Grayscale or single channel
            rgb = cv2.cvtColor(kucuk, cv2.COLOR_GRAY2RGB)
            fmt = QImage.Format.Format_RGB888
            bytes_per_line = 3 * rgb.shape[1]
        elif kucuk.shape[2] == 3: # BGR (OpenCV default) or RGB
            rgb = cv2.cvtColor(kucuk, cv2.COLOR_BGR2RGB)
            fmt = QImage.Format.Format_RGB888
            bytes_per_line = 3 * rgb.shape[1]
        else:
            self._pixmap = None
            self.update()
            return

        h2, w2 = rgb.shape[:2]
        qi = QImage(rgb.data, w2, h2, bytes_per_line, fmt)
        self._pixmap = QPixmap.fromImage(qi)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(0, 0, self.width(), self.height(), COL_BG)
        if self._pixmap:
            # Center the pixmap if it's smaller than the widget
            x = (self.width() - self._pixmap.width()) // 2
            y = (self.height() - self._pixmap.height()) // 2
            p.drawPixmap(x, y, self._pixmap)
        p.setPen(QPen(COL_PANEL_EDGE, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(0, 0, self.width() - 1, self.height() - 1)
        p.end()


# ═══════════════════ DURUM PANELİ ══════════════════════════════════════

class DurumPaneli(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.azimut = MERKEZ_AZIMUT
        self.gov    = VARSAYILAN_GOV
        self._hedefler: List[Hedef] = []
        self.kamera_modu = False
        self.imha_sayisi = 0
        self.yarisma_basladi = False
        self._baslangic = 0.0
        # Servo açı çıkışı
        self.servo_pan  = MERKEZ_AZIMUT
        self.servo_tilt = 0.0
        self.setFixedHeight(260)

    def hedefleri_ayarla(self, lst):
        self._hedefler = lst

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        p.fillRect(0, 0, w, h, COL_PANEL)
        p.setPen(QPen(COL_PANEL_EDGE, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(1, 1, w - 2, h - 2)

        p.setPen(QPen(COL_CYAN, 1))
        p.setFont(QFont(FONT_MONO, 10, QFont.Weight.Bold))
        p.drawText(12, 20, "◆ SİSTEM DURUMU")
        p.setPen(QPen(COL_PANEL_EDGE, 1))
        p.drawLine(10, 28, w - 10, 28)

        p.setFont(QFont(FONT_MONO, 9))
        toplam = len(self._hedefler)
        ts = sum(1 for t in self._hedefler if t.tehdit)
        gi = sum(1 for t in self._hedefler if abs(t.aci - self.azimut) <= self.gov / 2)
        gt = sum(1 for t in self._hedefler
                 if t.tehdit and abs(t.aci - self.azimut) <= self.gov / 2)

        if self.yarisma_basladi:
            sn = int(time.time() - self._baslangic)
            sure = f"{sn // 60:02d}:{sn % 60:02d}"
        else:
            sure = "00:00"

        ms = "KAMERA" if self.kamera_modu else "SİMÜLASYON"
        mr = COL_GREEN if self.kamera_modu else COL_AMBER

        rows = [
            ("MOD",           ms,                       mr),
            ("TAKİP",         f"{toplam} NESNE",        COL_CYAN),
            ("GÖV İÇİ",      f"{gi}",                  COL_CYAN),
            ("TEHDİT",        f"{ts}",                  COL_RED if ts else COL_GREEN),
            ("GÖV THD",       f"{gt}",                  COL_RED if gt else COL_GREEN),
            ("İMHA",          f"{self.imha_sayisi}",    COL_GREEN),
            ("NAMLU AZM",     f"{self.azimut:.1f}°",   COL_CYAN),
            ("SERVO PAN",     f"{self.servo_pan:.1f}°", COL_AMBER),
            ("SERVO TİLT",    f"{self.servo_tilt:.1f}°",COL_AMBER),
            ("SÜRE",          sure,                     COL_AMBER),
            ("DURUM", "⚠ ALARM" if gt else "✓ TARAMA",
             COL_RED if gt else COL_GREEN),
        ]

        y = 44
        for et, dg, rk in rows:
            p.setPen(QPen(COL_TEXT, 1))
            p.drawText(14, y, et)
            p.setPen(QPen(rk, 1))
            dw = p.fontMetrics().horizontalAdvance(dg)
            p.drawText(w - dw - 14, y, dg)
            y += 19
        p.end()


# ═══════════════════ HSV AYAR PANELİ (Dock Widget) ═════════════════════

class HSVAyarPaneli(QWidget):
    """
    Canlı HSV eşik ayarı paneli.
    İki kırmızı aralık için H/S/V min-max slider'ları,
    morfoloji çekirdek boyutu, minimum kontur alanı ve
    mesafe kalibrasyon sabiti ayarı.
    """

    def __init__(self, ayarlar: HSVAyarlari, parent=None):
        super().__init__(parent)
        self.ayarlar = ayarlar
        self._sliderlar = {}
        self._olustur()

    def _slider_olustur(self, ad: str, min_v: int, max_v: int,
                         baslangic: int, grup_yer: QGridLayout, satir: int):
        lbl = QLabel(ad)
        lbl.setFixedWidth(50)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(min_v, max_v)
        slider.setValue(baslangic)
        deger_lbl = QLabel(str(baslangic))
        deger_lbl.setFixedWidth(35)

        def degisti(v):
            deger_lbl.setText(str(v))
            self._ayar_uygula()

        slider.valueChanged.connect(degisti)
        grup_yer.addWidget(lbl, satir, 0)
        grup_yer.addWidget(slider, satir, 1)
        grup_yer.addWidget(deger_lbl, satir, 2)
        self._sliderlar[ad] = slider

    def _olustur(self):
        ana = QVBoxLayout(self)
        ana.setContentsMargins(6, 6, 6, 6)
        ana.setSpacing(4)

        # Aralık 1
        g1 = QGroupBox("KIRMIZI ARALIK 1 (H ≈ 0°)")
        g1.setStyleSheet("QGroupBox{color:#FF6666;font-weight:bold;font-size:10px;}")
        yer1 = QGridLayout(g1)
        yer1.setSpacing(3)
        self._slider_olustur("H1 Min", 0, 180, self.ayarlar.h1_min, yer1, 0)
        self._slider_olustur("H1 Max", 0, 180, self.ayarlar.h1_max, yer1, 1)
        self._slider_olustur("S1 Min", 0, 255, self.ayarlar.s1_min, yer1, 2)
        self._slider_olustur("S1 Max", 0, 255, self.ayarlar.s1_max, yer1, 3)
        self._slider_olustur("V1 Min", 0, 255, self.ayarlar.v1_min, yer1, 4)
        self._slider_olustur("V1 Max", 0, 255, self.ayarlar.v1_max, yer1, 5)
        ana.addWidget(g1)

        # Aralık 2
        g2 = QGroupBox("KIRMIZI ARALIK 2 (H ≈ 170°)")
        g2.setStyleSheet("QGroupBox{color:#FF6666;font-weight:bold;font-size:10px;}")
        yer2 = QGridLayout(g2)
        yer2.setSpacing(3)
        self._slider_olustur("H2 Min", 0, 180, self.ayarlar.h2_min, yer2, 0)
        self._slider_olustur("H2 Max", 0, 180, self.ayarlar.h2_max, yer2, 1)
        self._slider_olustur("S2 Min", 0, 255, self.ayarlar.s2_min, yer2, 2)
        self._slider_olustur("S2 Max", 0, 255, self.ayarlar.s2_max, yer2, 3)
        self._slider_olustur("V2 Min", 0, 255, self.ayarlar.v2_min, yer2, 4)
        self._slider_olustur("V2 Max", 0, 255, self.ayarlar.v2_max, yer2, 5)
        ana.addWidget(g2)

        # Filtre Ayarları
        g3 = QGroupBox("FİLTRE & KALİBRASYON")
        g3.setStyleSheet("QGroupBox{color:#00FFFF;font-weight:bold;font-size:10px;}")
        yer3 = QGridLayout(g3)
        yer3.setSpacing(3)
        self._slider_olustur("Çekirdek", 3, 15, self.ayarlar.cekirdek_boyut, yer3, 0)
        self._slider_olustur("Min Alan", 50, 5000, self.ayarlar.min_alan, yer3, 1)
        ana.addWidget(g3)

        # Maske önizleme
        onizleme_baslik = QLabel("◆ MASKE ÖNİZLEME")
        onizleme_baslik.setStyleSheet("color:#00FFFF;font-weight:bold;font-size:10px;")
        ana.addWidget(onizleme_baslik)
        self.maske_widget = MaskeOnizleme()
        ana.addWidget(self.maske_widget, alignment=Qt.AlignmentFlag.AlignHCenter)

        # Kenar önizleme
        kenar_onizleme_baslik = QLabel("◆ KENAR ÖNİZLEME")
        kenar_onizleme_baslik.setStyleSheet("color:#00FFFF;font-weight:bold;font-size:10px;")
        ana.addWidget(kenar_onizleme_baslik)
        self.kenar_widget = MaskeOnizleme()
        ana.addWidget(self.kenar_widget, alignment=Qt.AlignmentFlag.AlignHCenter)

        # Kontur önizleme
        kontur_onizleme_baslik = QLabel("◆ KONTUR ÖNİZLEME")
        kontur_onizleme_baslik.setStyleSheet("color:#00FFFF;font-weight:bold;font-size:10px;")
        ana.addWidget(kontur_onizleme_baslik)
        self.kontur_widget = MaskeOnizleme()
        ana.addWidget(self.kontur_widget, alignment=Qt.AlignmentFlag.AlignHCenter)

        ana.addStretch()

    def _ayar_uygula(self):
        a = self.ayarlar
        a.h1_min = self._sliderlar["H1 Min"].value()
        a.h1_max = self._sliderlar["H1 Max"].value()
        a.s1_min = self._sliderlar["S1 Min"].value()
        a.s1_max = self._sliderlar["S1 Max"].value()
        a.v1_min = self._sliderlar["V1 Min"].value()
        a.v1_max = self._sliderlar["V1 Max"].value()

        a.h2_min = self._sliderlar["H2 Min"].value()
        a.h2_max = self._sliderlar["H2 Max"].value()
        a.s2_min = self._sliderlar["S2 Min"].value()
        a.s2_max = self._sliderlar["S2 Max"].value()
        a.v2_min = self._sliderlar["V2 Min"].value()
        a.v2_max = self._sliderlar["V2 Max"].value()

        a.cekirdek_boyut = self._sliderlar["Çekirdek"].value()
        a.min_alan = self._sliderlar["Min Alan"].value()
            

class KameraWorker(QThread):
    """
    Kamera okuma ve görüntü işleme işlemlerini ana arayüzden (GUI) 
    bağımsız bir thread üzerinde yürüten sınıf. 
    Bu sayede FPS maksimize edilir ve arayüz kasmaz.
    """
    yeni_kare_hazir = pyqtSignal(QImage, list, int, int) # qimg, tespitler, gen, yuk

    def __init__(self, idx, algilayici, aynala=True):
        super().__init__()
        self.idx = idx
        self.algilayici = algilayici
        self.aynala = aynala
        self.running = True
        self._kamera = None

    def stop(self):
        self.running = False
        self.wait()

    def run(self):
        # Windows'ta DSHOW backend'i genellikle daha yüksek FPS ve stabilite sağlar
        self._kamera = cv2.VideoCapture(self.idx, cv2.CAP_DSHOW)
        
        # Yüksek FPS için MJPG formatını zorla
        self._kamera.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
        
        # Çözünürlüğü 720p yap (Görüntü kalitesi için 640x480'den yükseltildi)
        self._kamera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self._kamera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        
        # Maksimum FPS talebi
        self._kamera.set(cv2.CAP_PROP_FPS, 60)

        while self.running:
            ok, kare = self._kamera.read()
            if not ok or kare is None:
                # Kamera bağlantısı koptuysa veya okunamıyorsa kısa bir süre bekle ve tekrar dene
                self.msleep(100)
                continue

            if self.aynala:
                kare = cv2.flip(kare, 1)

            # Ağır olan görüntü işleme işlemini burada yapıyoruz
            tespitler = self.algilayici.algila(kare)

            # BGR -> RGB dönüşümü
            rgb = cv2.cvtColor(kare, cv2.COLOR_BGR2RGB)
            h, w, ch = rgb.shape
            bytes_per_line = ch * w
            
            # QImage oluştur (copy() kullanıyoruz çünkü rgb verisi bir sonraki karede değişecek)
            qimg = QImage(rgb.data, w, h, bytes_per_line, QImage.Format.Format_RGB888).copy()
            
            # Sinyal ile ana thread'e gönder
            self.yeni_kare_hazir.emit(qimg, tespitler, w, h)

        if self._kamera:
            self._kamera.release()

class AnaEkran(QMainWindow):
    """
    Teknofest Hava Savunma Sistemi — ana pencere.

    Eklenen özellikler:
    • Kamera aynalama (cv2.flip)
    • Radarla entegre çalışan kamera açısı
    • HSV ayar paneli (ayrılabilir dock widget)
    • Canlı maske önizleme
    • Otomatik hedef kilitleme (en yakın tehdit)
    • Servo pan/tilt açı çıkışı
    • Gerçek FPS sayacı
    • Ekran görüntüsü kaydetme (F5)
    • Tam ekran (F11)
    • Kamera seçimi
    """

    def __init__(self):
        super().__init__()
        self.setWindowTitle("TEKNOFEST HAVA SAVUNMA SİSTEMİ — KOMUTA KONTROL")
        self.resize(1440, 850)
        
        # İkon Ayarı (logo.png dosyası varsa otomatik yüklenir)<
        ikon_yolu = os.path.join(os.path.dirname(__file__), "logo.png")
        if os.path.exists(ikon_yolu):
            self.setWindowIcon(QIcon(ikon_yolu))
            print("Pencere ikonu yüklendi.")

        # Motorlar
        self.hsv_ayar   = HSVAyarlari()
        self.algilayici = KirmiziAlgilayici(self.hsv_ayar)
        self.takip      = HedefTakipMotoru(self.hsv_ayar)
        self.simulasyon = SimulasyonMotoru(adet=14)

        self.azimut      = MERKEZ_AZIMUT
        self.gov         = VARSAYILAN_GOV
        self.kamera_modu = False
        self.aynala      = True   # kamera aynalama
        self._rgb_kare: Optional[np.ndarray] = None
        self._kamera_idx = 0

        # Kamera Worker (Thread yapısı)
        self.kamera_worker: Optional[KameraWorker] = None
        self._kamera_ac(self._kamera_idx)

        # Serial port attributes
        self.serial_port: Optional[serial.Serial] = None
        self.serial_port_name: str = ""
        self.serial_baud_rate: int = 115200

        # Widget'lar
        self.goruntu = KameraGorunumu()
        self.radar   = RadarWidget()
        self.durum   = DurumPaneli()

        self._arayuz_olustur()
        self._hsv_dock_olustur()
        self._stil_uygula()

        # FPS sayacı
        self._fps_kareler: list = []
        self._son_zaman  = time.time()
        self._kare_sayaci = 0

        # Zamanlayıcı ~60 FPS
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._guncelle)
        self._zamanlayici.start(16)

    # ── Kamera ──
    def _kamera_ac(self, idx: int):
        # Önceki worker'ı temizle
        if self.kamera_worker is not None:
            self.kamera_worker.stop()
            self.kamera_worker = None
        
        if idx < 3: # 0, 1, 2 = Kamera indexleri
            self.kamera_worker = KameraWorker(idx, self.algilayici, self.aynala)
            self.kamera_worker.yeni_kare_hazir.connect(self._on_yeni_kare)
            self.kamera_worker.start()
            self.kamera_modu = True
        else: # 3 = Simülasyon
            self.kamera_modu = False

    def _on_yeni_kare(self, qimg: QImage, tespitler: list, w: int, h: int):
        """Kamera thread'inden gelen yeni kare ve tespitleri işler."""
        if not self.kamera_modu:
            return
            
        # Hedef takip güncelle (Kamera modunda)
        self.takip.guncelle(tespitler, self.azimut, self.gov, w, h)
        
        # Görüntüyü ekrana yolla
        self.goruntu.kare_ayarla(qimg)
        
        # Maske/Kenar/Kontur önizlemeleri (Eğer panel açıksa)
        if self.hsv_dock.isVisible():
            self.hsv_panel.maske_widget.image_guncelle(self.algilayici.son_maske)
            self.hsv_panel.kenar_widget.image_guncelle(self.algilayici.son_edges)
            self.hsv_panel.kontur_widget.image_guncelle(self.algilayici.son_konturlar)

    def get_available_serial_ports(self) -> List[str]:
        ports = []
        for port, desc, hwid in serial.tools.list_ports.comports():
            ports.append(port)
        return ports

    # ── Ana arayüz ──
    def _arayuz_olustur(self):
        merkez = QWidget()
        self.setCentralWidget(merkez)
        ana = QHBoxLayout(merkez)
        ana.setContentsMargins(6, 6, 6, 6)
        ana.setSpacing(6)

        ana.addWidget(self.goruntu, stretch=3)

        # Sağ panel (Kaydırılabilir Alan)
        scroll_sag = QScrollArea()
        scroll_sag.setWidgetResizable(True)
        scroll_sag.setFixedWidth(320) # Genişliği sabitleyerek UI kaymasını engelle
        scroll_sag.setFrameShape(QFrame.Shape.NoFrame)
        scroll_sag.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_sag.setStyleSheet("background-color: transparent;")
        
        sag_konteynir = QWidget()
        sag = QVBoxLayout(sag_konteynir)
        sag.setContentsMargins(0, 0, 10, 0) # Kaydırma çubuğu için biraz boşluk
        sag.setSpacing(5)

        # Radar
        lb = QLabel("◆ RADAR GÖRÜNÜMÜ")
        lb.setObjectName("bolumBaslik")
        sag.addWidget(lb, alignment=Qt.AlignmentFlag.AlignHCenter)
        sag.addWidget(self.radar, alignment=Qt.AlignmentFlag.AlignHCenter)

        # Durum
        sag.addWidget(self.durum)

        # GÖV
        lb3 = QLabel("◆ GÖRÜŞ AÇISI (GÖV)")
        lb3.setObjectName("bolumBaslik")
        sag.addWidget(lb3)

        self.gov_slider = QSlider(Qt.Orientation.Horizontal)
        self.gov_slider.setRange(20, 120)
        self.gov_slider.setValue(int(self.gov))
        self.gov_slider.valueChanged.connect(self._gov_degisti)
        sag.addWidget(self.gov_slider)

        self.gov_oku = QLabel(f"GÖV {self.gov:.0f}°")
        self.gov_oku.setObjectName("gosterge")
        sag.addWidget(self.gov_oku, alignment=Qt.AlignmentFlag.AlignHCenter)

        # Ateş kontrol
        lb4 = QLabel("◆ ATEŞ KONTROL")
        lb4.setObjectName("bolumBaslik")
        sag.addWidget(lb4)

        ay = QHBoxLayout()
        self.btn_ates = QPushButton("🔥  ATEŞ ET")
        self.btn_ates.setObjectName("atesBtn")
        self.btn_ates.pressed.connect(self._ates_et)
        ay.addWidget(self.btn_ates)
        bs = QPushButton("↺  SIFIRLA")
        bs.setObjectName("kontrolBtn")
        bs.pressed.connect(self._sifirla)
        ay.addWidget(bs)
        sag.addLayout(ay)

        # Yarışma
        self.btn_baslat = QPushButton("▶ YARIŞMA BAŞLAT")
        self.btn_baslat.setObjectName("kontrolBtn")
        self.btn_baslat.pressed.connect(self._yarisma_toggle)
        sag.addWidget(self.btn_baslat)

        # Alt kontroller
        lb5 = QLabel("◆ SİSTEM KONTROL")
        lb5.setObjectName("bolumBaslik")
        sag.addWidget(lb5)

        # Aynalama
        self.chk_aynala = QCheckBox("Kamera Aynala")
        self.chk_aynala.setChecked(True)
        self.chk_aynala.stateChanged.connect(
            lambda v: setattr(self, 'aynala', v == Qt.CheckState.Checked.value)
        )
        sag.addWidget(self.chk_aynala)

        # Kamera seçimi
        kam_yer = QHBoxLayout()
        kam_yer.addWidget(QLabel("Kamera:"))
        self.kamera_combo = QComboBox()
        self.kamera_combo.addItems(["Kamera 0", "Kamera 1", "Kamera 2", "Simülasyon"])
        self.kamera_combo.currentIndexChanged.connect(self._kamera_secildi)
        kam_yer.addWidget(self.kamera_combo)
        sag.addLayout(kam_yer)

        # Ekran göürntüsü
        btn_ss = QPushButton("📸 EKRAN GÖRÜNTÜSÜ (F5)")
        btn_ss.setObjectName("kontrolBtn")
        btn_ss.pressed.connect(self._ekran_goruntusu)
        sag.addWidget(btn_ss)

        # HSV panel toggle
        self.btn_hsv = QPushButton("🎨 HSV AYARLARI AÇ/KAPAT")
        self.btn_hsv.setObjectName("kontrolBtn")
        self.btn_hsv.pressed.connect(self._hsv_toggle)
        sag.addWidget(self.btn_hsv)

        # Serial Port Control
        gb_serial = QGroupBox("◆ SERİ PORT KONTROL")
        gb_serial.setObjectName("bolumBaslik")
        vbox_serial = QVBoxLayout(gb_serial)

        # Port Selection
        serial_port_layout = QHBoxLayout()
        serial_port_layout.addWidget(QLabel("Port:"))
        self.serial_port_combo = QComboBox()
        self.serial_port_combo.addItems(self.get_available_serial_ports())
        self.serial_port_name = self.serial_port_combo.currentText() # Initialize with current selection
        self.serial_port_combo.currentIndexChanged.connect(self._serial_port_selected)
        serial_port_layout.addWidget(self.serial_port_combo)
        vbox_serial.addLayout(serial_port_layout)

        # Baud Rate
        baud_rate_layout = QHBoxLayout()
        baud_rate_layout.addWidget(QLabel("Baud:"))
        self.baud_rate_spinbox = QSpinBox()
        self.baud_rate_spinbox.setRange(9600, 115200) # Common baud rates
        self.baud_rate_spinbox.setValue(self.serial_baud_rate)
        self.baud_rate_spinbox.valueChanged.connect(self._baud_rate_changed)
        baud_rate_layout.addWidget(self.baud_rate_spinbox)
        vbox_serial.addLayout(baud_rate_layout)

        # Connect/Disconnect Buttons
        serial_btn_layout = QHBoxLayout()
        self.btn_serial_connect = QPushButton("🔌 BAĞLAN")
        self.btn_serial_connect.setObjectName("kontrolBtn")
        self.btn_serial_connect.pressed.connect(self._connect_serial)
        serial_btn_layout.addWidget(self.btn_serial_connect)

        self.btn_serial_disconnect = QPushButton("🚫 KES")
        self.btn_serial_disconnect.setObjectName("kontrolBtn")
        self.btn_serial_disconnect.pressed.connect(self._disconnect_serial)
        self.btn_serial_disconnect.setEnabled(False) # Initially disabled
        serial_btn_layout.addWidget(self.btn_serial_disconnect)
        vbox_serial.addLayout(serial_btn_layout)

        sag.addWidget(gb_serial)

        sag.addStretch()
        
        scroll_sag.setWidget(sag_konteynir)
        ana.addWidget(scroll_sag, stretch=1)

    # ── HSV Dock ──
    def _hsv_dock_olustur(self):
        self.hsv_panel = HSVAyarPaneli(self.hsv_ayar)

        scroll = QScrollArea()
        scroll.setWidget(self.hsv_panel)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(320)
        scroll.setMinimumHeight(600)

        # Panelin ana arayüzü kaydırmaması için bağımsız bir pencere olarak yapılandırılması
        self.hsv_dock = QDockWidget("HSV RENK AYARLARI", self)
        self.hsv_dock.setWidget(scroll)
        self.hsv_dock.setFloating(True)
        # Bağımsız pencere davranışı: Simgeyi kaldır, başlık ve kapatma butonunu tut
        self.hsv_dock.setWindowFlags(
            Qt.WindowType.Window | 
            Qt.WindowType.CustomizeWindowHint | 
            Qt.WindowType.WindowTitleHint | 
            Qt.WindowType.WindowCloseButtonHint
        )
        self.hsv_dock.setWindowIcon(QIcon()) # Boş ikon set et
        self.hsv_dock.hide()

    # ── Stil ──
    def _stil_uygula(self):
        self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #050505; color: #00FFFF;
            }
            QLabel {
                color: #00FFFF;
                font-family: Consolas, 'Courier New', monospace;
                font-size: 11px;
            }
            QLabel#bolumBaslik {
                font-size: 10px; font-weight: bold;
                padding: 2px 0; border-bottom: 1px solid rgba(0,255,255,0.2);
            }
            QLabel#gosterge {
                font-size: 16px; font-weight: bold; letter-spacing: 2px;
            }
            QSlider::groove:horizontal {
                height: 5px; background: #0a1a1a;
                border: 1px solid rgba(0,255,255,0.2); border-radius: 2px;
            }
            QSlider::handle:horizontal {
                background: #00FFFF; width: 14px; height: 14px;
                margin: -5px 0; border-radius: 7px; border: 2px solid #005555;
            }
            QSlider::sub-page:horizontal {
                background: rgba(0,255,255,0.15); border-radius: 2px;
            }
            QPushButton#kontrolBtn {
                background-color: #0a1a1a; color: #00FFFF;
                border: 1px solid rgba(0,255,255,0.3); border-radius: 3px;
                padding: 5px 10px; font-family: Consolas; font-size: 10px;
                font-weight: bold;
            }
            QPushButton#kontrolBtn:hover {
                background-color: #0d2a2a; border-color: rgba(0,255,255,0.6);
            }
            QPushButton#kontrolBtn:pressed {
                background-color: #00FFFF; color: #050505;
            }
            QPushButton#atesBtn {
                background-color: #1a0505; color: #FF0000;
                border: 2px solid rgba(255,0,0,0.5); border-radius: 5px;
                padding: 8px 14px; font-family: Consolas; font-size: 12px;
                font-weight: bold;
            }
            QPushButton#atesBtn:hover {
                background-color: #2a0a0a; border-color: rgba(255,0,0,0.8);
            }
            QPushButton#atesBtn:pressed {
                background-color: #FF0000; color: #050505;
            }
            QCheckBox {
                color: #00FFFF; font-family: Consolas; font-size: 10px;
            }
            QCheckBox::indicator { width: 14px; height: 14px; }
            QCheckBox::indicator:unchecked {
                border: 1px solid #00FFFF; background: #050505;
            }
            QCheckBox::indicator:checked {
                border: 1px solid #00FFFF; background: #00FFFF;
            }
            QComboBox {
                background-color: #0a1a1a; color: #00FFFF;
                border: 1px solid rgba(0,255,255,0.3); border-radius: 3px;
                padding: 3px 8px; font-family: Consolas; font-size: 10px;
            }
            QComboBox::drop-down {
                border: none; width: 20px;
            }
            QComboBox QAbstractItemView {
                background-color: #0a1a1a; color: #00FFFF;
                selection-background-color: #005555;
            }
            QGroupBox {
                border: 1px solid rgba(0,255,255,0.2); border-radius: 4px;
                margin-top: 10px; padding-top: 14px;
            }
            QGroupBox::title {
                subcontrol-origin: margin; left: 8px; padding: 0 4px;
            }
            QDockWidget {
                color: #00FFFF; font-family: Consolas; font-weight: bold;
            }
            QDockWidget::title {
                background: #0a1a1a; padding: 4px;
                border: 1px solid rgba(0,255,255,0.2);
            }
            QScrollArea { border: none; }
            QSpinBox {
                background-color: #0a1a1a; color: #00FFFF;
                border: 1px solid rgba(0,255,255,0.3);
                font-family: Consolas;
            }
        """)

    # ══════════════════ OLAYLAR ══════════════════

    def _gov_degisti(self, v):
        self.gov = float(v)
        self.gov_oku.setText(f"GÖV {self.gov:.0f}°")

    def _ates_et(self):
        self.goruntu.ates_efekti()
        
        # Hedef listesini al
        hedefler = self.takip.hedefler if self.kamera_modu else self.simulasyon.hedefler
        
        # Vurulmamış tehditleri filtrele
        adaylar = [h for h in hedefler if h.tehdit and not h.vuruldu]
        
        if adaylar:
            en_uzak = max(adaylar, key=lambda h: h.mesafe_tahmini)
            en_uzak.vuruldu = True
            en_uzak.yok_olma_sayaci = 45  # Animasyon süresi
            self.durum.imha_sayisi += 1

        # Seri port açıksa "ateş" komutu gönder
        if self.serial_port and self.serial_port.is_open:
            try:
                self.serial_port.write(b"F-1\n") # "Fire" command
                print("Sent: F-1") # For debugging
            except serial.SerialException as e:
                print(f"Seri porta yazma hatası: {e}")
                self._disconnect_serial() # Disconnect on error

    def _sifirla(self):
        self.durum.imha_sayisi = 0
        self.durum.yarisma_basladi = False
        self.btn_baslat.setText("▶ YARIŞMA BAŞLAT")
    def _yarisma_toggle(self):
        if not self.durum.yarisma_basladi:
            self.durum.yarisma_basladi = True
            self.durum._baslangic = time.time()
            self.btn_baslat.setText("⏸ DURDUR")
        else:
            self.durum.yarisma_basladi = False
            self.btn_baslat.setText("▶ YARIŞMA BAŞLAT")
    def _kamera_secildi(self, idx):
        self._kamera_idx = idx
        self._kamera_ac(idx)

    def _hsv_toggle(self):
        self.hsv_dock.setVisible(not self.hsv_dock.isVisible())
    def _ekran_goruntusu(self):
        zaman = time.strftime("%Y%m%d_%H%M%S")
        dosya = os.path.join(os.path.dirname(__file__), f"ekran_{zaman}.png")
        ekran = self.grab()
        ekran.save(dosya, "PNG")
    def keyPressEvent(self, event):
        k = event.key()
        if k == Qt.Key.Key_Space:
            self._ates_et()
        elif k == Qt.Key.Key_R:
            self._sifirla()
        elif k == Qt.Key.Key_F5:
            self._ekran_goruntusu()
        elif k == Qt.Key.Key_F11:
            if self.isFullScreen():
                self.showNormal()
            else:
                self.showFullScreen()
        elif k == Qt.Key.Key_H:
            self._hsv_toggle()
        elif k == Qt.Key.Key_Q:
            self.close()
        else:
            super().keyPressEvent(event)
    # ══════════════════ SERİ PORT OLAYLARI ══════════════════
    def _serial_port_selected(self, index):
        self.serial_port_name = self.serial_port_combo.currentText()
    def _baud_rate_changed(self, value):
        self.serial_baud_rate = value
    def _connect_serial(self):
        if not self.serial_port_name:
            print("Seri port seçili değil.")
            return
        try:
            self.serial_port = serial.Serial(
                self.serial_port_name, self.serial_baud_rate, timeout=1)
            print(f"Seri port {self.serial_port_name} {self.serial_baud_rate} baud ile bağlandı.")
            self.btn_serial_connect.setEnabled(False)
            self.btn_serial_disconnect.setEnabled(True)
            self.serial_port_combo.setEnabled(False)
            self.baud_rate_spinbox.setEnabled(False)
        except serial.SerialException as e:
            print(f"Seri porta bağlanılamadı: {e}")
    def _disconnect_serial(self):
        if self.serial_port and self.serial_port.is_open:
            self.serial_port.close()
            self.serial_port = None
            print("Seri port bağlantısı kesildi.")
            self.btn_serial_connect.setEnabled(True)
            self.btn_serial_disconnect.setEnabled(False)
            self.serial_port_combo.setEnabled(True)
            self.baud_rate_spinbox.setEnabled(True)
        else:
            print("Seri port zaten bağlı değil.")
    # ══════════════════ ANA DÖNGÜ ══════════════════
    def _guncelle(self):
        simdi = time.time()
        dt = simdi - self._son_zaman
        self._son_zaman = simdi
        self._kare_sayaci += 1
        
        # FPS hesapla
        self._fps_kareler.append(simdi)
        self._fps_kareler = [t for t in self._fps_kareler if simdi - t < 1.0]
        fps = len(self._fps_kareler)
        
        hedefler: List[Hedef] = []
        if self.kamera_modu:
            # Hedefler zaten _on_yeni_kare içinde self.takip üzerinden güncelleniyor
            hedefler = self.takip.hedefler
        else:
            self.simulasyon.guncelle(dt)
            hedefler = self.simulasyon.hedefler
            
        # Vurulan hedeflerin animasyon sayacını düşür
        for h in hedefler:
            if h.vuruldu and h.yok_olma_sayaci > 0:
                h.yok_olma_sayaci -= 1
                
        # Servo açı hesapla (en uzaktaki tehdide yönel)
        furthest_threat_target = None
        if hedefler:
            eligible_threats = [
                t for t in hedefler
                if t.tehdit and not t.vuruldu and abs(t.aci - self.azimut) <= self.gov / 2]
            if eligible_threats:
                furthest_threat_target = max(eligible_threats, key=lambda t: t.mesafe_tahmini)
                
        if furthest_threat_target:
            target_pan_angle = furthest_threat_target.aci
            target_tilt_angle = furthest_threat_target.yukselti_aci
            self.durum.servo_pan = target_pan_angle
            self.durum.servo_tilt = target_tilt_angle
            if self.serial_port and self.serial_port.is_open:
                try:
                    command = f"p-{target_tilt_angle:.1f}, y-{target_pan_angle:.1f}\n"
                    self.serial_port.write(command.encode('utf-8'))
                except serial.SerialException:
                    self._disconnect_serial()
        else:
            self.durum.servo_pan = self.azimut
            self.durum.servo_tilt = 0.0
            if self.serial_port and self.serial_port.is_open:
                try:
                    command = f"p-{self.durum.servo_tilt:.1f}, y-{self.durum.servo_pan:.1f}\n"
                    self.serial_port.write(command.encode('utf-8'))
                except serial.SerialException:
                    self._disconnect_serial()
                    
        # Widget güncelle
        self.goruntu.azimut     = self.durum.servo_pan
        self.goruntu.gov        = self.gov
        self.goruntu.kamera_modu = self.kamera_modu
        self.goruntu._fps_gercek = fps
        self.goruntu.hedefleri_ayarla(hedefler)
        
        self.radar.azimut = self.durum.servo_pan
        self.radar.gov    = self.gov
        self.radar.hedefleri_ayarla(hedefler)
        
        self.durum.azimut     = self.azimut
        self.durum.gov        = self.gov
        self.durum.kamera_modu = self.kamera_modu
        self.durum.hedefleri_ayarla(hedefler)
        
        self.goruntu.update()
        self.radar.update()
        self.durum.update()

    def closeEvent(self, event):
        if self.kamera_worker is not None:
            self.kamera_worker.stop()
        super().closeEvent(event)

# ═══════════════════════ GİRİŞ NOKTASI ════════════════════════════════
def main():
    uygulama = QApplication(sys.argv)
    uygulama.setStyle("Fusion")
    pencere = AnaEkran()
    pencere.showFullScreen()
    sys.exit(uygulama.exec())


if __name__ == "__main__":
    main()