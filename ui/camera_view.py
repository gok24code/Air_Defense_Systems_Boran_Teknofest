"""
Kamera gorunumu: kamera/simulasyon goruntusu ve HUD katmani.
"""
import math
from typing import List, Optional

from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import QPainter, QPen, QBrush, QRadialGradient, QImage, QPolygonF, QColor
from PyQt6.QtWidgets import QWidget, QSizePolicy

from core.constants import (
    COL_BG, COL_CYAN, COL_CYAN_DIM, COL_CYAN_MID,
    COL_RED, COL_RED_MID, COL_GREEN, COL_AMBER, COL_BLUE,
    COL_GRID, COL_GRID_MAJOR, COL_TEXT,
    _FONT_MONO_7, _FONT_MONO_8, _FONT_MONO_9B, _FONT_MONO_10, _FONT_MONO_10B,
    MIN_AZIMUT, MAX_AZIMUT, MERKEZ_AZIMUT, VARSAYILAN_GOV,
)
from core.models import Hedef
from utils.helpers import SimulasyonMotoru


class KameraGorunumu(QWidget):
    """Ana ekran kamera/simulasyon gorunumu."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(640, 420)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.azimut = MERKEZ_AZIMUT
        self.gov = VARSAYILAN_GOV
        self.kamera_modu = False
        self._kare: Optional[QImage] = None
        self._hedefler: List[Hedef] = []
        self._tik = 0
        self._atis_efekti = 0
        self._kilitli_id: Optional[int] = None
        self._fps_gercek = 0.0
        self._ates_hazir = False

    def hedefleri_ayarla(self, lst):
        self._hedefler = lst

    def kare_ayarla(self, qimg):
        self._kare = qimg

    def ates_efekti(self):
        self._atis_efekti = 14

    def paintEvent(self, _event):
        self._tik += 1
        if self._atis_efekti > 0:
            self._atis_efekti -= 1

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        if self.kamera_modu and self._kare is not None:
            p.drawImage(QRectF(0, 0, w, h), self._kare,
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
        pts = QPolygonF([
            QPointF(cx, cy - d), QPointF(cx + d, cy),
            QPointF(cx, cy + d), QPointF(cx - d, cy),
        ])
        p.setPen(QPen(COL_CYAN, 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolygon(pts)
        p.setPen(QPen(COL_CYAN_DIM, 1))
        p.drawEllipse(QPointF(cx, cy), 55 if self.kamera_modu else 70, 55 if self.kamera_modu else 70)

    def _hud_cerceve(self, p, w, h):
        p.setPen(QPen(COL_CYAN_MID, 2))
        kn, m = 35, 6
        for sx, sy, dx1, dy1, dx2, dy2 in [
            (m, m, kn, 0, 0, kn), (w - m, m, -kn, 0, 0, kn),
            (m, h - m, kn, 0, 0, -kn), (w - m, h - m, -kn, 0, 0, -kn),
        ]:
            p.drawLine(sx, sy, sx + dx1, sy + dy1)
            p.drawLine(sx, sy, sx + dx2, sy + dy2)

    def _hedefler_ciz(self, p, w, h):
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

            renk = COL_BLUE if hedef.dost and hedef.renk_sinif == "mavi" else (
                COL_GREEN if hedef.dost else COL_RED if hedef.tehdit else COL_CYAN)
            kilitli = hedef.id == self._kilitli_id
            hassas_kilit = kilitli and "BALON" in hedef.kilit_tipi
            cizim_renk = COL_RED if hedef.tehdit else renk if hedef.dost else COL_AMBER if kilitli else renk

            if not self.kamera_modu:
                dim = QColor(renk)
                dim.setAlpha(45)
                gr = QRadialGradient(QPointF(bx, by), max(bw, bhv) * 0.8)
                gr.setColorAt(0, renk)
                gr.setColorAt(0.5, dim)
                gr.setColorAt(1, QColor(0, 0, 0, 0))
                p.setBrush(QBrush(gr))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(bx, by), bw * 0.55, bhv * 0.55)

            kalinlik = 3.0 if kilitli else 2.0
            if self.kamera_modu:
                sol = int(bx - bw * 0.55)
                ust = int(by - bhv * 0.55)
                sag = int(bx + bw * 0.55)
                alt = int(by + bhv * 0.55)
                kenar = int(min(bw, bhv) * 0.35)
            else:
                yr = int(max(bw, bhv) / 2 + 14)
                sol, ust, sag, alt = bx - yr, by - yr, bx + yr, by + yr
                kenar = 12

            p.setPen(QPen(cizim_renk, kalinlik))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for kx, ky, dx1, dy1, dx2, dy2 in [
                (sol, ust, kenar, 0, 0, kenar), (sag, ust, -kenar, 0, 0, kenar),
                (sol, alt, kenar, 0, 0, -kenar), (sag, alt, -kenar, 0, 0, -kenar),
            ]:
                p.drawLine(QPointF(kx, ky), QPointF(kx + dx1, ky + dy1))
                p.drawLine(QPointF(kx, ky), QPointF(kx + dx2, ky + dy2))

            if kilitli:
                p.setPen(QPen(COL_RED if hedef.tehdit else COL_GREEN if hedef.dost else COL_AMBER, 1))
                p.setFont(_FONT_MONO_9B)
                p.drawText(sol, ust - 30, "KILITLI")

            if hedef.tehdit:
                dn = (self._tik * 2.5 + hedef.id * 31) % 360
                if kilitli and hedef.hsv_box_w > 0 and hedef.hsv_box_h > 0 and self.kamera_modu and self._kare:
                    kw, kh = self._kare.width(), self._kare.height()
                    hsv_sol = int(hedef.hsv_box_x * w / max(kw, 1))
                    hsv_ust = int(hedef.hsv_box_y * h / max(kh, 1))
                    hsv_sag = int((hedef.hsv_box_x + hedef.hsv_box_w) * w / max(kw, 1))
                    hsv_alt = int((hedef.hsv_box_y + hedef.hsv_box_h) * h / max(kh, 1))
                    p.setPen(QPen(COL_GREEN, 2))
                    p.drawRect(hsv_sol, hsv_ust, hsv_sag - hsv_sol, hsv_alt - hsv_ust)

                if hassas_kilit:
                    p.setPen(QPen(COL_RED, 2.0))
                    p.drawEllipse(QPointF(bx, by), 14, 14)
                    p.setPen(QPen(QColor(255, 0, 0, 230), 2.2))
                    for i in range(4):
                        p.drawArc(QRectF(bx - 22, by - 22, 44, 44), int((dn + i * 90) * 16), int(40 * 16))
                    p.setBrush(QBrush(COL_RED))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.drawEllipse(QPointF(bx, by), 4, 4)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(COL_RED, 1))
                    p.setFont(_FONT_MONO_7)
                    p.drawText(bx + 18, by + 4, "HASSAS")
                else:
                    hr = max(bw, bhv) * 0.55 + 12
                    p.setPen(QPen(COL_RED_MID, 1.5))
                    for i in range(4):
                        p.drawArc(QRectF(bx - hr, by - hr, hr * 2, hr * 2),
                                  int((dn + i * 90) * 16), int(35 * 16))

            p.setPen(QPen(renk, 1))
            p.setFont(_FONT_MONO_9B)
            p.drawText(sol, ust - 14, hedef.sinif.upper() if hedef.sinif else "NESNE")
            p.setFont(_FONT_MONO_8)
            p.drawText(sol, alt + 16, f"{hedef.aci:.1f} deg")
            p.drawText(sol, alt + 30, f"{hedef.mesafe_tahmini:.0f}m")
            if kilitli and (hedef.delta_x or hedef.delta_y):
                p.drawText(sol, alt + 44, f"dx:{hedef.delta_x:.0f} dy:{hedef.delta_y:.0f}")
            if hedef.tehdit and hedef.oncelik_puani > 0:
                p.setPen(QPen(COL_AMBER, 1))
                p.drawText(sag + 4, ust + 10, f"P:{hedef.oncelik_puani:.2f}")

            if self.kamera_modu and (abs(hedef.hiz_x) > 5 or abs(hedef.hiz_y) > 5):
                kw = self._kare.width() if self._kare else 1280
                kh2 = self._kare.height() if self._kare else 720
                vx_px = hedef.hiz_x * 0.15 * w / max(kw, 1)
                vy_px = hedef.hiz_y * 0.15 * h / max(kh2, 1)
                v_len = math.hypot(vx_px, vy_px)
                if v_len > 60:
                    vx_px *= 60 / v_len
                    vy_px *= 60 / v_len
                p.setPen(QPen(COL_GREEN, 2))
                p.drawLine(QPointF(bx, by), QPointF(bx + vx_px, by + vy_px))

            if hedef.kayip_kare > 0 and (hedef.tahmin_x or hedef.tahmin_y):
                thx, thy = bx, by
                if self.kamera_modu and self._kare:
                    kw, kh2 = self._kare.width(), self._kare.height()
                    thx = int(hedef.tahmin_x * w / max(kw, 1))
                    thy = int(hedef.tahmin_y * h / max(kh2, 1))
                p.setPen(QPen(QColor(255, 255, 0, 120), 1.5, Qt.PenStyle.DashLine))
                tr = 15 + hedef.kayip_kare * 3
                p.drawEllipse(QPointF(thx, thy), tr, tr)

        if self._ates_hazir:
            p.setPen(QPen(COL_GREEN, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            cx, cy = w // 2, h // 2
            p.drawEllipse(QPointF(cx, cy), 35, 35)
            p.setFont(_FONT_MONO_10B)
            p.setPen(QPen(COL_GREEN, 1))
            p.drawText(cx - 45, cy + 55, "ATES HAZIR")

    def _telemetri(self, p, w, h):
        p.setFont(_FONT_MONO_10)
        p.setPen(QPen(COL_TEXT, 1))
        x0, y0 = 18, 28
        mod = "KAMERA" if self.kamera_modu else "SIMULASYON"
        ts = sum(1 for t in self._hedefler if t.tehdit)
        ds = sum(1 for t in self._hedefler if t.dost)
        gov_t = sum(1 for t in self._hedefler if t.tehdit and abs(t.aci - self.azimut) <= self.gov / 2)
        kilit_str = f"THD-{self._kilitli_id:03d}" if self._kilitli_id else "YOK"
        for i, s in enumerate([
            f"MOD       {mod}",
            f"AZIMUT    {self.azimut:06.2f} deg",
            f"GOV       {self.gov:.0f} deg",
            f"ARALIK    {MIN_AZIMUT:.0f}-{MAX_AZIMUT:.0f} deg",
            f"HEDEF     {len(self._hedefler)}  ({ts} THD / {ds} DST)",
            f"GOV THD   {gov_t}",
            f"KILIT     {kilit_str}",
            f"FPS       {self._fps_gercek:.0f}",
        ]):
            p.drawText(x0, y0 + i * 18, s)

        p.setPen(QPen(COL_CYAN_MID, 1))
        p.setFont(_FONT_MONO_8)
        cy = h - 20
        yg = self.gov / 2
        for do in range(-30, 31, 10):
            xp = w / 2 + (do / yg) * (w / 2)
            gd = self.azimut + do
            if MIN_AZIMUT <= gd <= MAX_AZIMUT:
                p.drawLine(int(xp), cy, int(xp), cy + 8)
                p.drawText(int(xp) - 12, cy + 20, f"{gd:.0f}")
