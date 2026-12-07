"""
Hedef takip sistemi - Kalman filtresi, EMA ve PID kontrolcu.
"""
import math
import time
from collections import deque
from typing import Dict, List

import cv2
import numpy as np

from core.constants import EMA_ALPHA, PID_KD, PID_KI, PID_KP, REFERANS_GENISLIK
from core.models import Hedef
from detection.hsv_detector import HSVAyarlari


class KalmanTakip:
    """4-durumlu Kalman filtresi [x, y, vx, vy] - sabit hiz modeli."""

    def __init__(self, dt: float = 1.0 / 30.0):
        self.kf = cv2.KalmanFilter(4, 2)
        self.kf.transitionMatrix = np.array([
            [1, 0, dt, 0],
            [0, 1, 0, dt],
            [0, 0, 1, 0],
            [0, 0, 0, 1],
        ], dtype=np.float32)
        self.kf.measurementMatrix = np.array(
            [[1, 0, 0, 0], [0, 1, 0, 0]], dtype=np.float32)
        self.kf.processNoiseCov = np.eye(4, dtype=np.float32) * 0.008
        self.kf.measurementNoiseCov = np.eye(2, dtype=np.float32) * 0.15
        self.kf.errorCovPost = np.eye(4, dtype=np.float32)
        self._basladi = False

    def baslat(self, x, y):
        self.kf.statePost = np.array([[x], [y], [0], [0]], dtype=np.float32)
        self._basladi = True

    @property
    def aktif(self):
        return self._basladi

    def tahmin(self):
        if not self._basladi:
            return 0, 0, 0, 0
        s = self.kf.predict().flatten()
        return float(s[0]), float(s[1]), float(s[2]), float(s[3])

    def guncelle(self, x, y):
        if not self._basladi:
            self.baslat(x, y)
            return x, y, 0.0, 0.0
        self.kf.predict()
        s = self.kf.correct(np.array([[x], [y]], dtype=np.float32)).flatten()
        return float(s[0]), float(s[1]), float(s[2]), float(s[3])


class PIDKontrolcu:
    """
    Anti-windup, cikis sinirlamali ve turev-filtreli PID kontrolcu.

    Turev filtresi (D_FILTRE_ALPHA): ham turev terimi (hata-onceki_hata)/dt,
    yuksek kare hizinda (~60 Hz) piksel/algilama gurultusunu doğrudan
    yukselttigi icin ani, anlamsiz sicramalara (D-kick) yol aciyordu. Turev
    ussel hareketli ortalama ile yumusatilarak gurultuye tepki azaltilir,
    gercek hata degisimine tepki korunur.
    """

    D_FILTRE_ALPHA = 0.35  # 0=hic filtre yok (eski davranis), 1=turev tamamen donuk

    def __init__(self, kp=PID_KP, ki=PID_KI, kd=PID_KD,
                 clamp=(-45.0, 45.0)):
        self.kp = kp
        self.ki = ki
        self.kd = kd
        self.clamp_min, self.clamp_max = clamp
        self._integral = 0.0
        self._onceki_hata = 0.0
        self._onceki_zaman = time.time()
        self._d_filtreli = 0.0

    def hesapla(self, hata: float) -> float:
        simdi = time.time()
        dt = min(max(simdi - self._onceki_zaman, 1e-6), 0.05)
        self._onceki_zaman = simdi
        p = self.kp * hata
        self._integral = max(
            self.clamp_min / max(self.ki, 1e-6),
            min(self.clamp_max / max(self.ki, 1e-6),
                self._integral + hata * dt))
        i = self.ki * self._integral
        ham_d = (hata - self._onceki_hata) / dt
        self._d_filtreli += self.D_FILTRE_ALPHA * (ham_d - self._d_filtreli)
        d = self.kd * self._d_filtreli
        self._onceki_hata = hata
        return max(self.clamp_min, min(self.clamp_max, p + i + d))

    def sifirla(self):
        self._integral = 0.0
        self._onceki_hata = 0.0
        self._onceki_zaman = time.time()
        self._d_filtreli = 0.0


