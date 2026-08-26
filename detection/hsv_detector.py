"""
HSV tabanli beyaz hedef algilama.
"""
import math
from typing import List, Optional, Tuple

import cv2
import numpy as np


class HSVAyarlari:
    """Canli ayarlanabilir HSV esik degerleri."""

    def __init__(self):
        # Beyaz hedef: dusuk doygunluk, yuksek parlaklik.
        self.beyaz_h_min, self.beyaz_s_min, self.beyaz_v_min = 0, 0, 200
        self.beyaz_h_max, self.beyaz_s_max, self.beyaz_v_max = 180, 60, 255
        self.beyaz_adaptif_aktif = True
        self.beyaz_s_adaptif_max = 110
        self.beyaz_v_adaptif_min = 155
        self.beyaz_v_yuzdelik = 86

        # Dost renkleri.
        self.mavi_h_min, self.mavi_s_min, self.mavi_v_min = 100, 150, 80
        self.mavi_h_max, self.mavi_s_max, self.mavi_v_max = 130, 255, 255
        self.yesil_h_min, self.yesil_s_min, self.yesil_v_min = 35, 150, 80
        self.yesil_h_max, self.yesil_s_max, self.yesil_v_max = 85, 255, 255

        # Morfoloji ve filtreler.
        self.cekirdek_boyut = 5
        self.min_alan = 200
        self.min_alan_uzak = 150
        self.min_alan_yakin = 800
        self.min_alan_beyaz = 250
        self.mesafe_esik_uzak = 1.5
        self.mesafe_k = 15000.0
        self.nms_esik = 0.4
        self.min_dairesellik = 0.45
        self.min_dairesellik_beyaz = 0.30

        self._cache_gecerli = False
        self._beyaz_alt = np.zeros(3, dtype=np.uint8)
        self._beyaz_ust = np.zeros(3, dtype=np.uint8)
        self._mavi_alt = np.zeros(3, dtype=np.uint8)
        self._mavi_ust = np.zeros(3, dtype=np.uint8)
        self._yesil_alt = np.zeros(3, dtype=np.uint8)
        self._yesil_ust = np.zeros(3, dtype=np.uint8)

    def _cache_guncelle(self):
        a = self
        self._beyaz_alt = np.array([a.beyaz_h_min, a.beyaz_s_min, a.beyaz_v_min], dtype=np.uint8)
        self._beyaz_ust = np.array([a.beyaz_h_max, a.beyaz_s_max, a.beyaz_v_max], dtype=np.uint8)
        self._mavi_alt = np.array([a.mavi_h_min, a.mavi_s_min, a.mavi_v_min], dtype=np.uint8)
        self._mavi_ust = np.array([a.mavi_h_max, a.mavi_s_max, a.mavi_v_max], dtype=np.uint8)
        self._yesil_alt = np.array([a.yesil_h_min, a.yesil_s_min, a.yesil_v_min], dtype=np.uint8)
        self._yesil_ust = np.array([a.yesil_h_max, a.yesil_s_max, a.yesil_v_max], dtype=np.uint8)
        self._cache_gecerli = True

    def invalidate(self):
        self._cache_gecerli = False

    def beyaz_alt(self):
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._beyaz_alt

    def beyaz_ust(self):
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._beyaz_ust

    def mavi_alt(self):
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._mavi_alt

    def mavi_ust(self):
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._mavi_ust

    def yesil_alt(self):
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._yesil_alt

    def yesil_ust(self):
        if not self._cache_gecerli:
            self._cache_guncelle()
        return self._yesil_ust


