"""
Renk tabanlı nesne algılama — HSV filtre + NMS.
"""
from typing import Optional

import cv2
import numpy as np


class HSVAyarlari:
    """Canlı ayarlanabilir HSV eşik değerleri."""

    def __init__(self):
<<<<<<< HEAD
        # Kırmızı — Aralık 1 (H ≈ 0-15°)  ← tuğla kırmızısı ve türevleri
        # Görüntüden piksel bazlı ölçüm:
        #   H  median=6,  %1-%99: 3–10   → 0–15 (türevler için +5 tolerans)
        #   S  median=230, doygun kırmızı → 130–255 (hafif overexposure toleransı)
        #   V  min=50 karanlık için, MAX=255 — parlak aydınlıkta V>180 olur; 180 sınırı
        #      parlak kırmızıları tamamen kaçırıyordu (BUG FIX)
        self.h1_min, self.s1_min, self.v1_min = 0,   130, 50
        self.h1_max, self.s1_max, self.v1_max = 15,  255, 255
        # Kırmızı — Aralık 2 (H ≈ 165-180°) — farklı ışık koşullarında H wrap-around
        self.h2_min, self.s2_min, self.v2_min = 165, 130, 50
=======
        # Kırmızı — Aralık 1 (H ≈ 0-15°) — geniş tolerans
        self.h1_min, self.s1_min, self.v1_min = 0,   100, 30
        self.h1_max, self.s1_max, self.v1_max = 15,  255, 255
        # Kırmızı — Aralık 2 (H ≈ 165-180°) — geniş tolerans
        self.h2_min, self.s2_min, self.v2_min = 165, 100, 30
>>>>>>> 0f15c8b2c691989f74b7e5c5aea3306556204a8f
        self.h2_max, self.s2_max, self.v2_max = 180, 255, 255
        # Mavi — Dost
        self.mavi_h_min, self.mavi_s_min, self.mavi_v_min = 100, 150, 80
        self.mavi_h_max, self.mavi_s_max, self.mavi_v_max = 130, 255, 255
        # Yeşil — Dost
        self.yesil_h_min, self.yesil_s_min, self.yesil_v_min = 35, 150, 80
        self.yesil_h_max, self.yesil_s_max, self.yesil_v_max = 85, 255, 255
        # Morfoloji & Filtre
        self.cekirdek_boyut = 5
        self.min_alan = 200
        self.min_alan_uzak = 30
        self.min_alan_yakin = 800
        self.mesafe_esik_uzak = 1.5
        self.mesafe_k = 15000.0
        self.nms_esik = 0.4
        # Önbellek
        self._cache_gecerli = False
        self._alt1 = np.zeros(3, dtype=np.uint8)
        self._ust1 = np.zeros(3, dtype=np.uint8)
        self._alt2 = np.zeros(3, dtype=np.uint8)
        self._ust2 = np.zeros(3, dtype=np.uint8)
        self._mavi_alt = np.zeros(3, dtype=np.uint8)
        self._mavi_ust = np.zeros(3, dtype=np.uint8)
        self._yesil_alt = np.zeros(3, dtype=np.uint8)
        self._yesil_ust = np.zeros(3, dtype=np.uint8)

    def _cache_guncelle(self):
        a = self
        self._alt1  = np.array([a.h1_min, a.s1_min, a.v1_min], dtype=np.uint8)
        self._ust1  = np.array([a.h1_max, a.s1_max, a.v1_max], dtype=np.uint8)
        self._alt2  = np.array([a.h2_min, a.s2_min, a.v2_min], dtype=np.uint8)
        self._ust2  = np.array([a.h2_max, a.s2_max, a.v2_max], dtype=np.uint8)
        self._mavi_alt = np.array([a.mavi_h_min, a.mavi_s_min, a.mavi_v_min], dtype=np.uint8)
        self._mavi_ust = np.array([a.mavi_h_max, a.mavi_s_max, a.mavi_v_max], dtype=np.uint8)
        self._yesil_alt = np.array([a.yesil_h_min, a.yesil_s_min, a.yesil_v_min], dtype=np.uint8)
        self._yesil_ust = np.array([a.yesil_h_max, a.yesil_s_max, a.yesil_v_max], dtype=np.uint8)
        self._cache_gecerli = True

    def invalidate(self): self._cache_gecerli = False
    def alt1(self):
        if not self._cache_gecerli: self._cache_guncelle()
        return self._alt1
    def ust1(self):
        if not self._cache_gecerli: self._cache_guncelle()
        return self._ust1
    def alt2(self):
        if not self._cache_gecerli: self._cache_guncelle()
        return self._alt2
    def ust2(self):
        if not self._cache_gecerli: self._cache_guncelle()
        return self._ust2
    def mavi_alt(self):
        if not self._cache_gecerli: self._cache_guncelle()
        return self._mavi_alt
    def mavi_ust(self):
        if not self._cache_gecerli: self._cache_guncelle()
        return self._mavi_ust
    def yesil_alt(self):
        if not self._cache_gecerli: self._cache_guncelle()
        return self._yesil_alt
    def yesil_ust(self):
        if not self._cache_gecerli: self._cache_guncelle()
        return self._yesil_ust


