import sys
import math
import random
import time
import os
from collections import deque
from enum import Enum
from pathlib import Path
import serial.tools.list_ports
from dataclasses import dataclass, field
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
from PyQt6.QtCore import Qt, QTimer, QRectF, QPointF, QThread, pyqtSignal
from PyQt6.QtGui import (
    QPainter, QColor, QPen, QBrush, QFont, QRadialGradient,
    QLinearGradient, QImage, QPolygonF, QPixmap, QIcon,
)

# YOLO koşullu import (ultralytics yüklü değilse HSV-only mod çalışır)
try:
    from ultralytics import YOLO
    YOLO_MEVCUT = True
except Exception:
    YOLO_MEVCUT = False
    print("[BİLGİ] ultralytics/torch yüklenemedi — YOLO algılama devre dışı, sadece HSV modu aktif")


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

# Dost/Düşman renk paleti
COL_BLUE       = QColor("#0088FF")
COL_BLUE_DIM   = QColor(0, 136, 255, 50)
COL_BLUE_MID   = QColor(0, 136, 255, 110)
COL_GREEN_DIM  = QColor(0, 255, 102, 50)
COL_GREEN_MID  = QColor(0, 255, 102, 110)


# ── Algılama ve Seri Port Modları ──

class AlgilamaModu(Enum):
    SADECE_HSV = "Sadece HSV"
    SADECE_YOLO = "Sadece YOLO"
    HIBRIT = "Hibrit (YOLO+HSV)"


class SeriModu(Enum):
    ACI = "Açı (p-tilt, y-pan)"
    DELTA = "Delta (dx, dy)"


# Ön-hesaplanmış QFont nesneleri (paintEvent'te her karede yeniden oluşturmayı önler)
_FONT_MONO_7  = QFont(FONT_MONO, 7)
_FONT_MONO_8  = QFont(FONT_MONO, 8)
_FONT_MONO_9  = QFont(FONT_MONO, 9)
_FONT_MONO_9B = QFont(FONT_MONO, 9, QFont.Weight.Bold)
_FONT_MONO_10 = QFont(FONT_MONO, 10)
_FONT_MONO_10B = QFont(FONT_MONO, 10, QFont.Weight.Bold)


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
    # ── Hibrit Algılama Bilgileri ──
    sinif: str = ""              # YOLO sınıf adı (ör. "ucak", "iha")
    guven: float = 0.0           # YOLO güven skoru (0.0-1.0)
    renk_sinif: str = ""         # HSV renk sınıfı: "kirmizi"/"mavi"/"yesil"
    dost: bool = False           # True = dost (mavi/yeşil), False = düşman/bilinmiyor
    delta_x: float = 0.0        # Merkeze piksel delta X
    delta_y: float = 0.0        # Merkeze piksel delta Y
    kaynak: str = "hsv"          # Algılama kaynağı: "yolo"/"hsv"/"hibrit"
    # Simülasyon
    sim_mesafe: float = 200.0
    sim_hiz: float = 0.1
    sim_yon: float = 1.0
    sim_boyut: float = 20.0


# ══════════════════ HSV AYAR VERİ SINIFI ═══════════════════════════════