class BeyazAlgilayici:
    """OpenCV HSV renk uzayinda beyaz hedef algilama."""

    def __init__(self, ayarlar: HSVAyarlari):
        self.ayarlar = ayarlar
        self.son_maske: Optional[np.ndarray] = None
        self.son_edges: Optional[np.ndarray] = None
        self.son_konturlar: Optional[np.ndarray] = None
        self.debug_aktif = False

    @staticmethod
    def _nms(kutular, esik=0.4):
        if not kutular:
            return []
        kutular = sorted(kutular, key=lambda k: k[4], reverse=True)
        secilen = []
        while kutular:
            en_iyi = kutular.pop(0)
            bx1, by1, bw1, bh1 = en_iyi[:4]
            kalan = []
            for kutu in kutular:
                bx2, by2, bw2, bh2 = kutu[:4]
                x_sol = max(bx1, bx2)
                y_ust = max(by1, by2)
                x_sag = min(bx1 + bw1, bx2 + bw2)
                y_alt = min(by1 + bh1, by2 + bh2)
                kesisim = max(0, x_sag - x_sol) * max(0, y_alt - y_ust)
                birlesim = bw1 * bh1 + bw2 * bh2 - kesisim
                if kesisim / max(birlesim, 1) < esik:
                    kalan.append(kutu)
            kutular = kalan
            secilen.append(en_iyi)
        return secilen

    def _beyaz_maske(self, kare: np.ndarray, adaptif: bool = False):
        bulanik = cv2.GaussianBlur(kare, (5, 5), 0)
        hsv = cv2.cvtColor(bulanik, cv2.COLOR_BGR2HSV)
        maske = cv2.inRange(hsv, self.ayarlar.beyaz_alt(), self.ayarlar.beyaz_ust())

        if not adaptif or not self.ayarlar.beyaz_adaptif_aktif:
            return maske

        _, s, v = cv2.split(hsv)
        v_thr = int(np.percentile(v, self.ayarlar.beyaz_v_yuzdelik))
        v_thr = max(self.ayarlar.beyaz_v_adaptif_min, min(245, v_thr))
        s_thr = int(np.percentile(s, 55)) + 20
        s_thr = max(self.ayarlar.beyaz_s_max, min(self.ayarlar.beyaz_s_adaptif_max, s_thr))

        adaptif_maske = ((v >= v_thr) & (s <= s_thr)).astype(np.uint8) * 255

        lab = cv2.cvtColor(bulanik, cv2.COLOR_BGR2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        l_thr = max(160, min(245, int(np.percentile(l_ch, 88))))
        neutral = (
            (np.abs(a_ch.astype(np.int16) - 128) <= 24) &
            (np.abs(b_ch.astype(np.int16) - 128) <= 34)
        )
        lab_maske = ((l_ch >= l_thr) & neutral).astype(np.uint8) * 255

        return cv2.bitwise_or(maske, cv2.bitwise_or(adaptif_maske, lab_maske))

    def algila(self, kare: np.ndarray, uzak_nesneler=False):
        kb = self.ayarlar.cekirdek_boyut
        if kb % 2 == 0:
            kb += 1
        cekirdek = np.ones((kb, kb), np.uint8)
        maske = self._beyaz_maske(kare)
        min_alan = self.ayarlar.min_alan_uzak if uzak_nesneler else self.ayarlar.min_alan

        if not uzak_nesneler:
            maske = cv2.morphologyEx(maske, cv2.MORPH_OPEN, cekirdek, iterations=2)
            maske = cv2.morphologyEx(maske, cv2.MORPH_CLOSE, cekirdek, iterations=3)
            maske = cv2.dilate(maske, cekirdek, iterations=1)
        else:
            kucuk_k = np.ones((5, 5), np.uint8)
            maske = cv2.morphologyEx(maske, cv2.MORPH_CLOSE, kucuk_k, iterations=2)

        self.son_maske = maske
        konturlar, _ = cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if self.debug_aktif:
            self.son_edges = cv2.Canny(maske, 50, 150)
            self.son_konturlar = np.zeros_like(kare)
            cv2.drawContours(self.son_konturlar, konturlar, -1, (0, 255, 0), 2)
        else:
            self.son_edges = self.son_konturlar = None

        min_doluluk = 0.10 if uzak_nesneler else 0.20
        tespitler = []
        for k in konturlar:
            alan = cv2.contourArea(k)
            if alan < min_alan:
                continue
            bx, by, bw, bh = cv2.boundingRect(k)
            oran = float(bw) / max(bh, 1)
            if oran > 8.0 or oran < 0.1:
                continue
            doluluk = alan / max(bw * bh, 1)
            if doluluk < min_doluluk:
                continue
            peri = cv2.arcLength(k, True)
            if peri > 0:
                dairesellik = 4 * math.pi * alan / (peri * peri)
                if not uzak_nesneler and dairesellik < self.ayarlar.min_dairesellik:
                    continue
            tip = "BEYAZ"
            tespitler.append((bx, by, bw, bh, alan, tip))
        return self._nms(tespitler, self.ayarlar.nms_esik)

    def beyaz_algila(self, kare: np.ndarray, tam_kare: bool = False) -> List[Tuple]:
        """
        Beyaz balon/nokta algila.
        tam_kare=False: YOLO ROI icinde siki kilit olcumu.
        tam_kare=True : tam karede daha gevsek arama.
        """
        kb = self.ayarlar.cekirdek_boyut
        if kb % 2 == 0:
            kb += 1
        cekirdek = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kb, kb))
        kapatma_boyut = max(kb + 2, 7)
        if kapatma_boyut % 2 == 0:
            kapatma_boyut += 1
        kapatma = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kapatma_boyut, kapatma_boyut))
        maske = self._beyaz_maske(kare, adaptif=not tam_kare)
        maske = cv2.morphologyEx(maske, cv2.MORPH_OPEN, cekirdek, iterations=1)
        maske = cv2.morphologyEx(maske, cv2.MORPH_CLOSE, kapatma, iterations=3)

        self.son_maske = maske
        konturlar, _ = cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if self.debug_aktif:
            self.son_edges = cv2.Canny(maske, 50, 150)
            self.son_konturlar = np.zeros_like(kare)
            cv2.drawContours(self.son_konturlar, konturlar, -1, (0, 255, 0), 2)

        if tam_kare:
            min_alan = self.ayarlar.min_alan_beyaz
            min_daires = self.ayarlar.min_dairesellik_beyaz
            max_oran = 4.0
            min_oran = 0.25
            min_doluluk = 0.25
        else:
            min_alan = self.ayarlar.min_alan_uzak
            min_daires = max(self.ayarlar.min_dairesellik, 0.45)
            max_oran = 2.8
            min_oran = 0.35
            min_doluluk = 0.30

        tespitler = []
        for k in konturlar:
            alan = cv2.contourArea(k)
            if alan < min_alan:
                continue
            bx, by, bw, bh = cv2.boundingRect(k)
            oran = float(bw) / max(bh, 1)
            if oran > max_oran or oran < min_oran:
                continue
            doluluk = alan / max(bw * bh, 1)
            if doluluk < min_doluluk:
                continue
            peri = cv2.arcLength(k, True)
            dairesellik = 0.0
            if peri > 0:
                dairesellik = 4 * math.pi * alan / (peri * peri)
                if dairesellik < min_daires:
                    continue
            moment = cv2.moments(k)
            if moment["m00"] > 1e-6:
                merkez_x = moment["m10"] / moment["m00"]
                merkez_y = moment["m01"] / moment["m00"]
            else:
                merkez_x = bx + bw / 2.0
                merkez_y = by + bh / 2.0
            tespitler.append((
                bx, by, bw, bh, alan, "BALON-BEYAZ",
                dairesellik, doluluk, merkez_x, merkez_y,
            ))
        return self._nms(tespitler, self.ayarlar.nms_esik)