class KirmiziAlgilayici:
    """OpenCV HSV renk uzayında kırmızı nesne algılama."""

    def __init__(self, ayarlar: HSVAyarlari):
        self.ayarlar = ayarlar
        self.son_maske: Optional[np.ndarray] = None
        self.son_edges: Optional[np.ndarray] = None
        self.son_konturlar: Optional[np.ndarray] = None
        self.debug_aktif = False

    @staticmethod
    def _nms(kutular, esik=0.4):
        if not kutular: return []
        kutular = sorted(kutular, key=lambda k: k[4], reverse=True)
        secilen = []
        while kutular:
            en_iyi = kutular.pop(0)
            bx1, by1, bw1, bh1 = en_iyi[:4]
            kalan = []
            for kutu in kutular:
                bx2, by2, bw2, bh2 = kutu[:4]
                x_sol = max(bx1, bx2); y_ust = max(by1, by2)
                x_sag = min(bx1+bw1, bx2+bw2); y_alt = min(by1+bh1, by2+bh2)
                kesisim = max(0, x_sag-x_sol) * max(0, y_alt-y_ust)
                birlesim = bw1*bh1 + bw2*bh2 - kesisim
                if kesisim / max(birlesim, 1) < esik:
                    kalan.append(kutu)
            kutular = kalan
            secilen.append(en_iyi)
        return secilen

    def algila(self, kare: np.ndarray, uzak_nesneler=False):
        kb = self.ayarlar.cekirdek_boyut
        if kb % 2 == 0: kb += 1
        cekirdek = np.ones((kb, kb), np.uint8)
        bulanik = cv2.GaussianBlur(kare, (5, 5), 0)
        min_alan = self.ayarlar.min_alan_uzak if uzak_nesneler else self.ayarlar.min_alan
        hsv = cv2.cvtColor(bulanik, cv2.COLOR_BGR2HSV)
        maske = cv2.inRange(hsv, self.ayarlar.alt1(), self.ayarlar.ust1()) | \
                cv2.inRange(hsv, self.ayarlar.alt2(), self.ayarlar.ust2())
        maske_pixel = cv2.countNonZero(maske)
        print(f"      HSV maske: {maske_pixel} piksel kırmızı, min_alan={min_alan}")
        if not uzak_nesneler:
            maske = cv2.morphologyEx(maske, cv2.MORPH_OPEN,  cekirdek, iterations=2)
            maske = cv2.morphologyEx(maske, cv2.MORPH_CLOSE, cekirdek, iterations=3)
            maske = cv2.dilate(maske, cekirdek, iterations=1)
        else:
            # YOLO ROI modu: küçük bayrak/işaret piksellerini birleştirmek için
            # 5×5 kernel, 3 iterasyon (3×3/2 iter'den daha güçlü bağlantı sağlar).
            kucuk_k = np.ones((5, 5), np.uint8)
            maske = cv2.morphologyEx(maske, cv2.MORPH_CLOSE, kucuk_k, iterations=3)
        self.son_maske = maske
        if self.debug_aktif:
            self.son_edges = cv2.Canny(maske, 50, 150)
            konturlar, _ = cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            self.son_konturlar = np.zeros_like(kare)
            cv2.drawContours(self.son_konturlar, konturlar, -1, (0, 255, 0), 2)
        else:
            konturlar, _ = cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            self.son_edges = self.son_konturlar = None
        # ROI modunda (uzak_nesneler=True) doluluk eşiği düşük tutulur:
        # Bayrak/işaret şekillerinde iç boşluklar (ay-yıldız gibi beyaz alanlar)
        # doluluk oranını düşürür; 0.2 eşiği bunları falsely reddediyordu.
        min_doluluk = 0.10 if uzak_nesneler else 0.20
        tespitler = []
        for i, k in enumerate(konturlar):
            alan = cv2.contourArea(k)
            if alan < min_alan:
                print(f"        Kontur {i}: alan={alan} < min_alan={min_alan} ✗")
                continue
            bx, by, bw, bh = cv2.boundingRect(k)
            oran = float(bw) / max(bh, 1)
            if oran > 8.0 or oran < 0.1:
                print(f"        Kontur {i}: oran={oran:.2f} dışında [0.1-8.0] ✗")
                continue
            doluluk = alan / max(bw * bh, 1)