class HSVAyarlari:
    """Kırmızı algılama için canlı ayarlanabilir HSV eşik değerleri."""

    def __init__(self):
        # Aralık 1: düşük kırmızı (H ≈ 0°) — DÜŞMAN
        self.h1_min, self.s1_min, self.v1_min = 0,   150, 80
        self.h1_max, self.s1_max, self.v1_max = 8,   255, 255
        # Aralık 2: yüksek kırmızı (H ≈ 170°) — DÜŞMAN
        self.h2_min, self.s2_min, self.v2_min = 165, 150, 80
        self.h2_max, self.s2_max, self.v2_max = 180, 255, 255
        # Mavi aralık — DOST
        self.mavi_h_min, self.mavi_s_min, self.mavi_v_min = 100, 150, 80
        self.mavi_h_max, self.mavi_s_max, self.mavi_v_max = 130, 255, 255
        # Yeşil aralık — DOST
        self.yesil_h_min, self.yesil_s_min, self.yesil_v_min = 35, 150, 80
        self.yesil_h_max, self.yesil_s_max, self.yesil_v_max = 85, 255, 255
        # Morfoloji & filtre
        self.cekirdek_boyut: int = 5
        self.min_alan: int = 800
        self.mesafe_k: float = 15000.0  # mesafe ≈ K / √alan
        # NMS eşik değeri (çakışan kutuları birleştirmek için)
        self.nms_esik: float = 0.4
        # Önbellek (çerçeve başına numpy array yaratmayı önler)
        self._cache_gecerli = False
        self._alt1 = np.array([0, 0, 0], dtype=np.uint8)
        self._ust1 = np.array([0, 0, 0], dtype=np.uint8)
        self._alt2 = np.array([0, 0, 0], dtype=np.uint8)
        self._ust2 = np.array([0, 0, 0], dtype=np.uint8)
        self._mavi_alt = np.array([0, 0, 0], dtype=np.uint8)
        self._mavi_ust = np.array([0, 0, 0], dtype=np.uint8)
        self._yesil_alt = np.array([0, 0, 0], dtype=np.uint8)
        self._yesil_ust = np.array([0, 0, 0], dtype=np.uint8)

    def _cache_guncelle(self):
        """HSV eşik değerlerini numpy önbelleğine al."""
        self._alt1 = np.array([self.h1_min, self.s1_min, self.v1_min], dtype=np.uint8)
        self._ust1 = np.array([self.h1_max, self.s1_max, self.v1_max], dtype=np.uint8)
        self._alt2 = np.array([self.h2_min, self.s2_min, self.v2_min], dtype=np.uint8)
        self._ust2 = np.array([self.h2_max, self.s2_max, self.v2_max], dtype=np.uint8)
        self._mavi_alt = np.array([self.mavi_h_min, self.mavi_s_min, self.mavi_v_min], dtype=np.uint8)
        self._mavi_ust = np.array([self.mavi_h_max, self.mavi_s_max, self.mavi_v_max], dtype=np.uint8)
        self._yesil_alt = np.array([self.yesil_h_min, self.yesil_s_min, self.yesil_v_min], dtype=np.uint8)
        self._yesil_ust = np.array([self.yesil_h_max, self.yesil_s_max, self.yesil_v_max], dtype=np.uint8)
        self._cache_gecerli = True

    def alt1(self) -> np.ndarray:
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._alt1

    def ust1(self) -> np.ndarray:
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._ust1

    def alt2(self) -> np.ndarray:
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._alt2

    def ust2(self) -> np.ndarray:
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._ust2

    def mavi_alt(self) -> np.ndarray:
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._mavi_alt

    def mavi_ust(self) -> np.ndarray:
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._mavi_ust

    def yesil_alt(self) -> np.ndarray:
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._yesil_alt

    def yesil_ust(self) -> np.ndarray:
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._yesil_ust

    def invalidate(self):
        """Slider değiştiğinde önbelleği geçersiz kıl."""
        self._cache_gecerli = False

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
        self.debug_aktif = False  # Debug görüntüleri sadece panel açıkken hesaplanır

    @staticmethod
    def _nms(kutular: List[Tuple[int, int, int, int, float, str]],
             esik: float = 0.4) -> List[Tuple[int, int, int, int, float, str]]:
        """Non-Maximum Suppression: Çakışan kutuları birleştirir."""
        if not kutular:
            return []

        # Alana göre büyükten küçüğe sırala
        kutular = sorted(kutular, key=lambda k: k[4], reverse=True)
        secilen: List[Tuple[int, int, int, int, float, str]] = []

        while kutular:
            en_iyi = kutular.pop(0)
            bx1, by1, bw1, bh1 = en_iyi[0], en_iyi[1], en_iyi[2], en_iyi[3]
            kalan = []
            for kutu in kutular:
                bx2, by2, bw2, bh2 = kutu[0], kutu[1], kutu[2], kutu[3]
                # IoU (Intersection over Union) hesapla
                x_sol  = max(bx1, bx2)
                y_ust  = max(by1, by2)
                x_sag  = min(bx1 + bw1, bx2 + bw2)
                y_alt  = min(by1 + bh1, by2 + bh2)
                kesisim = max(0, x_sag - x_sol) * max(0, y_alt - y_ust)
                birlesim = bw1 * bh1 + bw2 * bh2 - kesisim
                iou = kesisim / max(birlesim, 1)
                if iou < esik:
                    kalan.append(kutu)
                # Çakışan kutu bastırılır (eklenmez)
            kutular = kalan
            secilen.append(en_iyi)
        return secilen

    def algila(self, kare: np.ndarray) -> List[Tuple[int, int, int, int, float, str]]:
        kb = self.ayarlar.cekirdek_boyut
        if kb % 2 == 0: kb += 1
        cekirdek = np.ones((kb, kb), np.uint8)

        # Gürültü Filtreleme — önce bulanıklaştır sonra HSV'ye çevir
        bulanik = cv2.GaussianBlur(kare, (5, 5), 0)
        hsv = cv2.cvtColor(bulanik, cv2.COLOR_BGR2HSV)

        # Renk Maskeleme
        maske1 = cv2.inRange(hsv, self.ayarlar.alt1(), self.ayarlar.ust1())
        maske2 = cv2.inRange(hsv, self.ayarlar.alt2(), self.ayarlar.ust2())
        maske = maske1 | maske2

        # Morfoloji: Önce OPEN (küçük gürültü temizle), sonra CLOSE (boşluk doldur), sonra DILATE (birleştir)
        maske = cv2.morphologyEx(maske, cv2.MORPH_OPEN, cekirdek, iterations=2)
        maske = cv2.morphologyEx(maske, cv2.MORPH_CLOSE, cekirdek, iterations=3)
        maske = cv2.dilate(maske, cekirdek, iterations=1)
        self.son_maske = maske

        # Debug görüntüleri sadece panel açıkken hesapla (performans)
        if self.debug_aktif:
            self.son_edges = cv2.Canny(maske, 50, 150)
            konturlar, _ = cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            self.son_konturlar = np.zeros_like(kare)
            cv2.drawContours(self.son_konturlar, konturlar, -1, (0, 255, 0), 2)
        else:
            konturlar, _ = cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            self.son_edges = None
            self.son_konturlar = None

        tespitler = []
        for k in konturlar:
            alan = cv2.contourArea(k)
            if alan >= self.ayarlar.min_alan:
                bx, by, bw, bh = cv2.boundingRect(k)

                # En-boy oranı filtresi — çok aşırı şekiller genelde gürültüdür
                oran = float(bw) / max(bh, 1)
                if oran > 6.0 or oran < 0.15:
                    continue

                peri = cv2.arcLength(k, True)
                approx = cv2.approxPolyDP(k, 0.02 * peri, True)
                kose = len(approx)

                # Doluluk oranı — kontur kutusunun ne kadarı dolu
                doluluk = alan / max(bw * bh, 1)
                if doluluk < 0.2:
                    continue  # Çok seyrek — muhtemelen gürültü

                tip = "BILINMIYOR"
                if kose == 3: tip = "UCGEN"
                elif kose == 4: tip = "KARE" if 0.9 <= oran <= 1.1 else "DIKDORTGEN"
                elif 8 <= kose <= 16: tip = "DAIRE"
                elif 1.3 < oran < 3.5: tip = "UCAK"

                tespitler.append((bx, by, bw, bh, alan, tip))

        # NMS uygula — çakışan kutuları birleştir
        tespitler = self._nms(tespitler, self.ayarlar.nms_esik)

        return tespitler