class RenkDogrulayici:
    """YOLO ROI bolgesinde beyaz/mavi/yesil renk dogrulama."""

    def __init__(self, hsv_ayar: HSVAyarlari):
        self.ayarlar = hsv_ayar
        self.min_piksel_orani = 0.08

    def siniflandir(self, kare, bx, by, bw, bh) -> str:
        h_frame, w_frame = kare.shape[:2]
        x1, y1 = max(0, bx), max(0, by)
        x2, y2 = min(w_frame, bx + bw), min(h_frame, by + bh)
        if x2 - x1 < 5 or y2 - y1 < 5:
            return "bilinmiyor"
        roi = kare[y1:y2, x1:x2]
        hsv_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        total = max(hsv_roi.shape[0] * hsv_roi.shape[1], 1)

        beyaz = cv2.countNonZero(
            cv2.inRange(hsv_roi, self.ayarlar.beyaz_alt(), self.ayarlar.beyaz_ust())
        ) / total
        mavi = cv2.countNonZero(
            cv2.inRange(hsv_roi, self.ayarlar.mavi_alt(), self.ayarlar.mavi_ust())
        ) / total
        yesil = cv2.countNonZero(
            cv2.inRange(hsv_roi, self.ayarlar.yesil_alt(), self.ayarlar.yesil_ust())
        ) / total

        oranlar = {"beyaz": beyaz, "mavi": mavi, "yesil": yesil}
        en_yuksek = max(oranlar, key=oranlar.get)
        return en_yuksek if oranlar[en_yuksek] >= self.min_piksel_orani else "bilinmiyor"

    def beyaz_var_mi(self, roi: np.ndarray, min_alan: int = 150) -> bool:
        """ROI icinde anlamli beyaz piksel kumesi var mi kontrol eder."""
        if roi is None or roi.size == 0:
            return False
        if roi.shape[0] < 5 or roi.shape[1] < 5:
            return False
        bulanik = cv2.GaussianBlur(roi, (5, 5), 0)
        hsv = cv2.cvtColor(bulanik, cv2.COLOR_BGR2HSV)
        maske = cv2.inRange(hsv, self.ayarlar.beyaz_alt(), self.ayarlar.beyaz_ust())
        k5 = np.ones((5, 5), np.uint8)
        maske = cv2.morphologyEx(maske, cv2.MORPH_CLOSE, k5, iterations=2)
        konturlar, _ = cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not konturlar:
            return False
        return max(cv2.contourArea(c) for c in konturlar) >= min_alan