<<<<<<< HEAD
            if doluluk < min_doluluk: continue
=======
            if doluluk < 0.1:
                print(f"        Kontur {i}: doluluk={doluluk:.2f} < 0.1 ✗")
                continue
>>>>>>> 0f15c8b2c691989f74b7e5c5aea3306556204a8f
            peri   = cv2.arcLength(k, True)
            approx = cv2.approxPolyDP(k, 0.02 * peri, True)
            kose = len(approx)
            if kose == 3: tip = "UCGEN"
            elif kose == 4: tip = "KARE" if 0.9 <= oran <= 1.1 else "DIKDORTGEN"
            elif 8 <= kose <= 16: tip = "DAIRE"
            elif 1.3 < oran < 3.5: tip = "UCAK"
            else: tip = "BILINMIYOR"
            print(f"        Kontur {i}: ✓ alan={alan}, oran={oran:.2f}, doluluk={doluluk:.2f}, tip={tip}")
            tespitler.append((bx, by, bw, bh, alan, tip))
        return self._nms(tespitler, self.ayarlar.nms_esik)


class RenkDogrulayici:
    """YOLO ROI bölgesinde renk doğrulama — kırmızı/mavi/yeşil."""

    def __init__(self, hsv_ayar: HSVAyarlari):
        self.ayarlar = hsv_ayar
        # YOLO kutusu nesnenin tamamını çerçeveler; kırmızı işaret/balon küçük bir
        # kısım olabilir. 0.15 eşiği küçük kırmızı bölgeleri "bilinmiyor" yapıyordu.
        self.min_piksel_orani = 0.08

    def siniflandir(self, kare, bx, by, bw, bh) -> str:
        h_frame, w_frame = kare.shape[:2]
        x1, y1 = max(0, bx), max(0, by)
        x2, y2 = min(w_frame, bx+bw), min(h_frame, by+bh)
        if x2-x1 < 5 or y2-y1 < 5: return "bilinmiyor"
        roi = kare[y1:y2, x1:x2]
        hsv_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        total = max(hsv_roi.shape[0] * hsv_roi.shape[1], 1)
        m1 = cv2.inRange(hsv_roi, self.ayarlar.alt1(), self.ayarlar.ust1())
        m2 = cv2.inRange(hsv_roi, self.ayarlar.alt2(), self.ayarlar.ust2())
        kr = (cv2.countNonZero(m1) + cv2.countNonZero(m2)) / total
        mb = cv2.countNonZero(cv2.inRange(hsv_roi, self.ayarlar.mavi_alt(), self.ayarlar.mavi_ust())) / total
        my = cv2.countNonZero(cv2.inRange(hsv_roi, self.ayarlar.yesil_alt(), self.ayarlar.yesil_ust())) / total
        oranlar = {"kirmizi": kr, "mavi": mb, "yesil": my}
        en_yuksek = max(oranlar, key=oranlar.get)
        return en_yuksek if oranlar[en_yuksek] >= self.min_piksel_orani else "bilinmiyor"

    def kirmizi_var_mi(self, roi: np.ndarray, min_alan: int = 150) -> bool:
        """
        ROI içinde kırmızı piksel kümesi var mı kontrol eder.

        Neden gerekli?
        ─────────────
        siniflandir() tüm kutunun piksel ORANINI kontrol eder.
        Küçük bir Bayrak/baloncuk (kutunun %3-5'i) oşda reddedilir.
        Bu metot mutlak piksel ALANI kullanır — kamera uzaklığından
        bağımsız, küçük işaretleri yakalar. şekil filtresi uygulamaz.
        """
        if roi is None or roi.size == 0: return False
        if roi.shape[0] < 5 or roi.shape[1] < 5: return False
        bulanik = cv2.GaussianBlur(roi, (5, 5), 0)
        hsv = cv2.cvtColor(bulanik, cv2.COLOR_BGR2HSV)
        m1 = cv2.inRange(hsv, self.ayarlar.alt1(), self.ayarlar.ust1())
        m2 = cv2.inRange(hsv, self.ayarlar.alt2(), self.ayarlar.ust2())
        maske = m1 | m2
        # Dağık pikselleri (bayrak ay-yıldız delikleri) bağla
        k5 = np.ones((5, 5), np.uint8)
        maske = cv2.morphologyEx(maske, cv2.MORPH_CLOSE, k5, iterations=3)
        konturlar, _ = cv2.findContours(maske, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not konturlar: return False
        return max(cv2.contourArea(c) for c in konturlar) >= min_alan