# ═══════════════════ RENK DOĞRULAYICI ══════════════════════════════════

class RenkDogrulayici:
    """
    YOLO tespit bölgesinde (ROI) HSV renk doğrulaması yapar.
    Kırmızı = düşman, Mavi/Yeşil = dost olarak sınıflandırır.
    """

    def __init__(self, hsv_ayar: HSVAyarlari):
        self.ayarlar = hsv_ayar
        self.min_piksel_orani = 0.15  # En az %15 piksel eşleşmeli

    def siniflandir(self, kare: np.ndarray, bx: int, by: int,
                    bw: int, bh: int) -> str:
        """
        ROI bölgesindeki baskın rengi belirler.
        Döndürür: 'kirmizi', 'mavi', 'yesil' veya 'bilinmiyor'
        """
        h_frame, w_frame = kare.shape[:2]

        # ROI sınırlarını kırp (frame dışına taşmayı önle)
        x1 = max(0, bx)
        y1 = max(0, by)
        x2 = min(w_frame, bx + bw)
        y2 = min(h_frame, by + bh)

        if x2 - x1 < 5 or y2 - y1 < 5:
            return "bilinmiyor"

        roi = kare[y1:y2, x1:x2]
        hsv_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        toplam_piksel = max(hsv_roi.shape[0] * hsv_roi.shape[1], 1)

        # Kırmızı kontrol (iki aralık)
        m1 = cv2.inRange(hsv_roi, self.ayarlar.alt1(), self.ayarlar.ust1())
        m2 = cv2.inRange(hsv_roi, self.ayarlar.alt2(), self.ayarlar.ust2())
        kirmizi_oran = (cv2.countNonZero(m1) + cv2.countNonZero(m2)) / toplam_piksel

        # Mavi kontrol
        mavi_m = cv2.inRange(hsv_roi, self.ayarlar.mavi_alt(), self.ayarlar.mavi_ust())
        mavi_oran = cv2.countNonZero(mavi_m) / toplam_piksel

        # Yeşil kontrol
        yesil_m = cv2.inRange(hsv_roi, self.ayarlar.yesil_alt(), self.ayarlar.yesil_ust())
        yesil_oran = cv2.countNonZero(yesil_m) / toplam_piksel

        # En yüksek oranı bul
        oranlar = {"kirmizi": kirmizi_oran, "mavi": mavi_oran, "yesil": yesil_oran}
        en_yuksek = max(oranlar, key=oranlar.get)

        if oranlar[en_yuksek] >= self.min_piksel_orani:
            return en_yuksek
        return "bilinmiyor"


# ═══════════════════ YOLO ALGILAYICI ═══════════════════════════════════

