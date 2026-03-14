import sys
import math
import random
import time
import os
import json
import csv
from collections import deque
from enum import Enum
from pathlib import Path
from queue import Queue
import serial.tools.list_ports
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

# ── Torch DLL düzeltmesi (PyQt6'dan ÖNCE yüklenmeli!) ──
# PyQt6 ile CUDA torch arasında DLL çakışması var — torch ÖNCE import edilmeli
if sys.platform == "win32":
    def _torch_dll_fix():
        """torch/lib dizinini DLL arama yoluna ekler — birden fazla yöntemle."""
        import ctypes
        _dll_dirs_added = []

        candidate_dirs = []

        try:
            import importlib.util
            spec = importlib.util.find_spec("torch")
            if spec and spec.origin:
                candidate_dirs.append(Path(spec.origin).parent / "lib")
        except Exception:
            pass

        try:
            import site
            for sp in site.getsitepackages():
                candidate_dirs.append(Path(sp) / "torch" / "lib")
        except Exception:
            pass

        candidate_dirs.append(Path(sys.prefix) / "Lib" / "site-packages" / "torch" / "lib")
        candidate_dirs.append(Path(sys.executable).parent / "Lib" / "site-packages" / "torch" / "lib")

        all_dirs = []
        for cd in candidate_dirs:
            if cd.is_dir():
                all_dirs.append(cd)
                sp = cd.parent.parent
                if sp.is_dir():
                    for nv in sp.glob("nvidia/*/lib"):
                        if nv.is_dir():
                            all_dirs.append(nv)

        for d in all_dirs:
            d_str = str(d)
            if d_str in _dll_dirs_added:
                continue
            _dll_dirs_added.append(d_str)
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(d_str)
                except OSError:
                    pass
            cur_path = os.environ.get("PATH", "")
            if d_str not in cur_path:
                os.environ["PATH"] = d_str + os.pathsep + cur_path

    try:
        _torch_dll_fix()
    except Exception:
        pass

# YOLO koşullu import — PyQt6'dan ÖNCE yapılmalı (CUDA DLL çakışmasını önler)
try:
    from ultralytics import YOLO
    YOLO_MEVCUT = True
except Exception as _yolo_err:
    YOLO_MEVCUT = False
    print(f"[BİLGİ] ultralytics/torch yüklenemedi — YOLO algılama devre dışı, sadece HSV modu aktif")
    print(f"[DETAY] Hata: {type(_yolo_err).__name__}: {_yolo_err}")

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

# ── Servo Sınırları ──
SERVO_PAN_MIN   = 0.0
SERVO_PAN_MAX   = 135.0
SERVO_TILT_MIN  = -30.0
SERVO_TILT_MAX  = 30.0

# ── PID Varsayılan Değerler (Optimize Edilmiş) ──
PID_KP = 0.65     # Daha yüksek: hızlı yanıt
PID_KI = 0.02     # Aynı: integral veriş
PID_KD = 0.35     # Arttırıldı: dişli salınım (overshoot) azaltma

# ── Ateş Doğrulama ──
ATES_OLU_BOLGE = 15        # piksel — merkez etrafındaki ölü bölge yarıçapı (azaltıldı: hassas atış)
ATES_BEKLEME_SURESI = 0.3  # saniye — merkezde kalma süresi (kısaltıldı: hızlı atış)
SERVO_SMOOTH_RATIO = 0.15  # Servo hareketinin yumuşatma oranı (yapay sınırlamak yerine lerp)
TRAIL_DECAY_RATE = 0.92   # İz decay hızı (0=hemen kaybol, 1=asla)

# ── EMA Düzleştirme ──
EMA_ALPHA = 0.5          # EMA smoothing (0.35'den arttırıldı: hızlı hareket için responsive)

# ── Kalibrasyon Dosyası ──
KALIBRASYON_DOSYA = "kalibrasyon.json"


# ── Algılama ve Seri Port Modları ──

class AlgilamaModu(Enum):
    SADECE_HSV = "Sadece HSV"
    SADECE_YOLO = "Sadece YOLO"
    HIBRIT = "Hibrit (YOLO+HSV)"


class SeriModu(Enum):
    ACI = "Açı (x-pan, y-tilt)"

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
    # ── Gelişmiş Takip Bilgileri ──
    hiz_x: float = 0.0           # Piksel/kare hız X
    hiz_y: float = 0.0           # Piksel/kare hız Y
    filtered_x: float = 0.0      # EMA filtrelenmiş X
    filtered_y: float = 0.0      # EMA filtrelenmiş Y
    tahmin_x: float = 0.0        # Kalman tahmin X (kayıp kare sırasında)
    tahmin_y: float = 0.0        # Kalman tahmin Y (kayıp kare sırasında)
    tahmin_aci: float = 0.0      # Velocity-based azimut tahmini (hızlı hedeflerde frame çıkış prevent)
    tahmin_yuk: float = 0.0      # Velocity-based elevation tahmini
    oncelik_puani: float = 0.0   # Hedef öncelik skoru (yüksek = daha tehlikeli)
    kilit_tipi: str = ""         # "HASSAS (BALON)", "GOVDE", "YEDEK"
    onleme_x: float = 0.0        # Önleme hedef noktası X
    onleme_y: float = 0.0        # Önleme hedef noktası Y
    onleme_aci: float = 0.0      # Önleme azimut
    onleme_yuk: float = 0.0      # Önleme yükselti
    merkez_suresi: float = 0.0   # Merkezde kalma süresi (ateş doğrulama için)


# ══════════════════ HSV AYAR VERİ SINIFI ═══════════════════════════════

class HSVAyarlari:
    """Kırmızı algılama için canlı ayarlanabilir HSV eşik değerleri."""

    def __init__(self):
        # Aralık 1: düşük kırmızı (H ≈ 0°) — DÜŞMAN
        self.h1_min, self.s1_min, self.v1_min = 0,   155, 160  # Default values
        self.h1_max, self.s1_max, self.v1_max = 30,  255, 255  # Default values
        # Aralık 2: yüksek kırmızı (H ≈ 170°) — DÜŞMAN
        self.h2_min, self.s2_min, self.v2_min = 111, 110, 140  # Default values
        self.h2_max, self.s2_max, self.v2_max = 180, 255, 255  # Default values
        # Mavi aralık — DOST
        self.mavi_h_min, self.mavi_s_min, self.mavi_v_min = 100, 150, 80
        self.mavi_h_max, self.mavi_s_max, self.mavi_v_max = 130, 255, 255
        # Yeşil aralık — DOST
        self.yesil_h_min, self.yesil_s_min, self.yesil_v_min = 35, 150, 80
        self.yesil_h_max, self.yesil_s_max, self.yesil_v_max = 85, 255, 255
        # Morfoloji & filtre
        self.cekirdek_boyut: int = 5
        self.min_alan: int = 800
        self.min_alan_uzak: int = 80       # MAX RANGE: min_alan %90 azalt (150→80) — çok ufak nesneler
        self.min_alan_yakin: int = 800      # Normal yakın algılama
        self.mesafe_esik_uzak: float = 1.5  # Mesafe eşiği (metre) — 2.0→1.5 (daha erken agresif mode)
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


# ══════════════════ KALIBRASYON VERİ SINIFI ════════════════════════════════

class KalibrasyonVeri:
    """Sistem kalibrasyon parametrelerini tutucu sınıf."""
    
    def __init__(self):
        # Servo sınırları ve merkez
        self.servo_pan_min = SERVO_PAN_MIN
        self.servo_pan_max = SERVO_PAN_MAX
        self.servo_pan_center = MERKEZ_AZIMUT
        self.servo_tilt_min = SERVO_TILT_MIN
        self.servo_tilt_max = SERVO_TILT_MAX
        self.servo_tilt_center = 0.0
        
        # Kamera merkez ofset (piksel cinsinden)
        self.kamera_merkez_x = 640  # 1280/2
        self.kamera_merkez_y = 360  # 720/2
        
        # PID parametreleri
        self.pid_kp = PID_KP
        self.pid_ki = PID_KI
        self.pid_kd = PID_KD
        
        # Ateş doğrulama
        self.ates_olu_bolge = ATES_OLU_BOLGE
        self.ates_bekleme_suresi = ATES_BEKLEME_SURESI
        
        # Açı/Pixel dönüştürme (kalibre edilen değer)
        self.derece_per_pixel_x = 0.066  # 135°/2048 piksel (tahmini)
        self.derece_per_pixel_y = 0.066
    
    def kaydet_json(self, dosya=KALIBRASYON_DOSYA):
        """Kalibrasyon verilerini JSON dosyasına kaydet."""
        veri = {
            "servo_pan_min": self.servo_pan_min,
            "servo_pan_max": self.servo_pan_max,
            "servo_pan_center": self.servo_pan_center,
            "servo_tilt_min": self.servo_tilt_min,
            "servo_tilt_max": self.servo_tilt_max,
            "servo_tilt_center": self.servo_tilt_center,
            "kamera_merkez_x": self.kamera_merkez_x,
            "kamera_merkez_y": self.kamera_merkez_y,
            "pid_kp": self.pid_kp,
            "pid_ki": self.pid_ki,
            "pid_kd": self.pid_kd,
            "ates_olu_bolge": self.ates_olu_bolge,
            "ates_bekleme_suresi": self.ates_bekleme_suresi,
            "derece_per_pixel_x": self.derece_per_pixel_x,
            "derece_per_pixel_y": self.derece_per_pixel_y,
        }
        try:
            with open(dosya, 'w') as f:
                json.dump(veri, f, indent=2)
            print(f"[KALİBRASYON] Veriler kaydedildi: {dosya}")
        except Exception as e:
            print(f"[HATA] Kalibrasyon kaydedilemedi: {e}")
    
    def yukle_json(self, dosya=KALIBRASYON_DOSYA):
        """Kalibrasyon verilerini JSON dosyasından yükle."""
        try:
            with open(dosya, 'r') as f:
                veri = json.load(f)
                # Dict'ten özellikleri set et
                for key, value in veri.items():
                    if hasattr(self, key):
                        setattr(self, key, value)
            print(f"[KALİBRASYON] Veriler yüklendi: {dosya}")
            return True
        except FileNotFoundError:
            print(f"[BİLGİ] Kalibrasyon dosyası bulunamadı, varsayılan değerler kullanılıyor")
            return False
        except Exception as e:
            print(f"[HATA] Kalibrasyon yüklenirken hata: {e}")
            return False


