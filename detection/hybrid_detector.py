"""
YOLO model yoneticisi ve Hibrit (seyrek YOLO + HSV + takip) algilayici.
"""
import os
import time
from pathlib import Path
from typing import List, Tuple, Optional

import numpy as np

try:
    from ultralytics import YOLO
    YOLO_MEVCUT = True
except (ImportError, ModuleNotFoundError) as e:
    YOLO_MEVCUT = False
    print(f"[BILGI] ultralytics yuklenemedi - sadece HSV modu: {e}")

from detection.hsv_detector import HSVAyarlari, KirmiziAlgilayici, RenkDogrulayici


class YoloManager:
    """weights/best.pt modelini yukler ve inference yapar."""

    def __init__(self, model_klasoru="weights", guven_esik=0.45):
        self.guven_esik = guven_esik
        self.model = None
        self.names = {}
        self.model_yolu = Path(os.path.dirname(__file__)).parent / model_klasoru / "best.pt"
        self._yukle()

    def _yukle(self):
        if not YOLO_MEVCUT:
            return
        import torch
        cihaz = "cuda:0" if torch.cuda.is_available() else "cpu"
        try:
            if not self.model_yolu.exists():
                print(f"[HATA] Model bulunamadi: {self.model_yolu}")
                return
            self.model = YOLO(str(self.model_yolu))
            self.model.to(cihaz)
            self.model.fuse()
            self.names = {
                0: "F16",
                1: "DRONE",
                2: "UH60 BLACKHAWK",
                3: "FUZE",
            }
            self.model.names.update(self.names)
            print(f"[YOLO] Aktif: {self.model_yolu.name} | Cihaz: {cihaz}")
        except (RuntimeError, OSError, ValueError) as e:
            print(f"[HATA] YOLO yukleme hatasi: {e}")

    @property
    def hazir(self):
        return self.model is not None

    def algila(self, kare: np.ndarray) -> List[Tuple]:
        if not self.hazir:
            return []
        tespitler = []
        try:
            results = self.model.predict(
                kare,
                conf=self.guven_esik,
                verbose=False,
                half=(self.model.device.type != "cpu"),
                imgsz=640,
                stream=True,
            )
            for r in results:
                if r.boxes:
                    for b in r.boxes:
                        x1, y1, x2, y2 = b.xyxy[0].cpu().numpy().astype(int)
                        cls_id = int(b.cls[0])
                        sinif = self.names.get(cls_id, "obj")
                        conf = float(b.conf[0])
                        tespitler.append((x1, y1, x2 - x1, y2 - y1, conf, sinif, "YOLO"))
        except Exception as e:
            print(f"[HATA] Inference hatasi: {e}")
        return tespitler


class HibritAlgilayici:
    """YOLO seyrek calisir; ara framelerde HSV/tracker dusuk gecikmeli yolu besler."""

    def __init__(
        self,
        hsv_ayar: HSVAyarlari,
        yolo: Optional[YoloManager] = None,
        renk: Optional[RenkDogrulayici] = None,
    ):
        self.hsv_algilayici = KirmiziAlgilayici(hsv_ayar)
        self.yolo = yolo
        self.renk = renk
        self.hsv_sadece_mod = False
        self.kilit_aktif = False
        self.yolo_aralik_arama = 1
        self.yolo_aralik_kilit = 1
        self._kare_sayaci = 0
        self.son_yolo_ms = 0.0
        self.son_hsv_ms = 0.0
        self.son_algilama_ms = 0.0
        self.son_mod = "HSV"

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

    def algila(self, kare: np.ndarray, uzak_nesneler=False) -> List[Tuple]:
        t0 = time.perf_counter()
        self.son_yolo_ms = 0.0
        self.son_hsv_ms = 0.0

        if self.hsv_sadece_mod:
            sonuc = self._hsv_tum_kare(kare, uzak_nesneler)
            self.son_mod = "HSV"
            self.son_algilama_ms = (time.perf_counter() - t0) * 1000.0
            return sonuc

        self._kare_sayaci += 1
        aralik = self.yolo_aralik_kilit if self.kilit_aktif else self.yolo_aralik_arama
        yolo_calisacak = (
            self.yolo and self.yolo.hazir and
            self._kare_sayaci % max(1, int(aralik)) == 0
        )

        yolo_sonuclar = []
        if yolo_calisacak:
            try:
                yolo0 = time.perf_counter()
                yolo_sonuclar = self.yolo.algila(kare)
                self.son_yolo_ms = (time.perf_counter() - yolo0) * 1000.0
                self.son_mod = "YOLO" if yolo_sonuclar else "YOLO_FALLBACK"
            except Exception as e:
                print(f"[UYARI] YOLO inference hatasi: {e}")
                self.son_mod = "HSV_FALLBACK"
        elif self.yolo and self.yolo.hazir:
            self.son_mod = "HSV_TRACK"
        else:
            self.son_mod = "HSV"

        # YOLO 0 sonuc donnugunde veya failure oldu → HSV fallback
        if not yolo_sonuclar:
            sonuc = self._hsv_tum_kare(kare, uzak_nesneler)
            self.son_algilama_ms = (time.perf_counter() - t0) * 1000.0
            return sonuc

        final = []
        for bx, by, bw, bh, conf, sinif, model_ad in yolo_sonuclar:
            y1 = max(0, by)
            y2 = min(kare.shape[0], by + bh)
            x1 = max(0, bx)
            x2 = min(kare.shape[1], bx + bw)
            if y2 - y1 < 5 or x2 - x1 < 5:
                continue
            roi = kare[y1:y2, x1:x2]

            hsv0 = time.perf_counter()
            balon_sonuclar = self.hsv_algilayici.algila(roi, uzak_nesneler=True)
            self.son_hsv_ms += (time.perf_counter() - hsv0) * 1000.0
            hsv_bbx = hsv_bby = hsv_bbw = hsv_bbh = 0
            if balon_sonuclar:
                bbx, bby, bbw, bbh, _, _ = max(balon_sonuclar, key=lambda b: b[4])
                hsv_bbx, hsv_bby, hsv_bbw, hsv_bbh = bbx, bby, bbw, bbh
                target_x = bx + bbx + bbw // 2
                target_y = by + bby + bbh // 2
                kilit_tipi = "HASSAS (BALON)"
            else:
                target_x = bx + bw // 2
                target_y = by + bh // 2
                kilit_tipi = "GOVDE"

            if balon_sonuclar:
                renk_dur = "kirmizi"
            elif self.renk and self.renk.kirmizi_var_mi(roi):
                renk_dur = "kirmizi"
            elif self.renk:
                renk_dur = self.renk.siniflandir(kare, bx, by, bw, bh)
            else:
                renk_dur = "bilinmiyor"

            final.append((
                target_x - bw // 2, target_y - bh // 2, bw, bh,
                float(bw * bh), sinif, conf, renk_dur,
                f"{model_ad}+{kilit_tipi}", kilit_tipi,
                bx, by, bx + bw, by + bh,
                hsv_bbx, hsv_bby, hsv_bbw, hsv_bbh,
                x1, y1,
            ))
            # Safeguard: max 50 detection per frame
            if len(final) >= 50:
                break

        self.son_algilama_ms = (time.perf_counter() - t0) * 1000.0
        return final

    def _hsv_tum_kare(self, kare: np.ndarray, uzak_nesneler=False) -> List[Tuple]:
        hsv0 = time.perf_counter()
        sonuc = self.hsv_algilayici.algila(kare, uzak_nesneler=uzak_nesneler)
        self.son_hsv_ms = (time.perf_counter() - hsv0) * 1000.0
        return sonuc