class YoloAlgilayici:
    """
    YOLOv8 tabanlı nesne algılayıcı.
    Model dosyası (best.pt) bulunamazsa veya ultralytics yüklü değilse
    zarif biçimde devre dışı kalır.
    """

    def __init__(self, model_yolu: str = "best.pt", guven_esik: float = 0.5):
        self.model = None
        self.guven_esik = guven_esik
        self.sinif_isimleri: dict = {}
        self._yukle(model_yolu)

    def _yukle(self, yol: str):
        if not YOLO_MEVCUT:
            print("[UYARI] ultralytics yüklü değil — YOLO devre dışı")
            return
        yol_p = Path(yol)
        if not yol_p.exists():
            print(f"[UYARI] YOLO model bulunamadı: {yol} — YOLO devre dışı")
            return
        try:
            import torch
            cihaz = "cuda:0" if torch.cuda.is_available() else "cpu"
            self.model = YOLO(str(yol_p))
            self.model.to(cihaz)
            self.sinif_isimleri = self.model.names or {}
            print(f"[YOLO] Model yüklendi: {yol} | Cihaz: {cihaz} | "
                  f"Sınıflar: {list(self.sinif_isimleri.values())}")
        except Exception as e:
            print(f"[HATA] YOLO model yüklenemedi: {e}")
            self.model = None

    @property
    def hazir(self) -> bool:
        return self.model is not None

    def algila(self, kare: np.ndarray) -> List[Tuple]:
        """
        YOLO ile nesne algılama.
        Döndürür: [(bx, by, bw, bh, alan, sinif_adi, guven), ...]
        """
        if not self.hazir:
            return []
        try:
            sonuclar = self.model.predict(
                kare, conf=self.guven_esik, verbose=False, stream=False
            )
            tespitler: List[Tuple] = []
            for r in sonuclar:
                if r.boxes is None:
                    continue
                for kutu in r.boxes:
                    coords = kutu.xyxy[0].cpu().numpy().astype(int)
                    x1, y1, x2, y2 = coords
                    bw = x2 - x1
                    bh = y2 - y1
                    if bw < 5 or bh < 5:
                        continue
                    cls_id = int(kutu.cls[0])
                    sinif_adi = self.sinif_isimleri.get(cls_id, f"sinif_{cls_id}")
                    guven = float(kutu.conf[0])
                    alan = float(bw * bh)
                    tespitler.append((x1, y1, bw, bh, alan, sinif_adi, guven))
            return tespitler
        except Exception as e:
            print(f"[YOLO HATA] Algılama hatası: {e}")
            return []


# ═══════════════════ HİBRİT ALGILAYICI ════════════════════════════════