class HedefTakipMotoru:
    """
    Kalman + EMA + kayip hedef kurtarma + onceliklendirme.
    Hassas beyaz kilitte esleme kapisi daraltilir; kilit tek parlamayla disari suruklenmez.
    """

    def __init__(self, hsv_ayar: HSVAyarlari):
        self.hedefler: List[Hedef] = []
        self._id = 0
        self.maks_kayip = 6
        self.esleme_mesafe = 250
        self.esleme_mesafe_uzak = 300
        self._hsv = hsv_ayar
        self._kalmanlar: Dict[int, KalmanTakip] = {}
        self._konum_gecmisi: Dict[int, deque] = {}
        self._ema_x: Dict[int, float] = {}
        self._ema_y: Dict[int, float] = {}
        self._lock_ozellikleri: Dict[int, float] = {}
        self._uzak_nesneler: set = set()

    @staticmethod
    def _hassas_kilit(kilit_tipi: str) -> bool:
        return "BALON" in kilit_tipi or "BEYAZ" in kilit_tipi

    @staticmethod
    def _ek_alanlar(t):
        return {
            "yolo_x1": int(t[11]) if len(t) > 11 else 0,
            "yolo_y1": int(t[12]) if len(t) > 12 else 0,
            "yolo_x2": int(t[13]) if len(t) > 13 else 0,
            "yolo_y2": int(t[14]) if len(t) > 14 else 0,
            "hsv_box_x": int(t[15]) if len(t) > 15 else 0,
            "hsv_box_y": int(t[16]) if len(t) > 16 else 0,
            "hsv_box_w": int(t[17]) if len(t) > 17 else 0,
            "hsv_box_h": int(t[18]) if len(t) > 18 else 0,
        }

    def guncelle(self, tespitler, azimut, gov, gen, yuk, dikey_gov=45.0):
        eslenmis: set = set()
        olcek = max(gen, 1) / REFERANS_GENISLIK

        for hedef in self.hedefler:
            en_yakin, en_d = -1, float("inf")
            kalman = self._kalmanlar.get(hedef.id)
            if kalman and kalman.aktif:
                tx, ty, _, _ = kalman.tahmin()
                hedef.tahmin_x, hedef.tahmin_y = tx, ty
            else:
                hedef.tahmin_x = float(hedef.x)
                hedef.tahmin_y = float(hedef.y)

            for ti, t in enumerate(tespitler):
                if ti in eslenmis:
                    continue
                cx, cy = t[0] + t[2] // 2, t[1] + t[3] // 2
                t_kilit_tipi = t[9] if len(t) > 9 else ""
                ref_x = hedef.tahmin_x if (kalman and kalman.aktif) else hedef.x
                ref_y = hedef.tahmin_y if (kalman and kalman.aktif) else hedef.y
                d = math.hypot(cx - ref_x, cy - ref_y)
                esleme_dist = (
                    self.esleme_mesafe_uzak
                    if hedef.id in self._uzak_nesneler
                    else self.esleme_mesafe
                ) * olcek
                if self._hassas_kilit(hedef.kilit_tipi) or self._hassas_kilit(t_kilit_tipi):
                    lock_s = self._lock_ozellikleri.get(hedef.id, 0.0)
                    esleme_dist = min(esleme_dist, (150.0 - min(lock_s, 1.0) * 55.0) * olcek)
                if d < en_d and d < esleme_dist:
                    en_d, en_yakin = d, ti

            if en_yakin >= 0:
                t = tespitler[en_yakin]
                raw_cx, raw_cy = t[0] + t[2] // 2, t[1] + t[3] // 2
                if hedef.id not in self._kalmanlar:
                    self._kalmanlar[hedef.id] = KalmanTakip()
                kf = self._kalmanlar[hedef.id]
                kx, ky, kvx, kvy = kf.guncelle(float(raw_cx), float(raw_cy))

                renk = t[7] if len(t) > 7 else "beyaz"
                kilit_tipi = t[9] if len(t) > 9 else ("HASSAS (BEYAZ)" if renk == "beyaz" else "")
                kilit_kalitesi = float(t[10]) if len(t) > 10 else (1.0 if self._hassas_kilit(kilit_tipi) else 0.0)
                alpha = 0.72 if self._hassas_kilit(kilit_tipi) else EMA_ALPHA
                ema_x = alpha * kx + (1 - alpha) * self._ema_x.get(hedef.id, kx)
                ema_y = alpha * ky + (1 - alpha) * self._ema_y.get(hedef.id, ky)
                self._ema_x[hedef.id] = ema_x
                self._ema_y[hedef.id] = ema_y

                if hedef.id not in self._konum_gecmisi:
                    self._konum_gecmisi[hedef.id] = deque(maxlen=8)
                self._konum_gecmisi[hedef.id].append((raw_cx, raw_cy, time.time()))

                mes = self._mesafe(t[4], olcek)
                is_uzak = mes >= self._hsv.mesafe_esik_uzak
                if is_uzak:
                    self._uzak_nesneler.add(hedef.id)
                    boost = 0.8
                else:
                    self._uzak_nesneler.discard(hedef.id)
                    boost = 0.5
                if self._hassas_kilit(kilit_tipi):
                    boost = max(boost, 0.55 + 0.35 * max(0.0, min(kilit_kalitesi, 1.0)))
                self._lock_ozellikleri[hedef.id] = min(
                    1.0, self._lock_ozellikleri.get(hedef.id, 0.0) + boost)

                gecmis = self._konum_gecmisi[hedef.id]
                if len(gecmis) >= 3:
                    x0, y0, t0 = gecmis[0]
                    x1, y1, t1 = gecmis[-1]
                    dt = t1 - t0
                    if dt > 0:
                        hedef.hiz_x = (x1 - x0) / dt
                        hedef.hiz_y = (y1 - y0) / dt
                else:
                    hedef.hiz_x, hedef.hiz_y = kvx * 30, kvy * 30

                hedef.x = int(ema_x)
                hedef.y = int(ema_y)
                hedef.filtered_x, hedef.filtered_y = ema_x, ema_y
                hedef.genislik = t[2]
                hedef.yukseklik = t[3]
                hedef.alan = t[4]
                hedef.kayip_kare = 0
                hedef.renk_sinif = renk
                hedef.dost = renk in ("mavi", "yesil")
                hedef.tehdit = renk in ("kirmizi", "beyaz")
                hedef.sinif = t[5] if len(t) > 5 else ""
                hedef.guven = t[6] if len(t) > 6 else 0.0
                hedef.kaynak = t[8] if len(t) > 8 else "hsv"
                hedef.kilit_tipi = kilit_tipi
                hedef.kilit_kalitesi = kilit_kalitesi
                hedef.aci = self._px_aci(hedef.x, azimut, gov, gen)
                hedef.yukselti_aci = self._px_yukselti(hedef.y, yuk, dikey_gov)
                hedef.mesafe_tahmini = mes
                for ad, deger in self._ek_alanlar(t).items():
                    setattr(hedef, ad, deger)
                eslenmis.add(en_yakin)
            else:
                hedef.kayip_kare += 1
                if kalman and kalman.aktif and hedef.kayip_kare <= 4:
                    tx, ty, _, _ = kalman.tahmin()
                    hedef.tahmin_x, hedef.tahmin_y = tx, ty
                    hedef.x, hedef.y = int(tx), int(ty)

        kalan = []
        for h in self.hedefler:
            if h.kayip_kare < self.maks_kayip:
                kalan.append(h)
            else:
                for d in (self._kalmanlar, self._konum_gecmisi,
                          self._ema_x, self._ema_y, self._lock_ozellikleri):
                    d.pop(h.id, None)
                self._uzak_nesneler.discard(h.id)
        self.hedefler = kalan

        for ti, t in enumerate(tespitler):
            if ti in eslenmis:
                continue
            self._id += 1
            cx, cy = t[0] + t[2] // 2, t[1] + t[3] // 2
            renk = t[7] if len(t) > 7 else "beyaz"
            kilit_tipi = t[9] if len(t) > 9 else ("HASSAS (BEYAZ)" if renk == "beyaz" else "")
            kilit_kalitesi = float(t[10]) if len(t) > 10 else (1.0 if self._hassas_kilit(kilit_tipi) else 0.0)

            kf = KalmanTakip()
            kf.baslat(float(cx), float(cy))
            self._kalmanlar[self._id] = kf
            self._konum_gecmisi[self._id] = deque(maxlen=8)
            self._konum_gecmisi[self._id].append((cx, cy, time.time()))
            self._ema_x[self._id] = float(cx)
            self._ema_y[self._id] = float(cy)
            self._lock_ozellikleri[self._id] = (
                min(1.0, 0.45 + 0.45 * max(0.0, min(kilit_kalitesi, 1.0)))
                if self._hassas_kilit(kilit_tipi) else 0.0
            )

            self.hedefler.append(Hedef(
                id=self._id,
                x=cx,
                y=cy,
                genislik=t[2],
                yukseklik=t[3],
                alan=t[4],
                mesafe_tahmini=self._mesafe(t[4], olcek),
                aci=self._px_aci(cx, azimut, gov, gen),
                yukselti_aci=self._px_yukselti(cy, yuk, dikey_gov),
                tehdit=renk in ("kirmizi", "beyaz"),
                sinif=t[5] if len(t) > 5 else "",
                guven=t[6] if len(t) > 6 else 0.0,
                renk_sinif=renk,
                dost=renk in ("mavi", "yesil"),
                kaynak=t[8] if len(t) > 8 else "hsv",
                kilit_tipi=kilit_tipi,
                kilit_kalitesi=kilit_kalitesi,
                filtered_x=float(cx),
                filtered_y=float(cy),
                **self._ek_alanlar(t),
            ))

        self._oncelik_hesapla(gen, yuk)

    def _oncelik_hesapla(self, _gen, _yuk):
        for h in self.hedefler:
            if not h.tehdit or h.vuruldu:
                h.oncelik_puani = 0.0
                continue

            dist_p = (1.0 - min(1.0, h.mesafe_tahmini / 1000.0)) * 50
            s = h.sinif.lower()
            cls_p = 150 if ("missile" in s or "fuz" in s) else \
                    100 if ("f16" in s or "jet" in s) else \
                    80 if ("drone" in s or "iha" in s) else \
                    60 if ("uh60" in s or "uh" in s or "heli" in s) else 0
            lock_p = 70 if self._hassas_kilit(h.kilit_tipi) else 0
            if h.kaynak == "HSV+BALON-BEYAZ" and h.renk_sinif == "beyaz":
                lock_p = max(lock_p, 80)
            stab_p = max(0.0, 1.0 - h.kayip_kare / self.maks_kayip) * 30
            guv_p = h.guven * 40
            h.oncelik_puani = dist_p + cls_p + lock_p + stab_p + guv_p

    @staticmethod
    def _px_aci(px, azimut, gov, gen):
        ofset = (px - gen / 2.0) / max(gen / 2.0, 1)
        return azimut + ofset * (gov / 2.0)

    @staticmethod
    def _px_yukselti(py, yuk, dikey_gov=45.0):
        return ((yuk / 2.0 - py) / max(yuk / 2.0, 1)) * (dikey_gov / 2.0)

    def _mesafe(self, alan, olcek: float = 1.0):
        # Ayni fiziksel hedef 1.5x buyuk cozunurlukte 1.5^2 alan kaplar;
        # sqrt(alan) 1.5x buyudugu icin pay olcek ile carpilip mesafe sabit tutulur.
        return (self._hsv.mesafe_k * olcek) / math.sqrt(max(alan, 1))

    @property
    def uzak_nesneler_var(self):
        return len(self._uzak_nesneler) > 0