class KirmiziAlgilayici:
    """
    orijinal OpenCV HSV renk uzayında kırmızı nesne algılama sınıfı.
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

    def algila(self, kare: np.ndarray, uzak_nesneler: bool = False) -> List[Tuple[int, int, int, int, float, str]]:
        """
        HSV renk tabanlı kırmızı nesne algılaması.
        uzak_nesneler=True: 3m+ nesneler için min_alan %70 azalt
        """
        kb = self.ayarlar.cekirdek_boyut
        if kb % 2 == 0: kb += 1
        cekirdek = np.ones((kb, kb), np.uint8)
        
        # Gürültü azaltmak için bulanıklaştır
        bulanik = cv2.GaussianBlur(kare, (5, 5), 0)
        
        # Dinamik min_alan seçimi
        min_alan_threshold = self.ayarlar.min_alan_uzak if uzak_nesneler else self.ayarlar.min_alan
        hsv = cv2.cvtColor(bulanik, cv2.COLOR_BGR2HSV)

        # Renk Maskeleme
        maske1 = cv2.inRange(hsv, self.ayarlar.alt1(), self.ayarlar.ust1())
        maske2 = cv2.inRange(hsv, self.ayarlar.alt2(), self.ayarlar.ust2())
        maske = maske1 | maske2

        # Morfoloji: Uzak nesnelerde MİNİMAL işlem, yakın nesnelerde standart
        if uzak_nesneler:
            # Uzak nesneler: morfoloji YOK (ufak pikseller kaybolmasın)
            pass  # Morfoloji işlemi yapma — maskeyi olduğu gibi kullan
        else:
            # Yakın nesneler: standart morfoloji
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
            if alan >= min_alan_threshold:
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

class CokluYoloManager:
    """Ağırlık klasöründeki tüm modelleri yükler ve optimize eder."""
    def __init__(self, model_klasoru="weights", guven_esik=0.45):
        self.guven_esik = guven_esik
        self.modeller = []
        self.model_yolu = Path(os.path.dirname(__file__)) / model_klasoru
        if not self.model_yolu.exists(): self.model_yolu.mkdir(parents=True, exist_ok=True)
        self._yukle()

    def _yukle(self):
        if not YOLO_MEVCUT: return
        import torch
        cihaz = "cuda:0" if torch.cuda.is_available() else "cpu"
        for pt in self.model_yolu.glob("*.pt"):
            try:
                m = YOLO(str(pt))
                m.to(cihaz)
                m.fuse() # Hızlandırma
                self.modeller.append({"model": m, "ad": pt.stem, "fp16": (cihaz != "cpu")})
                print(f"[YOLO+] Aktif: {pt.name}")
            except Exception as e: print(f"[HATA] {pt.name}: {e}")

    @property
    def hazir(self) -> bool:
        return len(self.modeller) > 0

    def algila(self, kare: np.ndarray) -> List[Tuple]:
        if not self.hazir: return []
        tespitler = []
        for m_obj in self.modeller:
            res = m_obj["model"].predict(kare, conf=self.guven_esik, verbose=False, half=m_obj["fp16"], imgsz=640)
            for r in res:
                if r.boxes:
                    for b in r.boxes:
                        x1, y1, x2, y2 = b.xyxy[0].cpu().numpy().astype(int)
                        cls_id = int(b.cls[0])
                        sinif = m_obj["model"].names.get(cls_id, "obj")
                        tespitler.append((x1, y1, x2-x1, y2-y1, float(b.conf[0]), sinif, m_obj["ad"]))
        return self._fusion_nms(tespitler)

    def _fusion_nms(self, tespitler, iou_esik=0.5):
        if not tespitler: return []
        tespitler = sorted(tespitler, key=lambda x: x[4], reverse=True)
        secilenler = []
        while tespitler:
            en_iyi = tespitler.pop(0)
            secilenler.append(en_iyi)
            tespitler = [t for t in tespitler if self._iou(en_iyi, t) < iou_esik]
        return secilenler

    def _iou(self, a, b):
        ax1, ay1, aw, ah = a[0], a[1], a[2], a[3]
        bx1, by1, bw, bh = b[0], b[1], b[2], b[3]
        inter_x = max(0, min(ax1+aw, bx1+bw) - max(ax1, bx1))
        inter_y = max(0, min(ay1+ah, by1+bh) - max(ay1, by1))
        return (inter_x * inter_y) / max(aw*ah + bw*bh - (inter_x * inter_y), 1)

# ═══════════════════ HİBRİT ALGILAYICI ════════════════════════════════

class HibritAlgilayici:
    """Gövde tespiti sonrası balon araması yapan hiyerarşik yapı."""
    def __init__(self, hsv_ayar: HSVAyarlari,
                 yolo: Optional[CokluYoloManager] = None,
                 renk: Optional[RenkDogrulayici] = None,
                 mod: AlgilamaModu = AlgilamaModu.SADECE_HSV):
        self.hsv_algilayici = KirmiziAlgilayici(hsv_ayar)
        self.yolo = yolo
        self.renk = renk
        self.mod = mod
        self._hsv_ayar = hsv_ayar
        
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

    def algila(self, kare: np.ndarray, uzak_nesneler: bool = False) -> List[Tuple]:
        if self.mod == AlgilamaModu.SADECE_HSV:
            hsv_sonuc = self.hsv_algilayici.algila(kare, uzak_nesneler=uzak_nesneler)
            return [(bx + bw//2, by + bh//2, bw, bh, alan, tip, 1.0, "kirmizi", "YEDEK") for bx, by, bw, bh, alan, tip in hsv_sonuc]
        
        final_tespitler = []
        yolo_sonuclar = []
        if self.yolo and self.yolo.hazir:
            yolo_sonuclar = self.yolo.algila(kare)
            
        for (bx, by, bw, bh, conf, sinif, model_ad) in yolo_sonuclar:
            # 1. Gövde ROI (Bölge) Oluştur
            y1, y2 = max(0, by), min(kare.shape[0], by+bh)
            x1, x2 = max(0, bx), min(kare.shape[1], bx+bw)
            if y2 - y1 < 5 or x2 - x1 < 5:
                continue
                
            roi = kare[y1:y2, x1:x2]
            
            # 2. Gövde içinde BALON ara (Daha hassas HSV)
            balon_sonuclar = self.hsv_algilayici.algila(roi, uzak_nesneler=True)
            
            if balon_sonuclar:
                # En büyük balonu seç
                balon = max(balon_sonuclar, key=lambda b: b[4])
                bbx, bby, bbw, bbh, balan, _ = balon
                # Global merkeze dönüştür
                target_x = bx + bbx + (bbw // 2)
                target_y = by + bby + (bbh // 2)
                kilit_tipi = "HASSAS (BALON)"
            else:
                target_x, target_y = bx + (bw // 2), by + (bh // 2)
                kilit_tipi = "GOVDE"
                
            renk_durumu = self.renk.siniflandir(kare, target_x - bw//2, target_y - bh//2, bw, bh) if self.renk else "bilinmiyor"

            final_tespitler.append({
                "x": target_x, "y": target_y, "w": bw, "h": bh, "alan": float(bw*bh),
                "sinif": sinif, "guven": conf, "kaynak": f"{model_ad} + {kilit_tipi}",
                "renk": renk_durumu, "kilit_tipi": kilit_tipi
            })

        # 3. YEDEK (SADECE_YOLO değilse ve hiçbir şey bulamadıysa tüm karede kırmızı ara)
        if self.mod != AlgilamaModu.SADECE_YOLO:
            hsv_yedek = self.hsv_algilayici.algila(kare, uzak_nesneler=uzak_nesneler)
            for (xb, yb, wb, hb, alanb, tipb) in hsv_yedek:
                # Çakışma kontrolü
                ortusme = False
                for ft in final_tespitler:
                    # Basit mesafe kontrolü
                    if math.hypot(ft["x"] - (xb + wb//2), ft["y"] - (yb + hb//2)) < (wb + hb)/2:
                        ortusme = True
                        break
                if not ortusme:
                    final_tespitler.append({
                        "x": xb + (wb // 2), "y": yb + (hb // 2), "w": wb, "h": hb, "alan": alanb,
                        "sinif": "BILINMEYEN", "guven": 0.5, "kaynak": "HSV YEDEK",
                        "renk": "kirmizi", "kilit_tipi": "YEDEK"
                    })
                    
        # Tuple formatına geri dönüştür (Ana sistem ile uyumluluk için):
        # (bx, by, bw, bh, alan, tip/sinif, guven, renk_sinif, kaynak, kilit_tipi)
        tuple_sonuclar = []
        for t in final_tespitler:
            tuple_sonuclar.append((t["x"] - t["w"]//2, t["y"] - t["h"]//2, t["w"], t["h"], t["alan"], t["sinif"], t["guven"], t["renk"], t["kaynak"], t["kilit_tipi"]))
        
        return tuple_sonuclar


# ═══════════════════ KALMAN TAKİP FİLTRESİ ═════════════════════════════

class KalmanTakip:
    """
    4-durumlu Kalman filtresi — tek bir hedef için.
    Durum vektörü: [x, y, vx, vy]
    Ölçüm: [x, y] (piksel koordinatları)
    Sabit hız modeli (constant velocity) — hareketli drone/uçak için ideal.
    """

    def __init__(self, dt: float = 1.0 / 30.0):
        self.kf = cv2.KalmanFilter(4, 2)
        self.kf.transitionMatrix = np.array([
            [1, 0, dt, 0],
            [0, 1, 0, dt],
            [0, 0, 1,  0],
            [0, 0, 0,  1],
        ], dtype=np.float32)
        self.kf.measurementMatrix = np.array([
            [1, 0, 0, 0],
            [0, 1, 0, 0],
        ], dtype=np.float32)
        # ── Optimize Edilmiş Kovaryans ──
        # processNoiseCov düşük: hızlı hareket tespiti
        # measurementNoiseCov düşük: ölçüme güven
        self.kf.processNoiseCov = np.eye(4, dtype=np.float32) * 0.008        # Azaltıldı: daha agresif
        self.kf.measurementNoiseCov = np.eye(2, dtype=np.float32) * 0.15    # Azaltıldı: ölçüme daha çok güven
        self.kf.errorCovPost = np.eye(4, dtype=np.float32)
        self._basladi = False

    def baslat(self, x: float, y: float):
        """İlk ölçümle filtreyi başlat."""
        self.kf.statePost = np.array([[x], [y], [0], [0]], dtype=np.float32)
        self._basladi = True

    @property
    def aktif(self) -> bool:
        return self._basladi

    def tahmin(self) -> Tuple[float, float, float, float]:
        """Bir adım ileri tahmin. Döner: (x, y, vx, vy)"""
        if not self._basladi:
            return 0.0, 0.0, 0.0, 0.0
        s = self.kf.predict().flatten()  # (4,1) -> (4,)
        return float(s[0]), float(s[1]), float(s[2]), float(s[3])

    def guncelle(self, x: float, y: float) -> Tuple[float, float, float, float]:
        """Ölçüm ile durumu düzelt. Döner: (x, y, vx, vy)"""
        if not self._basladi:
            self.baslat(x, y)
            return x, y, 0.0, 0.0
        self.kf.predict()
        olcum = np.array([[x], [y]], dtype=np.float32)
        s = self.kf.correct(olcum).flatten()  # (4,1) -> (4,)
        return float(s[0]), float(s[1]), float(s[2]), float(s[3])


# ═══════════════════ PID KONTROLCÜ ═════════════════════════════════════

class PIDKontrolcu:
    """
    PID kontrolcü — servo motor yönlendirme için.
    Anti-windup ve çıkış sınırlaması dahil.
    """

    def __init__(self, kp: float = PID_KP, ki: float = PID_KI,
                 kd: float = PID_KD, clamp: Tuple[float, float] = (-45.0, 45.0)):
        self.kp = kp
        self.ki = ki
        self.kd = kd
        self.clamp_min, self.clamp_max = clamp
        self._integral = 0.0
        self._onceki_hata = 0.0
        self._onceki_zaman = time.time()

    def hesapla(self, hata: float) -> float:
        """
        Hata değerinden PID çıkışı hesaplar.
        hata: hedef pozisyon - mevcut pozisyon (piksel veya açı)
        """
        simdi = time.time()
        dt = simdi - self._onceki_zaman
        if dt <= 0:
            dt = 1e-6
        self._onceki_zaman = simdi

        # Oransal (P) — en önemli bileşen
        p = self.kp * hata

        # İntegral (I) — anti-windup
        self._integral += hata * dt
        self._integral = max(self.clamp_min / max(self.ki, 1e-6),
                             min(self.clamp_max / max(self.ki, 1e-6),
                                 self._integral))
        i = self.ki * self._integral

        # Türev (D) — hızlı hareket dampingine — salınım azaltma
        d = self.kd * (hata - self._onceki_hata) / dt
        self._onceki_hata = hata

        # Toplam çıkış — sınırla
        cikis = p + i + d
        return max(self.clamp_min, min(self.clamp_max, cikis))

    def sifirla(self):
        """Kontrolcüyü sıfırla (hedef değiştiğinde)."""
        self._integral = 0.0
        self._onceki_hata = 0.0
        self._onceki_zaman = time.time()


# ═══════════════════ PERFORMANS LOG ════════════════════════════════════

class PerformansLog:
    """
    Sistem performans metriklerini CSV dosyasına kaydeder.
    Her satır: zaman, fps, hedef_sayisi, kilitli_id, delta_x, delta_y,
               servo_pan, servo_tilt, algilama_ms, mod
    """

    def __init__(self, aktif: bool = True):
        self.aktif = aktif
        self._dosya = None
        self._writer = None
        self._baslangic = time.time()
        if aktif:
            self._dosya_olustur()

    def _dosya_olustur(self):
        zaman = time.strftime("%Y%m%d_%H%M%S")
        # Script dizinini temel alarak runtime/captures yolunu oluştur
        script_dir = Path(__file__).parent.absolute()
        log_dir = script_dir / "runtime" / "captures"
        
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            dosya_adi = log_dir / f"performans_{zaman}.csv"
            
            self._dosya = open(dosya_adi, "w", newline="", encoding="utf-8")
            self._writer = csv.writer(self._dosya)
            self._writer.writerow([
                "zaman_ms", "fps", "hedef_sayisi", "tehdit_sayisi",
                "kilitli_id", "delta_x", "delta_y",
                "servo_pan", "servo_tilt", "algilama_modu",
                "ates_hazir", "oncelik_puani"
            ])
            print(f"[LOG] Performans dosyası: {dosya_adi}")
        except Exception as e:
            print(f"[LOG HATA] Dosya oluşturulamadı: {e}")
            self.aktif = False

    def kaydet(self, fps, hedef_sayisi, tehdit_sayisi, kilitli_id,
               delta_x, delta_y, servo_pan, servo_tilt,
               algilama_modu, ates_hazir, oncelik_puani):
        if not self.aktif or not self._writer:
            return
        try:
            zaman_ms = int((time.time() - self._baslangic) * 1000)
            self._writer.writerow([
                zaman_ms, f"{fps:.0f}", hedef_sayisi, tehdit_sayisi,
                kilitli_id or "", f"{delta_x:.1f}", f"{delta_y:.1f}",
                f"{servo_pan:.2f}", f"{servo_tilt:.2f}",
                algilama_modu, ates_hazir, f"{oncelik_puani:.2f}"
            ])
        except Exception:
            pass  # Log hatası sistemi durdurmamalı

    def kapat(self):
        if self._dosya:
            try:
                self._dosya.close()
            except Exception:
                pass


# ═══════════════════════ HEDEF TAKİP MOTORU ════════════════════════════

class HedefTakipMotoru:
    """
    Gelişmiş hedef takip sistemi.
    • Kalman filtresi ile düzgün takip
    • EMA (Exponential Moving Average) düzleştirme
    • Hız vektörü hesaplama (deque ile son N konum)
    • Kayıp hedef kurtarma (Kalman ile tahmin)
    • Hedef önceliklendirme (mesafe + hareket + güven + merkez yakınlığı)
    """

    def __init__(self, hsv_ayar: HSVAyarlari):
        self.hedefler: List[Hedef] = []
        self._id = 0
        self.maks_kayip = 15  # Kalman ile daha uzun süre takip edebiliriz
        self.esleme_mesafe = 100
        self.esleme_mesafe_uzak = 150  # Uzak nesneler için daha göniş
        self._hsv = hsv_ayar
        # Per-hedef Kalman filtreleri
        self._kalmanlar: dict = {}        # {hedef_id: KalmanTakip}
        self._konum_gecmisi: dict = {}    # {hedef_id: deque(maxlen=4)} — Ghost trail temizliği için azaltıldı
        self._ema_x: dict = {}            # {hedef_id: float}
        self._ema_y: dict = {}            # {hedef_id: float}
        self._lock_ozellikleri: dict = {} # {hedef_id: lock_strength} — Kilitleme stabilitesi
        self._uzak_nesneler: set = set()  # {hedef_id} — 3m+ uzak nesneler

    def guncelle(self, tespitler, azimut, gov, gen, yuk):
        """
        Hedef takibi güncelle. İlk çağrı sonrası, uzak nesneleri kontrol et
        ve gerekirse yeniden algıla.
        """
        eslenmis: set = set()

        for hedef in self.hedefler:
            en_yakin, en_d = -1, float("inf")

            # Kalman ile tahmin yap (kayıp hedef kurtarma)
            kalman = self._kalmanlar.get(hedef.id)
            if kalman and kalman.aktif:
                tx, ty, tvx, tvy = kalman.tahmin()
                hedef.tahmin_x = tx
                hedef.tahmin_y = ty
            else:
                hedef.tahmin_x = float(hedef.x)
                hedef.tahmin_y = float(hedef.y)

            for ti, t in enumerate(tespitler):
                if ti in eslenmis:
                    continue
                cx = t[0] + t[2] // 2
                cy = t[1] + t[3] // 2
                # Kalman tahminine göre mesafe (daha isabetli eşleme)
                ref_x = hedef.tahmin_x if kalman and kalman.aktif else hedef.x
                ref_y = hedef.tahmin_y if kalman and kalman.aktif else hedef.y
                d = math.hypot(cx - ref_x, cy - ref_y)
                # Uzak nesneler için daha geniş eşleme bantı
                esleme_dist = self.esleme_mesafe_uzak if hedef.id in self._uzak_nesneler else self.esleme_mesafe
                if d < en_d and d < esleme_dist:
                    en_d, en_yakin = d, ti

            if en_yakin >= 0:
                t = tespitler[en_yakin]
                raw_cx = t[0] + t[2] // 2
                raw_cy = t[1] + t[3] // 2

                # Kalman güncelle
                if hedef.id not in self._kalmanlar:
                    self._kalmanlar[hedef.id] = KalmanTakip()
                kf = self._kalmanlar[hedef.id]
                kx, ky, kvx, kvy = kf.guncelle(float(raw_cx), float(raw_cy))

                # EMA düzleştirme
                alpha = EMA_ALPHA
                if hedef.id in self._ema_x:
                    ema_x = alpha * kx + (1 - alpha) * self._ema_x[hedef.id]
                    ema_y = alpha * ky + (1 - alpha) * self._ema_y[hedef.id]
                else:
                    ema_x, ema_y = kx, ky
                self._ema_x[hedef.id] = ema_x
                self._ema_y[hedef.id] = ema_y

                # Konum geçmişi (hız hesaplama için) — Azaltıldı: 8→4 (ghost trail temizliği)
                if hedef.id not in self._konum_gecmisi:
                    self._konum_gecmisi[hedef.id] = deque(maxlen=4)
                self._konum_gecmisi[hedef.id].append((raw_cx, raw_cy, time.time()))
                # Kilitleme stabilitesi artır — Uzak nesneler için 2x hızlı
                if hedef.id not in self._lock_ozellikleri:
                    self._lock_ozellikleri[hedef.id] = 0.0
                mesafe_tahmin = self._mesafe(t[4])
                is_uzak = mesafe_tahmin >= self._hsv.mesafe_esik_uzak
                if is_uzak:
                    self._uzak_nesneler.add(hedef.id)
                    lock_boost = 0.55  # MAKSIMUM hızlı (4x — ultra agresif uzak kilitleme, ~2 frame)
                else:
                    self._uzak_nesneler.discard(hedef.id)
                    lock_boost = 0.15  # Normal hız
                self._lock_ozellikleri[hedef.id] = min(1.0, self._lock_ozellikleri[hedef.id] + lock_boost)

                # Hız hesapla (son 3+ konum varsa)
                gecmis = self._konum_gecmisi[hedef.id]
                if len(gecmis) >= 3:
                    x0, y0, t0 = gecmis[0]
                    x1, y1, t1 = gecmis[-1]
                    dt = t1 - t0
                    if dt > 0:
                        hedef.hiz_x = (x1 - x0) / dt
                        hedef.hiz_y = (y1 - y0) / dt
                else:
                    hedef.hiz_x = kvx * 30  # Kalman hızını piksel/saniye'ye çevir
                    hedef.hiz_y = kvy * 30

                # Hedef bilgilerini güncelle
                hedef.x         = int(ema_x)
                hedef.y         = int(ema_y)
                hedef.filtered_x = ema_x
                hedef.filtered_y = ema_y
                hedef.genislik  = t[2]
                hedef.yukseklik = t[3]
                hedef.alan      = t[4]
                hedef.kayip_kare = 0
                # Hibrit algılama bilgileri
                renk = t[7] if len(t) > 7 else "kirmizi"
                hedef.renk_sinif = renk
                hedef.dost = renk in ("mavi", "yesil")
                hedef.tehdit = (renk == "kirmizi")
                hedef.sinif = t[5] if len(t) > 5 else ""
                hedef.guven = t[6] if len(t) > 6 else 0.0
                hedef.kaynak = t[8] if len(t) > 8 else "hsv"
                hedef.kilit_tipi = t[9] if len(t) > 9 else ""
                hedef.aci = self._px_aci(hedef.x, azimut, gov, gen)
                hedef.yukselti_aci = self._px_yukselti(hedef.y, yuk)
                # ── Hızlı Hareket Tahmini (Frame Exit Prevention) ──
                h_norm = math.hypot(hedef.hiz_x, hedef.hiz_y)
                if h_norm > 80:  # Hızlı hareket eşiği (piksel/saniye)
                    # Velocity vektörünü açılara çevir (1 saniye ileri tahmin)
                    next_x = hedef.x + hedef.hiz_x / 30.0
                    next_y = hedef.y + hedef.hiz_y / 30.0
                    hedef.tahmin_aci = self._px_aci(int(next_x), azimut, gov, gen)
                    hedef.tahmin_yuk = self._px_yukselti(int(next_y), yuk)
                hedef.mesafe_tahmini = self._mesafe(t[4])
                eslenmis.add(en_yakin)
            else:
                hedef.kayip_kare += 1
                # ── Kayıp Hedef Kurtarma: Kalman tahmini ile konum güncelle ──
                if kalman and kalman.aktif and hedef.kayip_kare <= 8:
                    tx, ty, _, _ = kalman.tahmin()
                    hedef.tahmin_x = tx
                    hedef.tahmin_y = ty
                    # İlk birkaç karede tahmini konumu kullan
                    if hedef.kayip_kare <= 4:
                        hedef.x = int(tx)
                        hedef.y = int(ty)

        # Kayıp hedefleri temizle + ilişkili verileri sil
        kalan = []
        for h in self.hedefler:
            if h.kayip_kare < self.maks_kayip:
                kalan.append(h)
            else:
                # Temizle
                self._kalmanlar.pop(h.id, None)
                self._konum_gecmisi.pop(h.id, None)
                self._ema_x.pop(h.id, None)
                self._ema_y.pop(h.id, None)
                self._lock_ozellikleri.pop(h.id, None)  # Kilitleme özellikleri temizle
        self.hedefler = kalan

        # Yeni hedefler oluştur
        for ti, t in enumerate(tespitler):
            if ti in eslenmis:
                continue
            self._id += 1
            cx, cy = t[0] + t[2] // 2, t[1] + t[3] // 2
            renk = t[7] if len(t) > 7 else "kirmizi"

            # Yeni hedef için Kalman başlat
            kf = KalmanTakip()
            kf.baslat(float(cx), float(cy))
            self._kalmanlar[self._id] = kf
            self._konum_gecmisi[self._id] = deque(maxlen=4)  # Azaltılmış: hızlı nesneler için
            self._konum_gecmisi[self._id].append((cx, cy, time.time()))
            self._ema_x[self._id] = float(cx)
            self._ema_y[self._id] = float(cy)
            self._lock_ozellikleri[self._id] = 0.0  # Yeni hedef, kilitleme başçık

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
                kilit_tipi=t[9] if len(t) > 9 else "",
                filtered_x=float(cx),
                filtered_y=float(cy),
            )
            self.hedefler.append(yeni)

        # ── Hedef Önceliklendirme ──
        self._oncelik_hesapla(gen, yuk)

    def _oncelik_hesapla(self, gen: int, yuk: int):
        """
        Her tehdit hedefine öncelik puanı ata (Uzak Menzil + Sınıf Önceliği).
        """
        for h_obj in self.hedefler:
            if not h_obj.tehdit or h_obj.vuruldu:
                h_obj.oncelik_puani = 0.0
                continue

            # 1. MESAFE PUANI (Uzaklık arttıkça puan artar - Yarışma Modu)
            dist_puan = min(1.0, h_obj.mesafe_tahmini / 600.0) * 100
            
            # 2. SINIF PUANI
            s = h_obj.sinif.lower()
            cls_puan = 0
            if "fuz" in s or "missile" in s: cls_puan = 100
            elif "f16" in s or "jet" in s: cls_puan = 80
            elif "iha" in s: cls_puan = 60
            
            # 3. KİLİT TİPİ (Balon varsa ek puan)
            lock_puan = 50 if "BALON" in h_obj.kilit_tipi else 0
            
            # 4. STABİLİTE
            stabilite_puan = max(0, 1.0 - h_obj.kayip_kare / self.maks_kayip) * 20
            
            h_obj.oncelik_puani = dist_puan + cls_puan + lock_puan + stabilite_puan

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

    @property
    def uzak_nesneler_var(self) -> bool:
        """3m+ uzak nesnelerin takip edilip edilmediğini döner."""
        return len(self._uzak_nesneler) > 0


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
        self._ates_hazir = False  # Ateş doğrulama durumu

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

            # Animasyonlu köşe kilidi — Lock Strength Göz Önüne Alan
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

            # Kilitli hedef: altın sarısı çerçeve (Balon bulunduysa Yeşil)
            cizim_renk = renk
            if kilitli:
                if "BALON" in hedef.kilit_tipi:
                    cizim_renk = COL_GREEN
                else:
                    cizim_renk = COL_AMBER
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

            # ── Öncelik puanı göster (tehdit hedeflerde) ──
            if hedef.tehdit and hedef.oncelik_puani > 0:
                p.setPen(QPen(COL_AMBER, 1))
                p.drawText(sag + 4, ust + 10,
                           f"P:{hedef.oncelik_puani:.2f}")

            # ── Hız Vektörü Oku ──
            if self.kamera_modu and (abs(hedef.hiz_x) > 5 or abs(hedef.hiz_y) > 5):
                kw = self._kare.width() if self._kare else 1280
                kh2 = self._kare.height() if self._kare else 720
                # Hız vektörünü ekran koordinatına çevir
                vx_px = hedef.hiz_x * 0.15 * w / max(kw, 1)
                vy_px = hedef.hiz_y * 0.15 * h / max(kh2, 1)
                # Maksimum uzunluk sınırla
                v_len = math.hypot(vx_px, vy_px)
                if v_len > 60:
                    vx_px *= 60 / v_len
                    vy_px *= 60 / v_len
                p.setPen(QPen(COL_GREEN, 2))
                ok_x = bx + vx_px
                ok_y = by + vy_px
                p.drawLine(QPointF(bx, by), QPointF(ok_x, ok_y))
                # Ok ucu
                if v_len > 8:
                    aci_r = math.atan2(vy_px, vx_px)
                    ok_boy = 8
                    for yp in [0.5, -0.5]:
                        px = ok_x - ok_boy * math.cos(aci_r + yp)
                        py = ok_y - ok_boy * math.sin(aci_r + yp)
                        p.drawLine(QPointF(ok_x, ok_y), QPointF(px, py))

            # ── Kalman Tahmin Çemberi (kayıp kare sırasında) ──
            if hedef.kayip_kare > 0 and (hedef.tahmin_x > 0 or hedef.tahmin_y > 0):
                if self.kamera_modu and self._kare:
                    kw = self._kare.width()
                    kh2 = self._kare.height()
                    thx = int(hedef.tahmin_x * w / max(kw, 1))
                    thy = int(hedef.tahmin_y * h / max(kh2, 1))
                else:
                    thx, thy = bx, by
                p.setPen(QPen(QColor(255, 255, 0, 120), 1.5, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                tahmin_r = 15 + hedef.kayip_kare * 3
                p.drawEllipse(QPointF(thx, thy), tahmin_r, tahmin_r)
                p.setFont(_FONT_MONO_7)
                p.setPen(QPen(QColor(255, 255, 0, 150), 1))
                p.drawText(thx + tahmin_r + 2, thy - 4, "TAHMİN")

        # ── Ateş Hazır Göstergesi (ekran ortasında) ──
        if self._ates_hazir:
            p.setPen(QPen(COL_GREEN, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            cx, cy = w // 2, h // 2
            p.drawEllipse(QPointF(cx, cy), 35, 35)
            p.setFont(_FONT_MONO_10B)
            p.setPen(QPen(COL_GREEN, 1))
            p.drawText(cx - 45, cy + 55, "ATEŞ HAZIR")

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
        self._ates_hazir = False
        self.setFixedHeight(280)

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

        # En yüksek öncelikli hedefin puanı
        en_oncelikli = None
        for h in self._hedefler:
            if h.tehdit and not h.vuruldu:
                if en_oncelikli is None or h.oncelik_puani > en_oncelikli.oncelik_puani:
                    en_oncelikli = h
        oncelik_str = f"{en_oncelikli.oncelik_puani:.2f}" if en_oncelikli else "—"

        ates_str = "✓ HAZIR" if self._ates_hazir else "✗ BEKLE"
        ates_renk = COL_GREEN if self._ates_hazir else COL_RED

        rows = [
            ("TAKİP",         f"{toplam} NESNE",        COL_CYAN),
            ("GÖV İÇİ",      f"{gi}",                  COL_CYAN),
            ("TEHDİT",        f"{ts}",                  COL_RED if ts else COL_GREEN),
            ("DOST",          f"{ds}",                   COL_BLUE if ds else COL_CYAN),
            ("GÖV THD",       f"{gt}",                  COL_RED if gt else COL_GREEN),
            ("İMHA",          f"{self.imha_sayisi}",    COL_GREEN),
            ("SERVO PAN",     f"{self.servo_pan:.1f}°", COL_AMBER),
            ("SERVO TİLT",    f"{self.servo_tilt:.1f}°",COL_AMBER),
            ("ÖNCELİK",      oncelik_str,              COL_AMBER),
            ("ATEŞ",          ates_str,                 ates_renk),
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

        # Varsayılan Ayarlara Sıfırla Butonu
        sifirla_btn = QPushButton("⟲ VARSAYILAN AYARLARA SIFIRLA")
        sifirla_btn.setStyleSheet("QPushButton { background-color: #FF6666; color: white; font-weight: bold; padding: 8px; border-radius: 4px; } QPushButton:hover { background-color: #FF4444; }")
        sifirla_btn.clicked.connect(self._varsayilan_ayarlara_sifirla)
        ana.addWidget(sifirla_btn)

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

    def _varsayilan_ayarlara_sifirla(self):
        """Tüm HSV ayarlarını varsayılan değerlere sıfırla."""
        # Varsayılan değerleri ayarla
        self.ayarlar.h1_min = 0
        self.ayarlar.h1_max = 30
        self.ayarlar.s1_min = 155
        self.ayarlar.s1_max = 255
        self.ayarlar.v1_min = 160
        self.ayarlar.v1_max = 255

        self.ayarlar.h2_min = 111
        self.ayarlar.h2_max = 180
        self.ayarlar.s2_min = 110
        self.ayarlar.s2_max = 255
        self.ayarlar.v2_min = 140
        self.ayarlar.v2_max = 255

        self.ayarlar.cekirdek_boyut = 5
        self.ayarlar.min_alan = 800

        # Slider'ları güncelle
        self._sliderlar["H1 Min"].setValue(self.ayarlar.h1_min)
        self._sliderlar["H1 Max"].setValue(self.ayarlar.h1_max)
        self._sliderlar["S1 Min"].setValue(self.ayarlar.s1_min)
        self._sliderlar["S1 Max"].setValue(self.ayarlar.s1_max)
        self._sliderlar["V1 Min"].setValue(self.ayarlar.v1_min)
        self._sliderlar["V1 Max"].setValue(self.ayarlar.v1_max)

        self._sliderlar["H2 Min"].setValue(self.ayarlar.h2_min)
        self._sliderlar["H2 Max"].setValue(self.ayarlar.h2_max)
        self._sliderlar["S2 Min"].setValue(self.ayarlar.s2_min)
        self._sliderlar["S2 Max"].setValue(self.ayarlar.s2_max)
        self._sliderlar["V2 Min"].setValue(self.ayarlar.v2_min)
        self._sliderlar["V2 Max"].setValue(self.ayarlar.v2_max)

        self._sliderlar["Çekirdek"].setValue(self.ayarlar.cekirdek_boyut)
        self._sliderlar["Min Alan"].setValue(self.ayarlar.min_alan)

        # Cache'i güncelle
        self.ayarlar.invalidate()
            

class KameraWorker(QThread):
    """
    Kamera okuma ve görüntü işleme işlemlerini ana arayüzden (GUI) 
    bağımsız bir thread üzerinde yürüten sınıf. 
    Bu sayede FPS maksimize edilir ve arayüz kasmaz.
    """
    yeni_kare_hazir = pyqtSignal(QImage, list, int, int) # qimg, tespitler, gen, yuk

    def __init__(self, idx, algilayici, aynala=True, takip=None):
        super().__init__()
        self.idx = idx
        self.algilayici = algilayici
        self.takip = takip  # Takip motoruna erişim (uzak nesneler kontrolü için)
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

            # Görüntü işleme (ağır kısım) — Uzak nesneler kontrol et
            uzak_mod = self.takip.uzak_nesneler_var if self.takip else False
            tespitler = self.algilayici.algila(kare, uzak_nesneler=uzak_mod)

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
        
        # Ekran boyutunu otomatik algıla ve pencereyi uyarla
        from PyQt6.QtGui import QScreen
        from PyQt6.QtWidgets import QApplication
        screen = QApplication.primaryScreen().geometry()
        optimal_width = int(screen.width() * 0.95)
        optimal_height = int(screen.height() * 0.95)
        self.resize(optimal_width, optimal_height)
        
        # İkon Ayarı (logo.png dosyası varsa otomatik yüklenir)
        ikon_yolu = os.path.join(os.path.dirname(__file__), "logo.png")
        if os.path.exists(ikon_yolu):
            self.setWindowIcon(QIcon(ikon_yolu))
            print("Pencere ikonu yüklendi.")

        # Motorlar
        self.hsv_ayar   = HSVAyarlari()
        self.renk_dogrulayici = RenkDogrulayici(self.hsv_ayar)
        self.yolo_algilayici = CokluYoloManager(
            model_klasoru="weights",
            guven_esik=0.5,
        )
        self.algilama_modu = AlgilamaModu.HIBRIT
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
        
        # ── Mevcut kameraları tespit et ──
        self._available_cameras = self._detect_available_cameras(max_cameras=5)
        print(f"[SİSTEM] Kullanılabilir kameralar: {self._available_cameras}")

        # Kamera Worker (Thread yapısı)
        self.kamera_worker: Optional[KameraWorker] = None
        if self._available_cameras:
            self._kamera_ac(0)  # İlk mevcut kamerayı aç
        else:
            print("[UYARI] Hiçbir kamera tespit edilmedi — simulasyon moduna geçiliyor")
            self.kamera_modu = False

        # Serial port attributes (Separate X and Y axis arduinos)
        self.serial_port_x: Optional[serial.Serial] = None
        self.serial_port_y: Optional[serial.Serial] = None
        self.serial_port_name_x: str = ""
        self.serial_port_name_y: str = ""
        self.serial_baud_rate: int = 9600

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

        # ── PID Kontrolcüler (pan ve tilt eksenleri için ayrı) ──
        self.pid_pan  = PIDKontrolcu(kp=PID_KP, ki=PID_KI, kd=PID_KD,
                                     clamp=(-30.0, 30.0))
        self.pid_tilt = PIDKontrolcu(kp=PID_KP, ki=PID_KI, kd=PID_KD,
                                     clamp=(-20.0, 20.0))
        self._onceki_kilitli_id: Optional[int] = None  # Hedef değişince PID sıfırla

        # ── Ateş Doğrulama ──
        self._ates_hazir = False
        self._merkez_giris_zamani: Optional[float] = None

        # ── Performans Log ──
        self.perf_log = PerformansLog(aktif=True)

        # Seri port gönderim hız sınırı (max 20Hz ~ 50ms aralık)
        self._son_seri_gonderim = 0.0
        self._SERI_MIN_ARALIK = 0.05  # 50ms = 20Hz

        # Zamanlayıcı ~60 FPS
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._guncelle)
        self._zamanlayici.start(16)

    # ── Kamera ──
    @staticmethod
    def _detect_available_cameras(max_cameras=5):
        """
        Mevcut kameraları tespit et (0 ile max_cameras-1 arasında).
        Windows'ta DSHOW backend'ini dener, başarısız olursa default backend'i kullanır.
        """
        connected_cameras = []
        for idx in range(max_cameras):
            try:
                cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
                if not cap.isOpened():
                    # DSHOW olmadan dene
                    cap = cv2.VideoCapture(idx)
                
                if cap.isOpened():
                    # Kamera açılabildi — bazı temel özellikleri kontrol et
                    ret, frame = cap.read()
                    cap.release()
                    if ret:
                        connected_cameras.append(idx)
                        print(f"[KAMERA] Kamera {idx} tespit edildi — {frame.shape}")
                else:
                    cap.release()
            except Exception as e:
                print(f"[KAMERA TARAMA] Kamera {idx} kontrol hatası: {e}")
                
        return connected_cameras

    def _kamera_ac(self, idx: int):
        # Önceki worker'ı temizle
        if self.kamera_worker is not None:
            self.kamera_worker.stop()
            self.kamera_worker = None
        
        # Simülasyon modu (son seçenek)
        if idx >= len(self._available_cameras):
            self.kamera_modu = False
        else:
            # Gerçek kamera modu
            real_camera_idx = self._available_cameras[idx]
            self.kamera_worker = KameraWorker(real_camera_idx, self.algilayici, self.aynala, self.takip)
            self.kamera_worker.yeni_kare_hazir.connect(self._on_yeni_kare)
            self.kamera_worker.start()
            self.kamera_modu = True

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

        # Kamera seçimi (dinamik olarak mevcut kameraları listele)
        kam_yer = QHBoxLayout()
        kam_yer.addWidget(QLabel("Kamera:"))
        self.kamera_combo = QComboBox()
        
        # Mevcut kameraları listele
        kamera_labels = []
        for cam_idx in self._available_cameras:
            kamera_labels.append(f"Kamera {cam_idx}")
        
        # Simülasyon seçeneğini ekle
        kamera_labels.append("Simülasyon")
        
        self.kamera_combo.addItems(kamera_labels)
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
        if not yolo_hazir:
            self.yolo_durum_lbl = QLabel("⚠ EĞİTİM MODELİ (.pt) BULUNAMADI!")
            self.yolo_durum_lbl.setStyleSheet(
                "color: #FF0000; font-weight: bold; border: 1px solid #FF0000; "
                "padding: 4px; border-radius: 3px; background: rgba(255,0,0,0.1);")
        else:
            model_sayisi = len(self.yolo_algilayici.modeller)
            self.yolo_durum_lbl = QLabel(f"YOLO: {model_sayisi} MODEL AKTİF ✓")
            self.yolo_durum_lbl.setStyleSheet("color: #00FF66; font-weight: bold;")
        sag.addWidget(self.yolo_durum_lbl)

        # ── PID AYARLARI ──
        gb_pid = QGroupBox("◆ PID SERVO KONTROL")
        gb_pid.setStyleSheet("QGroupBox{color:#FFAA00;font-weight:bold;font-size:10px;}")
        pid_yer = QGridLayout(gb_pid)
        pid_yer.setSpacing(3)

        # Kp slider
        pid_yer.addWidget(QLabel("Kp"), 0, 0)
        self.pid_kp_slider = QSlider(Qt.Orientation.Horizontal)
        self.pid_kp_slider.setRange(1, 200)
        self.pid_kp_slider.setValue(int(PID_KP * 100))
        self.pid_kp_lbl = QLabel(f"{PID_KP:.2f}")
        self.pid_kp_lbl.setFixedWidth(35)
        self.pid_kp_slider.valueChanged.connect(self._pid_kp_degisti)
        pid_yer.addWidget(self.pid_kp_slider, 0, 1)
        pid_yer.addWidget(self.pid_kp_lbl, 0, 2)

        # Ki slider
        pid_yer.addWidget(QLabel("Ki"), 1, 0)
        self.pid_ki_slider = QSlider(Qt.Orientation.Horizontal)
        self.pid_ki_slider.setRange(0, 100)
        self.pid_ki_slider.setValue(int(PID_KI * 1000))
        self.pid_ki_lbl = QLabel(f"{PID_KI:.3f}")
        self.pid_ki_lbl.setFixedWidth(35)
        self.pid_ki_slider.valueChanged.connect(self._pid_ki_degisti)
        pid_yer.addWidget(self.pid_ki_slider, 1, 1)
        pid_yer.addWidget(self.pid_ki_lbl, 1, 2)

        # Kd slider
        pid_yer.addWidget(QLabel("Kd"), 2, 0)
        self.pid_kd_slider = QSlider(Qt.Orientation.Horizontal)
        self.pid_kd_slider.setRange(0, 100)
        self.pid_kd_slider.setValue(int(PID_KD * 100))
        self.pid_kd_lbl = QLabel(f"{PID_KD:.2f}")
        self.pid_kd_lbl.setFixedWidth(35)
        self.pid_kd_slider.valueChanged.connect(self._pid_kd_degisti)
        pid_yer.addWidget(self.pid_kd_slider, 2, 1)
        pid_yer.addWidget(self.pid_kd_lbl, 2, 2)

        sag.addWidget(gb_pid)

        # ── ATEŞ DOĞRULAMA DURUMU ──
        self.ates_durum_lbl = QLabel("🎯 ATEŞ: HAZIR DEĞİL")
        self.ates_durum_lbl.setStyleSheet(
            "color: #FF6666; font-weight: bold; font-size: 12px; "
            "padding: 4px; border: 1px solid rgba(255,0,0,0.3); border-radius: 3px;")
        sag.addWidget(self.ates_durum_lbl)

        # ── SERVO SINIR BİLGİSİ ──
        servo_info = QLabel(
            f"Servo: Pan {SERVO_PAN_MIN:.0f}°-{SERVO_PAN_MAX:.0f}° | "
            f"Tilt {SERVO_TILT_MIN:.0f}°-{SERVO_TILT_MAX:.0f}°")
        servo_info.setStyleSheet("color: #888; font-size: 9px;")
        sag.addWidget(servo_info)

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

        # Serial Port Control (Dual Arduino Support)
        gb_serial = QGroupBox("◆ SERİ PORT KONTROL (X & Y)")
        gb_serial.setObjectName("bolumBaslik")
        vbox_serial = QVBoxLayout(gb_serial)

        # X-Axis Port Selection
        serial_port_x_layout = QHBoxLayout()
        serial_port_x_layout.addWidget(QLabel("X-Port (Pan):"))
        self.serial_port_combo_x = QComboBox()
        self.serial_port_combo_x.addItems(self.get_available_serial_ports())
        self.serial_port_name_x = self.serial_port_combo_x.currentText()
        self.serial_port_combo_x.currentIndexChanged.connect(self._serial_port_selected_x)
        serial_port_x_layout.addWidget(self.serial_port_combo_x)
        vbox_serial.addLayout(serial_port_x_layout)

        # Y-Axis Port Selection
        serial_port_y_layout = QHBoxLayout()
        serial_port_y_layout.addWidget(QLabel("Y-Port (Tilt):"))
        self.serial_port_combo_y = QComboBox()
        self.serial_port_combo_y.addItems(self.get_available_serial_ports())
        self.serial_port_name_y = self.serial_port_combo_y.currentText()
        self.serial_port_combo_y.currentIndexChanged.connect(self._serial_port_selected_y)
        serial_port_y_layout.addWidget(self.serial_port_combo_y)
        vbox_serial.addLayout(serial_port_y_layout)

        # Baud Rate
        baud_rate_layout = QHBoxLayout()
        baud_rate_layout.addWidget(QLabel("Baud Rate:"))
        self.baud_rate_spinbox = QSpinBox()
        self.baud_rate_spinbox.setRange(9600, 115200)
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
        self.btn_serial_connect = QPushButton("🔌 BAĞLAN (HEPSİ)")
        self.btn_serial_connect.setObjectName("kontrolBtn")
        self.btn_serial_connect.pressed.connect(self._connect_serial)
        serial_btn_layout.addWidget(self.btn_serial_connect)

        self.btn_serial_disconnect = QPushButton("🚫 BAĞLANTIYI KES")
        self.btn_serial_disconnect.setObjectName("kontrolBtn")
        self.btn_serial_disconnect.pressed.connect(self._disconnect_serial)
        self.btn_serial_disconnect.setEnabled(False)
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
        """Modern BORAN C2 military-style tasarımı uyguła."""
        self.setStyleSheet("""
            /* ─── RENKLER ─── */
            QMainWindow, QWidget {
                background-color: #020508;
                color: #a0d8e8;
            }

            /* ─── YAZITIPLER ─── */
            QLabel {
                color: #a0d8e8;
                font-family: 'Share Tech Mono', Consolas, monospace;
                font-size: 10px;
            }

            QLabel#bolumBaslik {
                font-size: 9px;
                font-weight: bold;
                letter-spacing: 3px;
                color: #3a6070;
                padding: 2px 0;
                border-bottom: 1px solid rgba(0, 150, 180, 0.3);
                text-transform: uppercase;
            }

            QLabel#gosterge {
                font-size: 16px;
                font-weight: bold;
                letter-spacing: 2px;
                color: #00d4ff;
                text-shadow: 0 0 8px #00d4ff66;
            }

            /* ─── SLIDER ─── */
            QSlider::groove:horizontal {
                height: 4px;
                background: #0d3040;
                border: 1px solid rgba(0, 212, 255, 0.2);
                border-radius: 2px;
            }

            QSlider::handle:horizontal {
                background: #00d4ff;
                width: 12px;
                height: 12px;
                margin: -4px 0;
                border-radius: 6px;
                border: 2px solid #005a7a;
                box-shadow: 0 0 8px #00d4ff66;
            }

            QSlider::sub-page:horizontal {
                background: rgba(0, 212, 255, 0.2);
                border-radius: 2px;
            }

            /* ─── BUTONLAR ─── */
            QPushButton#kontrolBtn {
                background-color: #061218;
                color: #00d4ff;
                border: 1px solid #0a7a9a;
                border-radius: 3px;
                padding: 6px 10px;
                font-family: 'Share Tech Mono', monospace;
                font-size: 9px;
                font-weight: bold;
                letter-spacing: 1px;
                text-transform: uppercase;
            }

            QPushButton#kontrolBtn:hover {
                background-color: #0a2a3a;
                border-color: #00d4ff;
                box-shadow: 0 0 8px rgba(0, 212, 255, 0.4);
            }

            QPushButton#kontrolBtn:pressed {
                background-color: #00d4ff;
                color: #020508;
                box-shadow: inset 0 0 8px rgba(0, 212, 255, 0.2);
            }

            /* ─── ATEŞ BUTONU ─── */
            QPushButton#atesBtn {
                background-color: #1a0505;
                color: #ff2244;
                border: 2px solid #ff2244;
                border-radius: 3px;
                padding: 10px 14px;
                font-family: 'Orbitron', monospace;
                font-size: 13px;
                font-weight: 900;
                letter-spacing: 4px;
                text-transform: uppercase;
                box-shadow: 0 0 10px rgba(255, 34, 68, 0.3);
            }

            QPushButton#atesBtn:hover {
                background-color: #2a0a0a;
                border-color: #ff2244;
                box-shadow: 0 0 15px rgba(255, 34, 68, 0.6);
            }

            QPushButton#atesBtn:pressed {
                background-color: #ff2244;
                color: #020508;
                box-shadow: inset 0 0 10px rgba(255, 34, 68, 0.5);
            }

            QPushButton#atesBtn:disabled {
                background-color: #0a0a0a;
                color: #3a6070;
                border-color: #0d3040;
                box-shadow: none;
            }

            /* ─── CHECKBOX ─── */
            QCheckBox {
                color: #00d4ff;
                font-family: 'Share Tech Mono', monospace;
                font-size: 9px;
                spacing: 5px;
            }

            QCheckBox::indicator {
                width: 14px;
                height: 14px;
                border: 1px solid #0a7a9a;
                border-radius: 2px;
                background-color: #020508;
            }

            QCheckBox::indicator:hover {
                background-color: #0a1a1a;
                border: 1px solid #00d4ff;
            }

            QCheckBox::indicator:checked {
                background-color: #00d4ff;
                border: 1px solid #00d4ff;
                image: url(none);
            }

            /* ─── COMBOBOX ─── */
            QComboBox {
                background-color: #061218;
                color: #00d4ff;
                border: 1px solid #0a7a9a;
                border-radius: 3px;
                padding: 4px 8px;
                font-family: 'Share Tech Mono', monospace;
                font-size: 9px;
            }

            QComboBox::drop-down {
                border: none;
                width: 20px;
                background-color: transparent;
            }

            QComboBox QAbstractItemView {
                background-color: #061218;
                color: #00d4ff;
                border: 1px solid #0a7a9a;
                selection-background-color: #0a2a3a;
                selection-color: #00d4ff;
            }

            /* ─── GROUPBOX ─── */
            QGroupBox {
                border: 1px solid #0d3040;
                border-radius: 4px;
                margin-top: 10px;
                padding-top: 12px;
                padding-left: 8px;
                padding-right: 8px;
                padding-bottom: 8px;
                color: #00d4ff;
                font-weight: bold;
                font-size: 9px;
            }

            QGroupBox::title {
                subcontrol-origin: margin;
                left: 8px;
                padding: 0 4px;
                color: #00d4ff;
            }

            /* ─── DOCK WIDGET ─── */
            QDockWidget {
                color: #00d4ff;
                font-family: 'Share Tech Mono', monospace;
                font-weight: bold;
                background-color: #020508;
                border: 1px solid #0a7a9a;
            }

            QDockWidget::title {
                background-color: #061218;
                padding: 4px;
                border-bottom: 1px solid #0a7a9a;
            }

            /* ─── SCROLL AREA ─── */
            QScrollArea {
                border: none;
                background-color: #020508;
            }

            QScrollBar:vertical {
                background-color: #020508;
                width: 10px;
                border: none;
            }

            QScrollBar::handle:vertical {
                background-color: #0a7a9a;
                border-radius: 5px;
                min-height: 20px;
            }

            QScrollBar::handle:vertical:hover {
                background-color: #00d4ff;
                box-shadow: 0 0 6px rgba(0, 212, 255, 0.4);
            }

            QScrollBar:horizontal {
                background-color: #020508;
                height: 10px;
                border: none;
            }

            QScrollBar::handle:horizontal {
                background-color: #0a7a9a;
                border-radius: 5px;
                min-width: 20px;
            }

            /* ─── SPINBOX ─── */
            QSpinBox {
                background-color: #061218;
                color: #00d4ff;
                border: 1px solid #0a7a9a;
                border-radius: 3px;
                padding: 3px;
                font-family: 'Share Tech Mono', monospace;
            }

            QSpinBox::up-button, QSpinBox::down-button {
                background-color: #0a1a1a;
                border: 1px solid #0a7a9a;
            }

            /* ─── FRAME (PANEL) ─── */
            QFrame {
                background-color: #020508;
                border: none;
            }

            QFrame#panelFrame {
                background-color: #061218;
                border: 1px solid #0d3040;
                border-radius: 4px;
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

        # Seri port açıksa "ateş" komutu gönder (Her iki Arduino'ya da bildir)
        fire_cmd = b"F-1\n"
        if self.serial_port_x and self.serial_port_x.is_open:
            try:
                self.serial_port_x.write(fire_cmd)
                print("[X] Sent: F-1")
            except serial.SerialException: pass
        if self.serial_port_y and self.serial_port_y.is_open:
            try:
                self.serial_port_y.write(fire_cmd)
                print("[Y] Sent: F-1")
            except serial.SerialException: pass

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

    def _pid_kp_degisti(self, v):
        kp = v / 100.0
        self.pid_kp_lbl.setText(f"{kp:.2f}")
        self.pid_pan.kp = kp
        self.pid_tilt.kp = kp

    def _pid_ki_degisti(self, v):
        ki = v / 1000.0
        self.pid_ki_lbl.setText(f"{ki:.3f}")
        self.pid_pan.ki = ki
        self.pid_tilt.ki = ki

    def _pid_kd_degisti(self, v):
        kd = v / 100.0
        self.pid_kd_lbl.setText(f"{kd:.2f}")
        self.pid_pan.kd = kd
        self.pid_tilt.kd = kd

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
    def _serial_port_selected_x(self, index):
        self.serial_port_name_x = self.serial_port_combo_x.currentText()
        
    def _serial_port_selected_y(self, index):
        self.serial_port_name_y = self.serial_port_combo_y.currentText()

    def _baud_rate_changed(self, value):
        self.serial_baud_rate = value

    def _connect_serial(self):
        # Connect X Port
        if self.serial_port_name_x:
            try:
                self.serial_port_x = serial.Serial(
                    self.serial_port_name_x, self.serial_baud_rate, timeout=1)
                print(f"[X-EKSENİ] {self.serial_port_name_x} bağlandı.")
            except serial.SerialException as e:
                print(f"[HATA] X-Ekseni bağlanılamadı: {e}")

        # Connect Y Port
        if self.serial_port_name_y:
            try:
                self.serial_port_y = serial.Serial(
                    self.serial_port_name_y, self.serial_baud_rate, timeout=1)
                print(f"[Y-EKSENİ] {self.serial_port_name_y} bağlandı.")
            except serial.SerialException as e:
                print(f"[HATA] Y-Ekseni bağlanılamadı: {e}")

        if self.serial_port_x or self.serial_port_y:
            self.btn_serial_connect.setEnabled(False)
            self.btn_serial_disconnect.setEnabled(True)
            self.serial_port_combo_x.setEnabled(False)
            self.serial_port_combo_y.setEnabled(False)
            self.baud_rate_spinbox.setEnabled(False)

    def _disconnect_serial(self):
        if self.serial_port_x and self.serial_port_x.is_open:
            self.serial_port_x.close()
            self.serial_port_x = None
        if self.serial_port_y and self.serial_port_y.is_open:
            self.serial_port_y.close()
            self.serial_port_y = None
        
        print("Seri port bağlantıları kesildi.")
        self.btn_serial_connect.setEnabled(True)
        self.btn_serial_disconnect.setEnabled(False)
        self.serial_port_combo_x.setEnabled(True)
        self.serial_port_combo_y.setEnabled(True)
        self.baud_rate_spinbox.setEnabled(True)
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
            hedefler = self.takip.hedefler
        else:
            self.simulasyon.guncelle(dt)
            hedefler = self.simulasyon.hedefler
            
        # Vurulan hedeflerin animasyon sayacını düşür
        for h in hedefler:
            if h.vuruldu and h.yok_olma_sayaci > 0:
                h.yok_olma_sayaci -= 1
                
        # ── Hedef Seçimi: Öncelik puanına göre (en yüksek puan = en tehlikeli) ──
        oncelikli_hedef = None
        if hedefler:
            uygun_tehditler = [
                t for t in hedefler
                if t.tehdit and not t.vuruldu
                and abs(t.aci - self.azimut) <= self.gov / 2
            ]
            if uygun_tehditler:
                # Öncelik puanına göre seç (yüksek = daha tehlikeli)
                oncelikli_hedef = max(uygun_tehditler,
                                      key=lambda t: t.oncelik_puani)

        # ── PID ile hedef değiştiğinde sıfırla ──
        kilitli_id = oncelikli_hedef.id if oncelikli_hedef else None
        if kilitli_id != self._onceki_kilitli_id:
            self.pid_pan.sifirla()
            self.pid_tilt.sifirla()
            self._merkez_giris_zamani = None
            self._ates_hazir = False
            self._onceki_kilitli_id = kilitli_id

        # ── Delta hata hesapla + Frame Boundary Check ──
        delta_x, delta_y = 0.0, 0.0
        pid_out_x, pid_out_y = 0.0, 0.0
        frame_edge_risk = 0.0
        
        # Ekran boyutlarını belirle (Kamera modunda gerçek, simülasyonda varsayılan)
        frame_w = self.goruntu._kare.width() if (self.kamera_modu and self.goruntu._kare) else 1280
        frame_h = self.goruntu._kare.height() if (self.kamera_modu and self.goruntu._kare) else 720
        onleme_x, onleme_y = frame_w / 2.0, frame_h / 2.0

        if oncelikli_hedef:
            if self.kamera_modu:
                # Tahmini sistem gecikmesi (0.15 sn önleme / Lead Aiming)
                gecikme = 0.15
                onleme_x = oncelikli_hedef.x + (oncelikli_hedef.hiz_x * gecikme)
                onleme_y = oncelikli_hedef.y + (oncelikli_hedef.hiz_y * gecikme)
                
                delta_x = onleme_x - frame_w / 2.0
                delta_y = onleme_y - frame_h / 2.0
                oncelikli_hedef.delta_x = delta_x
                oncelikli_hedef.delta_y = delta_y

                # ── Frame Edge Risk Detection (Hızlı Nesneler) ──
                edge_threshold = frame_w * 0.15
                if abs(delta_x) > edge_threshold or abs(delta_y) > frame_h * 0.15:
                    h_norm = math.hypot(oncelikli_hedef.hiz_x, oncelikli_hedef.hiz_y)
                    if h_norm > 60:
                        frame_edge_risk = min(1.0, (abs(delta_x) / edge_threshold) ** 1.5)
            else:
                # Simülasyon modunda açısal farktan delta türet
                delta_x = (oncelikli_hedef.aci - self.azimut) * (frame_w / self.gov)
                delta_y = (oncelikli_hedef.yukselti_aci - 0.0) * (frame_h / 22.5) # Dikey FOV varsayılan 22.5
                onleme_x = (frame_w / 2.0) + delta_x
                onleme_y = (frame_h / 2.0) - delta_y

            # ── PID Kontrolcü çıkışı (kilitleme stabilitesi göz önüne alınarak) ──
            lock_strength = self.takip._lock_ozellikleri.get(oncelikli_hedef.id, 0.0)
            pid_out_x = self.pid_pan.hesapla(delta_x)
            pid_out_y = self.pid_tilt.hesapla(delta_y)
            
            if lock_strength > 0.6:
                self.pid_pan._integral *= 0.95
                self.pid_tilt._integral *= 0.95

        # ── Servo açı hesapla ──
        if oncelikli_hedef:
            # Önleme noktası üzerinden doğrudan hedef açısını belirle
            onleme_aci = self.takip._px_aci(onleme_x, self.azimut, self.gov, frame_w)
            onleme_yuk = self.takip._px_yukselti(onleme_y, frame_h)
            
            target_pan = onleme_aci
            target_tilt = onleme_yuk
        else:
            target_pan = self.azimut
            target_tilt = 0.0

        # ── Servo Smooth Motion: Lock Strength + Frame Edge Risk Göz Önüne Alan ──
        # Sınırları soft interpolation ile yaklaş (önce hard limit, sonra lerp)
        target_pan_clamped = max(SERVO_PAN_MIN, min(SERVO_PAN_MAX, target_pan))
        target_tilt_clamped = max(SERVO_TILT_MIN, min(SERVO_TILT_MAX, target_tilt))
        
        # Mevcut servo pozisyonundan hedef pozisyona smooth geçiş
        # Dinamik smooth ratio: kilitleme güçlü + frame edge riski varsa, daha agresif olsun
        if oncelikli_hedef:
            lock_strength = self.takip._lock_ozellikleri.get(oncelikli_hedef.id, 0.0)
            # Base ratio: 0.15 (normal), Strong lock: 0.28, Frame edge risk: 0.35
            dynamic_smooth = SERVO_SMOOTH_RATIO
            if lock_strength > 0.7:
                dynamic_smooth += 0.13  # Kilitli: daha agresif →  0.28
            if frame_edge_risk > 0.5:
                dynamic_smooth += 0.20  # Kenar riski: en agresif → 0.35
            dynamic_smooth = min(0.4, dynamic_smooth)  # Safety cap: maksimum 0.4
        else:
            dynamic_smooth = SERVO_SMOOTH_RATIO
        
        smooth_pan = self.durum.servo_pan + (target_pan_clamped - self.durum.servo_pan) * dynamic_smooth
        smooth_tilt = self.durum.servo_tilt + (target_tilt_clamped - self.durum.servo_tilt) * dynamic_smooth
        
        self.durum.servo_pan = smooth_pan
        self.durum.servo_tilt = smooth_tilt

        # ── Ateş Doğrulama Sistemi (Adaptif Bekleme Süresi) ──
        if oncelikli_hedef and self.kamera_modu:
            lock_strength = self.takip._lock_ozellikleri.get(oncelikli_hedef.id, 0.0)
            # Kilitleme güçlü ise, daha kısa bekleme süresi
            adaptive_bekleme = ATES_BEKLEME_SURESI * (1.0 - lock_strength * 0.4)  # 0.3s → min 0.18s (strong lock)
            
            merkezde = (abs(delta_x) <= ATES_OLU_BOLGE and
                        abs(delta_y) <= ATES_OLU_BOLGE)
            if merkezde:
                if self._merkez_giris_zamani is None:
                    self._merkez_giris_zamani = simdi
                bekleme = simdi - self._merkez_giris_zamani
                if bekleme >= adaptive_bekleme:
                    self._ates_hazir = True
                    oncelikli_hedef.merkez_suresi = bekleme
                else:
                    self._ates_hazir = False
                    oncelikli_hedef.merkez_suresi = bekleme
            else:
                self._merkez_giris_zamani = None
                self._ates_hazir = False
                oncelikli_hedef.merkez_suresi = 0.0
        else:
            self._ates_hazir = False

        # Ateş durumu UI güncelle
        if self._ates_hazir:
            self.ates_durum_lbl.setText("🎯 ATEŞ: HAZIR ✓✓✓")
            self.ates_durum_lbl.setStyleSheet(
                "color: #00FF66; font-weight: bold; font-size: 12px; "
                "padding: 4px; border: 2px solid rgba(0,255,0,0.6); "
                "border-radius: 3px; background: rgba(0,255,0,0.1);")
        elif oncelikli_hedef:
            self.ates_durum_lbl.setText("🎯 ATEŞ: HEDEFLENİYOR...")
            self.ates_durum_lbl.setStyleSheet(
                "color: #FFAA00; font-weight: bold; font-size: 12px; "
                "padding: 4px; border: 1px solid rgba(255,170,0,0.4); "
                "border-radius: 3px;")
        else:
            self.ates_durum_lbl.setText("🎯 ATEŞ: HEDEF YOK")
            self.ates_durum_lbl.setStyleSheet(
                "color: #FF6666; font-weight: bold; font-size: 12px; "
                "padding: 4px; border: 1px solid rgba(255,0,0,0.3); "
                "border-radius: 3px;")

        # ── Seri port gönderimi (Eksenler Düzeltildi: X=Pan, Y=Tilt) ──
        if simdi - self._son_seri_gonderim >= self._SERI_MIN_ARALIK:
            try:
                # X ÇİPİ (X-Axis Chip) -> x- (Pan/Yaw) Verisi Gönderimi
                if self.serial_port_x and self.serial_port_x.is_open:
                    cmd_x = f"x-{target_pan:.1f}\n"
                    self.serial_port_x.write(cmd_x.encode('utf-8'))
                    print(f"[X-PAN] Sent: {cmd_x.strip()}")

                # Y ÇİPİ (Y-Axis Chip) -> y- (Tilt/Pitch) Verisi Gönderimi
                if self.serial_port_y and self.serial_port_y.is_open:
                    cmd_y = f"y-{target_tilt:.1f}\n"
                    self.serial_port_y.write(cmd_y.encode('utf-8'))
                    print(f"[Y-TILT] Sent: {cmd_y.strip()}")
                
                self._son_seri_gonderim = simdi
            except serial.SerialException:
                # Herhangi bir hata durumunda bağlantıları kes
                self._disconnect_serial()

        # ── Performans Log ──
        self.perf_log.kaydet(
            fps=fps,
            hedef_sayisi=len(hedefler),
            tehdit_sayisi=sum(1 for h in hedefler if h.tehdit),
            kilitli_id=kilitli_id,
            delta_x=delta_x, delta_y=delta_y,
            servo_pan=target_pan, servo_tilt=target_tilt,
            algilama_modu=self.algilama_modu.value,
            ates_hazir=self._ates_hazir,
            oncelik_puani=oncelikli_hedef.oncelik_puani if oncelikli_hedef else 0.0,
        )

        # ── Widget güncelle ──
        self.goruntu.azimut     = self.durum.servo_pan
        self.goruntu.gov        = self.gov
        self.goruntu.kamera_modu = self.kamera_modu
        self.goruntu._fps_gercek = fps
        self.goruntu._ates_hazir = self._ates_hazir
        self.goruntu.hedefleri_ayarla(hedefler)
        
        self.radar.azimut = self.durum.servo_pan
        self.radar.gov    = self.gov
        self.radar.hedefleri_ayarla(hedefler)
        
        self.durum.azimut     = self.azimut
        self.durum.gov        = self.gov
        self.durum.kamera_modu = self.kamera_modu
        self.durum._ates_hazir = self._ates_hazir
        self.durum.hedefleri_ayarla(hedefler)
        
        self.goruntu.update()
        self.radar.update()
        self.durum.update()

    def closeEvent(self, event):
        # Performans logunu kapat
        if hasattr(self, 'perf_log'):
            self.perf_log.kapat()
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