class HibritAlgilayici:
    """
    YOLO + HSV hibrit algılama orkestratörü.
    Üç mod destekler:
      • SADECE_HSV  — Mevcut HSV kırmızı algılama (YOLO olmadan çalışır)
      • SADECE_YOLO — Sadece YOLO + renk doğrulama
      • HIBRIT      — YOLO birincil, HSV yedek (en güçlü mod)
    
    Tespit formatı (9-tuple):
      (bx, by, bw, bh, alan, tip/sinif, guven, renk_sinif, kaynak)
    """

    def __init__(self, hsv_ayar: HSVAyarlari,
                 yolo: Optional[YoloAlgilayici] = None,
                 renk: Optional[RenkDogrulayici] = None,
                 mod: AlgilamaModu = AlgilamaModu.SADECE_HSV):
        self.hsv_algilayici = KirmiziAlgilayici(hsv_ayar)
        self.yolo = yolo
        self.renk = renk
        self.mod = mod
        self._hsv_ayar = hsv_ayar

    # ── Debug property proxy'leri (HSV paneli için) ──
    @property
    def debug_aktif(self):
        return self.hsv_algilayici.debug_aktif

    @debug_aktif.setter
    def debug_aktif(self, v):
        self.hsv_algilayici.debug_aktif = v

    @property
    def son_maske(self):
        return self.hsv_algilayici.son_maske

    @property
    def son_edges(self):
        return self.hsv_algilayici.son_edges

    @property
    def son_konturlar(self):
        return self.hsv_algilayici.son_konturlar

    def algila(self, kare: np.ndarray) -> List[Tuple]:
        """Ana algılama metodu — moda göre yönlendirir."""
        if self.mod == AlgilamaModu.SADECE_HSV:
            return self._sadece_hsv(kare)
        elif self.mod == AlgilamaModu.SADECE_YOLO:
            return self._sadece_yolo(kare)
        else:
            return self._hibrit(kare)

    def _sadece_hsv(self, kare: np.ndarray) -> List[Tuple]:
        """Sadece HSV algılama — tüm kırmızı tespitler tehdit."""
        hsv_sonuc = self.hsv_algilayici.algila(kare)
        return [
            (bx, by, bw, bh, alan, tip, 1.0, "kirmizi", "hsv")
            for bx, by, bw, bh, alan, tip in hsv_sonuc
        ]

    def _sadece_yolo(self, kare: np.ndarray) -> List[Tuple]:
        """Sadece YOLO algılama — hız gerektiren durumlar için."""
        if not self.yolo or not self.yolo.hazir:
            return []
        # HSV debug paneli açıksa arka planda maske hesapla
        if self.hsv_algilayici.debug_aktif:
            self.hsv_algilayici.algila(kare)
        yolo_sonuc = self.yolo.algila(kare)
        sonuclar: List[Tuple] = []
        for bx, by, bw, bh, alan, sinif, guven in yolo_sonuc:
            renk = self.renk.siniflandir(kare, bx, by, bw, bh) if self.renk else "bilinmiyor"
            sonuclar.append((bx, by, bw, bh, alan, sinif, guven, renk, "yolo"))
        return sonuclar

    def _hibrit(self, kare: np.ndarray) -> List[Tuple]:
        """
        Hibrit mod — en güçlü algılama:
        1. YOLO ile nesne algıla
        2. Her YOLO tespitini HSV renk doğrulamasıyla zenginleştir
        3. YOLO'nun kaçırdığı kırmızı nesneleri HSV ile bul (yedek)
        """
        sonuclar: List[Tuple] = []

        # 1. YOLO tespitleri — birincil algılama
        if self.yolo and self.yolo.hazir:
            yolo_sonuc = self.yolo.algila(kare)
            for bx, by, bw, bh, alan, sinif, guven in yolo_sonuc:
                renk = (self.renk.siniflandir(kare, bx, by, bw, bh)
                        if self.renk else "bilinmiyor")
                sonuclar.append((bx, by, bw, bh, alan, sinif, guven, renk, "hibrit"))

        # 2. HSV yedek algılama — YOLO ile örtüşmeyen kırmızı nesneler
        hsv_sonuc = self.hsv_algilayici.algila(kare)
        for bx, by, bw, bh, alan, tip in hsv_sonuc:
            ortusme = False
            for s in sonuclar:
                iou = self._iou(bx, by, bw, bh, s[0], s[1], s[2], s[3])
                if iou > 0.3:
                    ortusme = True
                    break
            if not ortusme:
                sonuclar.append((bx, by, bw, bh, alan, tip, 0.8, "kirmizi", "hsv"))

        return sonuclar

    @staticmethod
    def _iou(x1, y1, w1, h1, x2, y2, w2, h2) -> float:
        """Intersection over Union hesapla."""
        xa = max(x1, x2)
        ya = max(y1, y2)
        xb = min(x1 + w1, x2 + w2)
        yb = min(y1 + h1, y2 + h2)
        kesisim = max(0, xb - xa) * max(0, yb - ya)
        birlesim = w1 * h1 + w2 * h2 - kesisim
        return kesisim / max(birlesim, 1)


# ═══════════════════════ HEDEF TAKİP MOTORU ════════════════════════════

