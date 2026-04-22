"""
Kamera Görünümü Widget — Ana ekran, kamera/simülasyon + HUD katmanı.
"""
import math
from typing import List, Optional

from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import (
    QPainter, QPen, QBrush, QRadialGradient,
    QImage, QPolygonF, QColor,
)
from PyQt6.QtWidgets import QWidget, QSizePolicy

from core.constants import (
    COL_BG, COL_CYAN, COL_CYAN_DIM, COL_CYAN_MID,
    COL_RED, COL_RED_MID,
    COL_GREEN, COL_AMBER, COL_BLUE,
    COL_GRID, COL_GRID_MAJOR, COL_TEXT,
    _FONT_MONO_7, _FONT_MONO_8, _FONT_MONO_9B, _FONT_MONO_10, _FONT_MONO_10B,
    MIN_AZIMUT, MAX_AZIMUT, MERKEZ_AZIMUT, VARSAYILAN_GOV,
)
from core.models import Hedef
from utils.helpers import SimulasyonMotoru


class KameraGorunumu(QWidget):
    """Ana ekran — kamera veya simülasyon + HUD katmanı."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(640, 420)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.azimut      = MERKEZ_AZIMUT
        self.gov         = VARSAYILAN_GOV
        self.kamera_modu = False
        self._kare: Optional[QImage] = None
        self._hedefler: List[Hedef] = []
        self._tik        = 0
        self._atis_efekti = 0
        self._kilitli_id: Optional[int] = None
        self._fps_gercek = 0.0
        self._ates_hazir = False

    def hedefleri_ayarla(self, lst): self._hedefler = lst
    def kare_ayarla(self, qimg):    self._kare = qimg
    def ates_efekti(self):          self._atis_efekti = 14

    # ── Çizim ──

    def paintEvent(self, _event):
        self._tik += 1
        if self._atis_efekti > 0:
            self._atis_efekti -= 1

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        if self.kamera_modu and self._kare is not None:
            p.drawImage(QRectF(0, 0, w, h),
                        self._kare,
                        QRectF(0, 0, self._kare.width(), self._kare.height()))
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
        for x in range(0, w, sp): p.drawLine(x, 0, x, h)
        for y in range(0, h, sp): p.drawLine(0, y, w, y)
        p.setPen(QPen(COL_GRID_MAJOR, 1))
        for x in range(0, w, sp*4): p.drawLine(x, 0, x, h)
        for y in range(0, h, sp*4): p.drawLine(0, y, w, y)

    def _nisangah(self, p, w, h):
        cx, cy = w//2, h//2
        b, k = 22, 55
        p.setPen(QPen(COL_CYAN_MID, 1))
        p.drawLine(cx-k-b, cy, cx-b, cy)
        p.drawLine(cx+b, cy, cx+k+b, cy)
        p.drawLine(cx, cy-k-b, cx, cy-b)
        p.drawLine(cx, cy+b, cx, cy+k+b)
        d = 5
        pts = QPolygonF([QPointF(cx, cy-d), QPointF(cx+d, cy),
                         QPointF(cx, cy+d), QPointF(cx-d, cy)])
        p.setPen(QPen(COL_CYAN, 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(pts)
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
        for hedef in self._hedefler:
            if hedef.vuruldu and hedef.yok_olma_sayaci <= 0:
                continue

            if self.kamera_modu and self._kare is not None:
                kw, kh = self._kare.width(), self._kare.height()
                bx  = int(hedef.x * w / max(kw, 1))
                by  = int(hedef.y * h / max(kh, 1))
                bw  = max(int(hedef.genislik  * w / max(kw, 1)), 8)
                bhv = max(int(hedef.yukseklik * h / max(kh, 1)), 8)
            else:
                if not SimulasyonMotoru.goruyor_mu(hedef, self.azimut, self.gov):
                    continue
                delta = hedef.aci - self.azimut
                bx  = int(w/2 + (delta / self.gov) * w)
                by  = int(h/2 + (-hedef.yukselti_aci / 25.0) * (h/2))
                bw  = int(hedef.sim_boyut * 2)
                bhv = int(hedef.sim_boyut * 2)

            # ── Temel renk ──
            if hedef.dost:
                renk = COL_BLUE if hedef.renk_sinif == "mavi" else COL_GREEN
            elif hedef.tehdit:
                renk = COL_RED
            else:
                renk = COL_CYAN

            kilitli     = hedef.id == self._kilitli_id
            # HASSAS KİLİT: kırmızı balon tespit edildi ve servo o noktaya kilitlendi
            hassas_kilit = kilitli and "BALON" in hedef.kilit_tipi

            # ── Çerçeve rengi — Hava Savunma Renk Semantiği ──
            # KIRMIZI = düşman (her zaman), YEŞİL = dost, AMBER = bilinmiyor kilitli
            # Düşman kilitliyken ASLA yeşil olmaz; yeşil = dost anlamına gelir.
            if hedef.tehdit:
                cizim_renk = COL_RED          # düşman: daima kırmızı
            elif hedef.dost:
                cizim_renk = renk             # dost: mavi veya yeşil
            elif kilitli:
                cizim_renk = COL_AMBER        # bilinmiyor kilitli: amber
            else:
                cizim_renk = renk

            # Simülasyonda radyal parlaklık
            if not self.kamera_modu:
                dim = QColor(renk); dim.setAlpha(45)
                gr = QRadialGradient(QPointF(bx, by), max(bw, bhv) * 0.8)
                gr.setColorAt(0, renk); gr.setColorAt(0.5, dim)
                gr.setColorAt(1, QColor(0, 0, 0, 0))
                p.setBrush(QBrush(gr)); p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(bx, by), bw*0.55, bhv*0.55)

            # ── Köşe kilidi çerçevesi ──
            kalinlik = 3.0 if kilitli else 2.0
            if self.kamera_modu:
                sol = int(bx - bw*0.55);  ust = int(by - bhv*0.55)
                sag = int(bx + bw*0.55);  alt = int(by + bhv*0.55)
                kenar = int(min(bw, bhv) * 0.35)
            else:
                yr = int(max(bw, bhv)/2 + 14)
                sol, ust, sag, alt = bx-yr, by-yr, bx+yr, by+yr
                kenar = 12

            p.setPen(QPen(cizim_renk, kalinlik))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for (kx, ky, dx1, dy1, dx2, dy2) in [
                (sol, ust, kenar, 0, 0, kenar), (sag, ust, -kenar, 0, 0, kenar),
                (sol, alt, kenar, 0, 0, -kenar), (sag, alt, -kenar, 0, 0, -kenar),
            ]:
                p.drawLine(QPointF(kx, ky), QPointF(kx+dx1, ky+dy1))
                p.drawLine(QPointF(kx, ky), QPointF(kx+dx2, ky+dy2))

            # ── Kilit etiketi ──
            if kilitli:
                if hedef.tehdit:
                    kilit_renk = COL_RED
                    kilit_txt  = "► THD KİLİTLİ ◄"
                elif hedef.dost:
                    kilit_renk = COL_GREEN
                    kilit_txt  = "► DST KİLİTLİ ◄"
                else:
                    kilit_renk = COL_AMBER
                    kilit_txt  = "► KİLİTLİ ◄"
                p.setPen(QPen(kilit_renk, 1))
                p.setFont(_FONT_MONO_9B)
                p.drawText(sol, ust - 30, kilit_txt)

<<<<<<< HEAD
            # ── Tehdit halkaları ──
            if hedef.tehdit:
                dn = (self._tik * 2.5 + hedef.id * 31) % 360
=======
            # HSV Hassas Kilitlenme Kutusu (YOLO içindeki kırmızı nesne)
            if kilitli and hedef.hsv_box_w > 0 and hedef.hsv_box_h > 0:
                if self.kamera_modu and self._kare is not None:
                    kw, kh = self._kare.width(), self._kare.height()
                    hsv_sol = int(hedef.hsv_box_x * w / max(kw, 1))
                    hsv_ust = int(hedef.hsv_box_y * h / max(kh, 1))
                    hsv_sag = int((hedef.hsv_box_x + hedef.hsv_box_w) * w / max(kw, 1))
                    hsv_alt = int((hedef.hsv_box_y + hedef.hsv_box_h) * h / max(kh, 1))
                    p.setPen(QPen(COL_GREEN, 2))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRect(hsv_sol, hsv_ust, hsv_sag - hsv_sol, hsv_alt - hsv_ust)
>>>>>>> 0f15c8b2c691989f74b7e5c5aea3306556204a8f

                if hassas_kilit:
                    # ── HASSAS KİLİT: Kırmızı balonun TAM üzerinde sıkı halkalar ──
                    # hedef.x/y = balon merkezi (hybrid_detector HASSAS modda bu noktayı verir)
                    # Boyut sabit (piksel), YOLO kutusu büyüklüğünden bağımsız.
                    #
                    # Katman 1 — İç sabit çember (kesin konum göstergesi)
                    p.setPen(QPen(COL_RED, 2.0))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawEllipse(QPointF(bx, by), 14, 14)

                    # Katman 2 — İç dönen yaylar: 4 adet, 40°, r=22, saat yönü
                    col_ic = QColor(255, 0, 0, 230)
                    p.setPen(QPen(col_ic, 2.2))
                    for i in range(4):
                        p.drawArc(QRectF(bx - 22, by - 22, 44, 44),
                                  int((dn + i * 90) * 16), int(40 * 16))

                    # Katman 3 — Dış dönen yaylar: 4 adet, 28°, r=34, saat yönünün tersi
                    col_dis = QColor(255, 50, 50, 150)
                    p.setPen(QPen(col_dis, 1.5))
                    for i in range(4):
                        p.drawArc(QRectF(bx - 34, by - 34, 68, 68),
                                  int((-dn + i * 90) * 16), int(28 * 16))

                    # Merkez dolu nokta — tam balon konumu
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(COL_RED))
                    p.drawEllipse(QPointF(bx, by), 4, 4)
                    p.setBrush(Qt.BrushStyle.NoBrush)

                    # "HASSAS" etiketi
                    p.setPen(QPen(COL_RED, 1))
                    p.setFont(_FONT_MONO_7)
                    p.drawText(bx + 18, by + 4, "HASSAS")

                else:
                    # ── Normal tehdit (kilitli değil veya GOVDE kilidi) ──
                    # Dönen yaylar YOLO kutusu boyutuna orantılı
                    hr = max(bw, bhv) * 0.55 + 12
                    p.setPen(QPen(COL_RED_MID, 1.5))
                    for i in range(4):
                        p.drawArc(QRectF(bx - hr, by - hr, hr * 2, hr * 2),
                                  int((dn + i * 90) * 16), int(35 * 16))

            # ── Etiket ──
            p.setPen(QPen(renk, 1)); p.setFont(_FONT_MONO_9B)
            et = hedef.sinif.upper() if hedef.sinif else "NESNE"
            p.drawText(sol, ust - 14, et)

            p.setFont(_FONT_MONO_8)
            p.drawText(sol, alt + 16, f"{hedef.aci:.1f}°")
            p.drawText(sol, alt + 30, f"{hedef.mesafe_tahmini:.0f}m")
            if kilitli and (hedef.delta_x or hedef.delta_y):
                p.drawText(sol, alt + 44, f"Δx:{hedef.delta_x:.0f} Δy:{hedef.delta_y:.0f}")

            # ── Öncelik puanı ──
            if hedef.tehdit and hedef.oncelik_puani > 0:
                p.setPen(QPen(COL_AMBER, 1))
                p.drawText(sag + 4, ust + 10, f"P:{hedef.oncelik_puani:.2f}")

            # ── Hız vektörü oku ──
            if self.kamera_modu and (abs(hedef.hiz_x) > 5 or abs(hedef.hiz_y) > 5):
                kw = self._kare.width() if self._kare else 1280
                kh2 = self._kare.height() if self._kare else 720
                vx_px = hedef.hiz_x * 0.15 * w / max(kw, 1)
                vy_px = hedef.hiz_y * 0.15 * h / max(kh2, 1)
                v_len = math.hypot(vx_px, vy_px)
                if v_len > 60:
                    vx_px *= 60 / v_len; vy_px *= 60 / v_len
                p.setPen(QPen(COL_GREEN, 2))
                ok_x, ok_y = bx + vx_px, by + vy_px
                p.drawLine(QPointF(bx, by), QPointF(ok_x, ok_y))
                if v_len > 8:
                    ar = math.atan2(vy_px, vx_px)
                    ob = 8
                    for yp in [0.5, -0.5]:
                        px2 = ok_x - ob * math.cos(ar + yp)
                        py2 = ok_y - ob * math.sin(ar + yp)
                        p.drawLine(QPointF(ok_x, ok_y), QPointF(px2, py2))

            # ── Kalman tahmin çemberi ──
            if hedef.kayip_kare > 0 and (hedef.tahmin_x or hedef.tahmin_y):
                if self.kamera_modu and self._kare:
                    kw, kh2 = self._kare.width(), self._kare.height()
                    thx = int(hedef.tahmin_x * w / max(kw, 1))
                    thy = int(hedef.tahmin_y * h / max(kh2, 1))
                else:
                    thx, thy = bx, by
                p.setPen(QPen(QColor(255, 255, 0, 120), 1.5, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                tr = 15 + hedef.kayip_kare * 3
                p.drawEllipse(QPointF(thx, thy), tr, tr)
                p.setFont(_FONT_MONO_7)
                p.setPen(QPen(QColor(255, 255, 0, 150), 1))
                p.drawText(thx + tr + 2, thy - 4, "TAHMİN")

        # Ateş hazır göstergesi
        if self._ates_hazir:
            p.setPen(QPen(COL_GREEN, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            cx, cy = w//2, h//2
            p.drawEllipse(QPointF(cx, cy), 35, 35)
            p.setFont(_FONT_MONO_10B)
            p.setPen(QPen(COL_GREEN, 1))
            p.drawText(cx-45, cy+55, "ATEŞ HAZIR")

    def _telemetri(self, p, w, h):
        p.setFont(_FONT_MONO_10)
        p.setPen(QPen(COL_TEXT, 1))
        x0, y0 = 18, 28
        mod = "KAMERA" if self.kamera_modu else "SİMÜLASYON"
        ts  = sum(1 for t in self._hedefler if t.tehdit)
        ds  = sum(1 for t in self._hedefler if t.dost)
        gov_t = sum(1 for t in self._hedefler
                    if t.tehdit and abs(t.aci - self.azimut) <= self.gov/2)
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
            p.drawText(x0, y0 + i*18, s)

        # Alt kerteriz
        p.setPen(QPen(COL_CYAN_MID, 1))
        p.setFont(_FONT_MONO_8)
        cy = h - 20
        yg = self.gov / 2
        for do in range(-30, 31, 10):
            xp = w/2 + (do/yg) * (w/2)
            gd = self.azimut + do
            if MIN_AZIMUT <= gd <= MAX_AZIMUT:
                p.drawLine(int(xp), cy, int(xp), cy+8)
                p.drawText(int(xp)-12, cy+20, f"{gd:.0f}°")
