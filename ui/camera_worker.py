"""
Kamera okuma ve görüntü işleme — ayrı QThread.
Ana arayüzü bloke etmeden 60 FPS hedefler.
"""
import sys
import time
from typing import Optional

import cv2

from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QImage

from detection.hybrid_detector import HibritAlgilayici
from tracking.tracker import HedefTakipMotoru


class KameraWorker(QThread):
    """
    Kamera okumasını ve görüntü işlemeyi ayrı thread'de çalıştırır.
    Sinyal: yeni_kare_hazir(QImage, list[tespit], genislik, yukseklik)
    """
    yeni_kare_hazir = pyqtSignal(QImage, list, int, int)

    def __init__(self, idx: int, algilayici: HibritAlgilayici,
                 aynala: bool = True,
                 takip: Optional[HedefTakipMotoru] = None):
        super().__init__()
        self.idx        = idx
        self.algilayici = algilayici
        self.takip      = takip
        self.aynala     = aynala
        self.running    = True

    def stop(self):
        self.running = False
        self.wait()

    def run(self):
        # Linux'ta CAP_DSHOW yok — platforma göre backend seç
        if sys.platform == "win32":
            cap = cv2.VideoCapture(self.idx, cv2.CAP_DSHOW)
        else:
            # Linux: detect() sonrası V4L2 buffer serbest bırakılması için bekle
            time.sleep(0.5)
            cap = cv2.VideoCapture(self.idx, cv2.CAP_V4L2)

        if not cap.isOpened():
            cap = cv2.VideoCapture(self.idx)
        if not cap.isOpened():
            print(f"[HATA] Kamera {self.idx} açılamadı!")
            return

        # Yüksek FPS ayarları
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH,  1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT,  720)
        cap.set(cv2.CAP_PROP_BUFFERSIZE,      1)
        cap.set(cv2.CAP_PROP_FPS,            60)
        try:
            backend = cap.getBackendName()
        except Exception:
            backend = "bilinmiyor"
        print(
            "[KAMERA] "
            f"idx={self.idx} backend={backend} "
            f"cozunurluk={cap.get(cv2.CAP_PROP_FRAME_WIDTH):.0f}x"
            f"{cap.get(cv2.CAP_PROP_FRAME_HEIGHT):.0f} "
            f"fps={cap.get(cv2.CAP_PROP_FPS):.0f} "
            f"exposure={cap.get(cv2.CAP_PROP_EXPOSURE):.2f} "
            f"brightness={cap.get(cv2.CAP_PROP_BRIGHTNESS):.2f} "
            f"contrast={cap.get(cv2.CAP_PROP_CONTRAST):.2f} "
            f"saturation={cap.get(cv2.CAP_PROP_SATURATION):.2f}",
            flush=True,
        )

        while self.running:
            ok, kare = cap.read()
            if not ok or kare is None:
                self.msleep(50); continue

            if self.aynala:
                kare = cv2.flip(kare, 1)

            uzak_mod = self.takip.uzak_nesneler_var if self.takip else False
            tespitler = self.algilayici.algila(kare, uzak_nesneler=uzak_mod)

            rgb = cv2.cvtColor(kare, cv2.COLOR_BGR2RGB)
            h, w, ch = rgb.shape
            qimg = QImage(rgb.data, w, h, ch*w,
                          QImage.Format.Format_RGB888).copy()
            self.yeni_kare_hazir.emit(qimg, tespitler, w, h)

        cap.release()
