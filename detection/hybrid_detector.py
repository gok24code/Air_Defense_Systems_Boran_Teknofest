"""
YOLO çoklu model yöneticisi ve Hibrit (YOLO + HSV) algılayıcı.
"""
import os
from pathlib import Path
from typing import List, Tuple, Optional

import numpy as np

# YOLO koşullu import
try:
    from ultralytics import YOLO
    YOLO_MEVCUT = True
except (ImportError, ModuleNotFoundError) as e:
    YOLO_MEVCUT = False
    print(f"[BİLGİ] ultralytics yüklenemedi — sadece HSV modu: {e}")

from detection.hsv_detector import HSVAyarlari, KirmiziAlgilayici, RenkDogrulayici


class CokluYoloManager:
    """weights/ klasöründeki tüm .pt modellerini yükler ve inference yapar."""

    def __init__(self, model_klasoru="weights", guven_esik=0.45):
        self.guven_esik = guven_esik
        self.modeller = []
        self.model_yolu = Path(os.path.dirname(__file__)).parent / model_klasoru
        if not self.model_yolu.exists():
            self.model_yolu.mkdir(parents=True, exist_ok=True)
        self._yukle()

    def _yukle(self):
        if not YOLO_MEVCUT: return
        import torch
        cihaz = "cuda:0" if torch.cuda.is_available() else "cpu"
        for pt in self.model_yolu.glob("*.pt"):
            try:
                m = YOLO(str(pt))
                m.to(cihaz)
                m.fuse()
                self.modeller.append({"model": m, "ad": pt.stem, "fp16": (cihaz != "cpu")})
                print(f"[YOLO+] Aktif: {pt.name}")
            except (RuntimeError, OSError, ValueError) as e:
                print(f"[HATA] {pt.name}: {e}")

    @property
    def hazir(self): return len(self.modeller) > 0

    def algila(self, kare: np.ndarray) -> List[Tuple]:
        if not self.hazir: return []
        tespitler = []
        for m_obj in self.modeller:
            res = m_obj["model"].predict(
                kare, conf=self.guven_esik, verbose=False,
                half=m_obj["fp16"], imgsz=640)
            for r in res:
                if r.boxes:
                    for b in r.boxes:
                        x1, y1, x2, y2 = b.xyxy[0].cpu().numpy().astype(int)
                        cls_id = int(b.cls[0])
                        sinif = m_obj["model"].names.get(cls_id, "obj")
                        tespitler.append((x1, y1, x2-x1, y2-y1,
                                          float(b.conf[0]), sinif, m_obj["ad"]))
        return self._fusion_nms(tespitler)

    def _fusion_nms(self, tespitler, iou_esik=0.4):
        if not tespitler: return []
        tespitler = sorted(tespitler, key=lambda x: x[4], reverse=True)
        secilenler = []
        while tespitler:
            en_iyi = tespitler.pop(0)
            secilenler.append(en_iyi)
            tespitler = [t for t in tespitler if self._iou(en_iyi, t) < iou_esik]
        return secilenler

    @staticmethod
    def _iou(a, b):
        ax1, ay1, aw, ah = a[0], a[1], a[2], a[3]
        bx1, by1, bw, bh = b[0], b[1], b[2], b[3]
        ix = max(0, min(ax1+aw, bx1+bw) - max(ax1, bx1))
        iy = max(0, min(ay1+ah, by1+bh) - max(ay1, by1))
        inter = ix * iy
        return inter / max(aw*ah + bw*bh - inter, 1)


class HibritAlgilayici:
    """YOLO gövde tespiti + HSV balon araması hiyerarşik yapısı."""

    def __init__(self, hsv_ayar: HSVAyarlari,
                 yolo: Optional[CokluYoloManager] = None,
                 renk: Optional[RenkDogrulayici] = None):
        self.hsv_algilayici = KirmiziAlgilayici(hsv_ayar)
        self.yolo = yolo
        self.renk = renk
        self.hsv_sadece_mod = False  # True → sadece HSV kırmızı, YOLO atla

    @property
    def debug_aktif(self): return self.hsv_algilayici.debug_aktif
    @debug_aktif.setter
    def debug_aktif(self, v): self.hsv_algilayici.debug_aktif = v
    @property
    def son_maske(self): return self.hsv_algilayici.son_maske
    @property
    def son_edges(self): return self.hsv_algilayici.son_edges
    @property
    def son_konturlar(self): return self.hsv_algilayici.son_konturlar

    def algila(self, kare: np.ndarray, uzak_nesneler=False) -> List[Tuple]:
        # HSV-sadece mod: YOLO atla, tüm karede kırmızı HSV ara
        if self.hsv_sadece_mod:
            return self.hsv_algilayici.algila(kare, uzak_nesneler=uzak_nesneler)

        final = []
        yolo_sonuclar = self.yolo.algila(kare) if (self.yolo and self.yolo.hazir) else []

        for (bx, by, bw, bh, conf, sinif, model_ad) in yolo_sonuclar:
            y1 = max(0, by); y2 = min(kare.shape[0], by+bh)
            x1 = max(0, bx); x2 = min(kare.shape[1], bx+bw)
            if y2-y1 < 5 or x2-x1 < 5: continue
            roi = kare[y1:y2, x1:x2]
            balon_sonuclar = self.hsv_algilayici.algila(roi, uzak_nesneler=True)
            if balon_sonuclar:
                balon = max(balon_sonuclar, key=lambda b: b[4])
                bbx, bby, bbw, bbh, _, _ = balon
                target_x = bx + bbx + bbw // 2
                target_y = by + bby + bbh // 2
                kilit_tipi = "HASSAS (BALON)"
            else:
                target_x = bx + bw // 2
                target_y = by + bh // 2
                kilit_tipi = "GOVDE"
            renk_dur = self.renk.siniflandir(kare, target_x-bw//2, target_y-bh//2, bw, bh) \
                       if self.renk else "bilinmiyor"
            final.append((target_x - bw//2, target_y - bh//2, bw, bh,
                          float(bw*bh), sinif, conf, renk_dur,
                          f"{model_ad}+{kilit_tipi}", kilit_tipi))
        return final