class HedefTakipMotoru:
    """Centroid tabanlı basit hedef takip sistemi."""

    def __init__(self, hsv_ayar: HSVAyarlari):
        self.hedefler: List[Hedef] = []
        self._id = 0
        self.maks_kayip = 10
        self.esleme_mesafe = 80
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
                # Hibrit algılama bilgilerini güncelle
                renk = t[7] if len(t) > 7 else "kirmizi"
                hedef.renk_sinif = renk
                hedef.dost = renk in ("mavi", "yesil")
                hedef.tehdit = (renk == "kirmizi")
                hedef.sinif = t[5] if len(t) > 5 else ""
                hedef.guven = t[6] if len(t) > 6 else 0.0
                hedef.kaynak = t[8] if len(t) > 8 else "hsv"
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
            renk = t[7] if len(t) > 7 else "kirmizi"
            yeni = Hedef(
                id=self._id, x=cx, y=cy,
                genislik=t[2], yukseklik=t[3], alan=t[4],
                mesafe_tahmini=self._mesafe(t[4]),
                aci=self._px_aci(cx, azimut, gov, gen),
                yukselti_aci=self._px_yukselti(cy, yuk),
                tehdit=(renk == "kirmizi"),
                sinif=t[5] if len(t) > 5 else "",
                guven=t[6] if len(t) > 6 else 0.0,
                renk_sinif=renk,
                dost=renk in ("mavi", "yesil"),
                kaynak=t[8] if len(t) > 8 else "hsv",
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
        # Nişangah dış halka — kamera modunda geçici olarak küçült (görünürlük için)
        halka_r = 55 if self.kamera_modu else 70
        p.setPen(QPen(COL_CYAN_DIM, 1))
        p.drawEllipse(QPointF(cx, cy), halka_r, halka_r)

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

            # Renk: kırmızı=düşman, mavi/yeşil=dost, bilinmiyor=cyan
            if hedef.dost:
                renk = COL_BLUE if hedef.renk_sinif == "mavi" else COL_GREEN
            elif hedef.tehdit:
                renk = COL_RED
            else:
                renk = COL_CYAN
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
                p.setPen(QPen(COL_AMBER, 1))
                p.setFont(_FONT_MONO_9B)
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

            # Etiket (dost/düşman + YOLO bilgisi)
            p.setPen(QPen(renk, 1))
            p.setFont(_FONT_MONO_8)
            if hedef.dost:
                et = f"DST-{hedef.id:03d}"
            elif hedef.tehdit:
                et = f"THD-{hedef.id:03d}"
            else:
                et = f"OBJ-{hedef.id:03d}"
            # YOLO sınıf ve güven bilgisi
            if hedef.sinif:
                et += f" [{hedef.sinif}]"
            if hedef.guven > 0:
                et += f" {hedef.guven:.0%}"
            p.drawText(sol, ust - 14, et)
            p.drawText(sol, alt + 16, f"{hedef.aci:.1f}°")
            # Mesafe bilgisi
            p.drawText(sol, alt + 30, f"{hedef.mesafe_tahmini:.0f}m")
            # Delta bilgisi (kilitli hedefte göster)
            if kilitli and (hedef.delta_x != 0 or hedef.delta_y != 0):
                p.drawText(sol, alt + 44,
                           f"Δx:{hedef.delta_x:.0f} Δy:{hedef.delta_y:.0f}")

    def _telemetri(self, p, w, h):
        p.setFont(_FONT_MONO_10)
        p.setPen(QPen(COL_TEXT, 1))
        x0, y0 = 18, 28
        mod = "KAMERA" if self.kamera_modu else "SİMÜLASYON"
        ts = sum(1 for t in self._hedefler if t.tehdit)
        ds = sum(1 for t in self._hedefler if t.dost)
        gov_t = sum(1 for t in self._hedefler
                    if t.tehdit and abs(t.aci - self.azimut) <= self.gov / 2)
        kilit_str = f"THD-{self._kilitli_id:03d}" if self._kilitli_id else "YOK"
        for i, s in enumerate([
            f"MOD       {mod}",
            f"AZİMUT    {self.azimut:06.2f}°",
            f"GÖV       {self.gov:.0f}°",
            f"ARALIK    {MIN_AZIMUT:.0f}° — {MAX_AZIMUT:.0f}°",
            f"HEDEF     {len(self._hedefler)}  ({ts} THD / {ds} DST)",
            f"GÖV THD   {gov_t}",
            f"KİLİT     {kilit_str}",
            f"FPS       {self._fps_gercek:.0f}",
        ]):
            p.drawText(x0, y0 + i * 18, s)

        # Alt kerteriz
        p.setPen(QPen(COL_CYAN_MID, 1))
        p.setFont(_FONT_MONO_8)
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
            elif h.dost:
                rk = COL_BLUE if grn else COL_BLUE_DIM
                nr = 4 if grn else 2.5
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
        p.setFont(_FONT_MONO_7)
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
        p.setFont(_FONT_MONO_10B)
        p.drawText(12, 20, "◆ SİSTEM DURUMU")
        p.setPen(QPen(COL_PANEL_EDGE, 1))
        p.drawLine(10, 28, w - 10, 28)

        p.setFont(_FONT_MONO_9)
        toplam = len(self._hedefler)
        ts = sum(1 for t in self._hedefler if t.tehdit)
        ds = sum(1 for t in self._hedefler if t.dost)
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
            ("DOST",          f"{ds}",                   COL_BLUE if ds else COL_CYAN),
            ("GÖV THD",       f"{gt}",                  COL_RED if gt else COL_GREEN),
            ("İMHA",          f"{self.imha_sayisi}",    COL_GREEN),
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
        a.invalidate()  # Numpy önbelleğini geçersiz kıl
            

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
        self._isleniyor = False  # Kare düşürme bayrağı

    def stop(self):
        self.running = False
        self.wait()

    def run(self):
        # Windows'ta DSHOW backend'i genellikle daha yüksek FPS ve stabilite sağlar
        self._kamera = cv2.VideoCapture(self.idx, cv2.CAP_DSHOW)
        if not self._kamera.isOpened():
            # Fallback: DSHOW olmadan dene
            self._kamera = cv2.VideoCapture(self.idx)
        
        if not self._kamera.isOpened():
            print(f"[HATA] Kamera {self.idx} açılamadı!")
            return

        # Yüksek FPS için MJPG formatını zorla
        self._kamera.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
        
        # Çözünürlüğü 720p yap
        self._kamera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self._kamera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        
        # Dahili kamera arabellek boyutunu küçült (gecikmeyi azaltır)
        self._kamera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        
        # Maksimum FPS talebi
        self._kamera.set(cv2.CAP_PROP_FPS, 60)

        while self.running:
            ok, kare = self._kamera.read()
            if not ok or kare is None:
                self.msleep(50)
                continue

            if self.aynala:
                kare = cv2.flip(kare, 1)

            # Görüntü işleme (ağır kısım)
            tespitler = self.algilayici.algila(kare)

            # BGR -> RGB dönüşümü
            rgb = cv2.cvtColor(kare, cv2.COLOR_BGR2RGB)
            h, w, ch = rgb.shape
            bytes_per_line = ch * w
            
            # QImage oluştur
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
        self.renk_dogrulayici = RenkDogrulayici(self.hsv_ayar)
        self.yolo_algilayici = YoloAlgilayici(
            model_yolu=os.path.join(os.path.dirname(__file__), "best.pt"),
            guven_esik=0.5,
        )
        self.algilama_modu = AlgilamaModu.SADECE_HSV
        self.seri_modu = SeriModu.ACI
        self.algilayici = HibritAlgilayici(
            self.hsv_ayar,
            self.yolo_algilayici,
            self.renk_dogrulayici,
            self.algilama_modu,
        )
        self.takip      = HedefTakipMotoru(self.hsv_ayar)
        self.simulasyon = SimulasyonMotoru(adet=14)

        self.azimut      = MERKEZ_AZIMUT
        self.gov         = VARSAYILAN_GOV
        self.kamera_modu = False
        self.aynala      = True   # kamera aynalama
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

        # FPS sayacı (deque ile daha verimli)
        self._fps_kareler: deque = deque(maxlen=120)
        self._son_zaman  = time.time()
        self._kare_sayaci = 0

        # Seri port gönderim hız sınırı (max 20Hz ~ 50ms aralık)
        self._son_seri_gonderim = 0.0
        self._SERI_MIN_ARALIK = 0.05  # 50ms = 20Hz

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
        panel_gorunur = self.hsv_dock.isVisible()
        self.algilayici.debug_aktif = panel_gorunur
        if panel_gorunur:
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
        self.chk_aynala.stateChanged.connect(self._aynala_degisti)
        sag.addWidget(self.chk_aynala)

        # Kamera seçimi
        kam_yer = QHBoxLayout()
        kam_yer.addWidget(QLabel("Kamera:"))
        self.kamera_combo = QComboBox()
        self.kamera_combo.addItems(["Kamera 0", "Kamera 1", "Kamera 2", "Simülasyon"])
        self.kamera_combo.currentIndexChanged.connect(self._kamera_secildi)
        kam_yer.addWidget(self.kamera_combo)
        sag.addLayout(kam_yer)

        # ── Algılama modu seçimi ──
        lb_alg = QLabel("◆ ALGILAMA AYARLARI")
        lb_alg.setObjectName("bolumBaslik")
        sag.addWidget(lb_alg)

        alg_yer = QHBoxLayout()
        alg_yer.addWidget(QLabel("Mod:"))
        self.algilama_combo = QComboBox()
        self.algilama_combo.addItems([m.value for m in AlgilamaModu])
        self.algilama_combo.currentIndexChanged.connect(self._algilama_modu_degisti)
        alg_yer.addWidget(self.algilama_combo)
        sag.addLayout(alg_yer)

        # YOLO güven eşiği
        yolo_yer = QHBoxLayout()
        yolo_yer.addWidget(QLabel("YOLO Güven:"))
        self.yolo_guven_slider = QSlider(Qt.Orientation.Horizontal)
        self.yolo_guven_slider.setRange(10, 95)
        self.yolo_guven_slider.setValue(50)
        self.yolo_guven_slider.valueChanged.connect(self._yolo_guven_degisti)
        yolo_yer.addWidget(self.yolo_guven_slider)
        self.yolo_guven_lbl = QLabel("50%")
        self.yolo_guven_lbl.setFixedWidth(35)
        yolo_yer.addWidget(self.yolo_guven_lbl)
        sag.addLayout(yolo_yer)

        # YOLO durum etiketi
        yolo_hazir = self.yolo_algilayici.hazir
        self.yolo_durum_lbl = QLabel(
            "YOLO: HAZIR ✓" if yolo_hazir else "YOLO: DEVRE DIŞI ✗")
        self.yolo_durum_lbl.setStyleSheet(
            "color: #00FF66; font-weight: bold;" if yolo_hazir
            else "color: #FF6666; font-weight: bold;")
        sag.addWidget(self.yolo_durum_lbl)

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

        # Seri haberleşme modu
        seri_mod_yer = QHBoxLayout()
        seri_mod_yer.addWidget(QLabel("Mod:"))
        self.seri_mod_combo = QComboBox()
        self.seri_mod_combo.addItems([m.value for m in SeriModu])
        self.seri_mod_combo.currentIndexChanged.connect(self._seri_modu_degisti)
        seri_mod_yer.addWidget(self.seri_mod_combo)
        vbox_serial.addLayout(seri_mod_yer)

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

    def _aynala_degisti(self, v):
        """Aynalama değiştiğinde hem ana değişkeni hem worker'ı güncelle."""
        self.aynala = (v == Qt.CheckState.Checked.value)
        if self.kamera_worker is not None:
            self.kamera_worker.aynala = self.aynala

    def _gov_degisti(self, v):
        self.gov = float(v)
        self.gov_oku.setText(f"GÖV {self.gov:.0f}°")

    def _ates_et(self):
        self.goruntu.ates_efekti()
        
        # Hedef listesini al
        hedefler = self.takip.hedefler if self.kamera_modu else self.simulasyon.hedefler
        
        # GÖV içindeki vurulmamış tehditleri filtrele
        adaylar = [
            h for h in hedefler
            if h.tehdit and not h.vuruldu
            and abs(h.aci - self.azimut) <= self.gov / 2
        ]
        
        if adaylar:
            # EN YAKIN tehdidi vur (öncelikli tehdit — en yakın, en tehlikeli)
            en_yakin = min(adaylar, key=lambda h: h.mesafe_tahmini)
            en_yakin.vuruldu = True
            en_yakin.yok_olma_sayaci = 45  # Animasyon süresi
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

    def _algilama_modu_degisti(self, idx):
        """Algılama modunu değiştir (HSV / YOLO / Hibrit)."""
        modlar = list(AlgilamaModu)
        if idx < len(modlar):
            self.algilama_modu = modlar[idx]
            self.algilayici.mod = self.algilama_modu
            print(f"[MOD] Algılama modu: {self.algilama_modu.value}")

    def _yolo_guven_degisti(self, v):
        """YOLO güven eşiğini güncelle."""
        self.yolo_guven_lbl.setText(f"{v}%")
        if self.yolo_algilayici:
            self.yolo_algilayici.guven_esik = v / 100.0

    def _seri_modu_degisti(self, idx):
        """Seri haberleşme modunu değiştir (Açı / Delta)."""
        modlar = list(SeriModu)
        if idx < len(modlar):
            self.seri_modu = modlar[idx]
            print(f"[SERİ] Haberleşme modu: {self.seri_modu.value}")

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
        
        # FPS hesapla (deque: eski kayıtları temizle)
        self._fps_kareler.append(simdi)
        while self._fps_kareler and simdi - self._fps_kareler[0] > 1.0:
            self._fps_kareler.popleft()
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
                
        # Servo açı hesapla (EN YAKIN tehdide yönel — öncelikli tehdit)
        oncelikli_hedef = None
        if hedefler:
            uygun_tehditler = [
                t for t in hedefler
                if t.tehdit and not t.vuruldu and abs(t.aci - self.azimut) <= self.gov / 2]
            if uygun_tehditler:
                oncelikli_hedef = min(uygun_tehditler, key=lambda t: t.mesafe_tahmini)
                
        if oncelikli_hedef:
            target_pan = oncelikli_hedef.aci
            target_tilt = oncelikli_hedef.yukselti_aci
            self.durum.servo_pan = target_pan
            self.durum.servo_tilt = target_tilt
        else:
            target_pan = self.azimut
            target_tilt = 0.0
            self.durum.servo_pan = target_pan
            self.durum.servo_tilt = target_tilt

        # Delta hata hesapla (kilitli hedef varsa, frame merkezine göre piksel farkı)
        delta_x, delta_y = 0.0, 0.0
        if oncelikli_hedef and self.kamera_modu:
            frame_w = self.goruntu._kare.width() if self.goruntu._kare else 1280
            frame_h = self.goruntu._kare.height() if self.goruntu._kare else 720
            delta_x = oncelikli_hedef.x - frame_w / 2.0
            delta_y = oncelikli_hedef.y - frame_h / 2.0
            oncelikli_hedef.delta_x = delta_x
            oncelikli_hedef.delta_y = delta_y

        # Seri port gönderimi (throttle: max 20Hz)
        if self.serial_port and self.serial_port.is_open:
            if simdi - self._son_seri_gonderim >= self._SERI_MIN_ARALIK:
                try:
                    if self.seri_modu == SeriModu.DELTA:
                        command = f"dx-{delta_x:.0f}, dy-{delta_y:.0f}\n"
                    else:
                        command = f"p-{target_tilt:.1f}, y-{target_pan:.1f}\n"
                    self.serial_port.write(command.encode('utf-8'))
                    self._son_seri_gonderim = simdi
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