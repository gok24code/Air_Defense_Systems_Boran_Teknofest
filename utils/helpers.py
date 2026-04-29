"""
Simülasyon motoru ve performans log yardımcı sınıfları.
"""
import csv
import math
import random
import time
from pathlib import Path
from typing import List

from core.constants import MIN_AZIMUT, MAX_AZIMUT
from core.models import Hedef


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
            if h.aci < MIN_AZIMUT:   h.aci, h.sim_yon = MIN_AZIMUT, 1.0
            elif h.aci > MAX_AZIMUT: h.aci, h.sim_yon = MAX_AZIMUT, -1.0
            h.yukselti_aci += math.sin(time.time() * 0.3 + h.id) * 0.04

    @staticmethod
    def goruyor_mu(h, azimut, gov):
        return abs(h.aci - azimut) <= gov / 2.0


class PerformansLog:
    """Sistem performans metriklerini CSV dosyasına kaydeder."""

    def __init__(self, aktif=True):
        self.aktif = aktif
        self._dosya = None
        self._writer = None
        self._baslangic = time.time()
        if aktif: self._dosya_olustur()

    def _dosya_olustur(self):
        zaman = time.strftime("%Y%m%d_%H%M%S")
        log_dir = Path(__file__).parent.parent / "runtime" / "captures"
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            dosya_adi = log_dir / f"performans_{zaman}.csv"
            self._dosya = open(dosya_adi, "w", newline="", encoding="utf-8")
            self._writer = csv.writer(self._dosya)
            self._writer.writerow([
                "zaman_ms", "fps", "hedef_sayisi", "tehdit_sayisi",
                "kilitli_id", "delta_x", "delta_y",
                "servo_pan", "servo_tilt", "algilama_modu",
                "ates_hazir", "ates_neden", "oncelik_puani",
                "yolo_ms", "hsv_ms", "algilama_ms",
                "hedef_yasi_s", "tespit_yasi_s",
                "pan_hiz_dps", "tilt_hiz_dps", "encoder_pan", "encoder_tilt"])
            print(f"[LOG] {dosya_adi}")
        except (OSError, IOError) as e:
            print(f"[LOG HATA] {e}"); self.aktif = False

    def kaydet(self, fps, hedef_sayisi, tehdit_sayisi, kilitli_id,
               delta_x, delta_y, servo_pan, servo_tilt,
               algilama_modu, ates_hazir, oncelik_puani,
               ates_neden="", yolo_ms=0.0, hsv_ms=0.0, algilama_ms=0.0,
               hedef_yasi_s=0.0, tespit_yasi_s=0.0,
               pan_hiz_dps=0.0, tilt_hiz_dps=0.0,
               encoder_pan="", encoder_tilt=""):
        if not self.aktif or not self._writer or not self._dosya or self._dosya.closed: return
        try:
            zaman_ms = int((time.time() - self._baslangic) * 1000)
            self._writer.writerow([
                zaman_ms, f"{fps:.0f}", hedef_sayisi, tehdit_sayisi,
                kilitli_id or "", f"{delta_x:.1f}", f"{delta_y:.1f}",
                f"{servo_pan:.2f}", f"{servo_tilt:.2f}",
                algilama_modu, ates_hazir, ates_neden, f"{oncelik_puani:.2f}",
                f"{yolo_ms:.2f}", f"{hsv_ms:.2f}", f"{algilama_ms:.2f}",
                f"{hedef_yasi_s:.3f}", f"{tespit_yasi_s:.3f}",
                f"{pan_hiz_dps:.2f}", f"{tilt_hiz_dps:.2f}",
                encoder_pan, encoder_tilt])
        except OSError:
            pass

    def kapat(self):
        if self._dosya:
            try: self._dosya.close()
            except OSError: pass
