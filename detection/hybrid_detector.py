"""
YOLOv11 yoneticisi ve Hibrit (YOLO + HSV) algilayici.
"""
import math
import os
import traceback
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

try:
    from ultralytics import YOLO
    YOLO_MEVCUT = True
except (ImportError, ModuleNotFoundError) as e:
    YOLO_MEVCUT = False
    print(f"[BILGI] ultralytics yuklenemedi - sadece HSV modu: {e}")

from core.constants import (
    KAMERA_HEDEF_GENISLIK,
    KAMERA_HEDEF_YUKSEKLIK,
    MACOS,
    REFERANS_GENISLIK,
    WINDOWS,
    YOLO_IMGSZ,
)
from core.paths import model_dosya_yolu, proje_koku
from detection.hsv_detector import HSVAyarlari, BeyazAlgilayici, RenkDogrulayici


class YoloManager:
    """YOLOv11 model yoneticisi: ~/Documents/BORAN/weights/best.pt yukler ve inference yapar."""

    def __init__(self, model_klasoru="weights", guven_esik=0.45):
        self.guven_esik = guven_esik
        self.model = None
        self.names = {
            0: "F16",
            1: "DRONE",
            2: "UH60 BLACKHAWK",
            3: "FUZE",
        }
        birincil = model_dosya_yolu()
        yedek = proje_koku() / model_klasoru / "best.pt"
        self.model_yolu = birincil if birincil.is_file() else (yedek if yedek.is_file() else birincil)
        self.cihaz = "cpu"
        self.imgsz = 640
        self._yukle()

    @staticmethod
    def _imgsz_sec(cihaz: str) -> int:
        """
        YOLO giris boyutunu belirler:
        - BORAN_YOLO_IMGSZ ortam degiskeni (32'nin kati, >=320) her seyi ezer.
        - Windows + CUDA: YOLO_IMGSZ (1280) -> 1920x1080 kamerada tam 1.5x kucultme
          (bilinear aliasing yok, 16:9 rect letterbox ile 1280x736 tensor).
        - CPU veya macOS/Linux: 640.
        """
        zorla = os.environ.get("BORAN_YOLO_IMGSZ", "").strip()
        if zorla:
            try:
                deger = int(zorla)
                if deger >= 320 and deger % 32 == 0:
                    return deger
            except ValueError:
                pass
        if WINDOWS and cihaz.startswith("cuda"):
            return YOLO_IMGSZ
        return 640

    @staticmethod
    def _cuda_optimize_et(cihaz: str):
        """Sabit kamera boyutunda cuDNN kernel otomatik secimi ve TF32 ivmelenmesi."""
        if not cihaz.startswith("cuda"):
            return
        try:
            import torch
            torch.backends.cudnn.benchmark = True
            torch.backends.cuda.matmul.allow_tf32 = True
            torch.backends.cudnn.allow_tf32 = True
        except Exception:
            pass

    @staticmethod
    def _cihaz_sec() -> str:
        """
        Cikarim cihazi: CUDA > Apple MPS > CPU.
        BORAN_YOLO_CIHAZ ortam degiskeni ile zorlanabilir (orn. "cpu", "mps").

        macOS'ta CUDA olmadigi icin eskiden YOLO11m CPU'da kosuyordu (Apple M5'te
        ~78 ms/kare, tum cekirdekler surekli dolu -> isinma). MPS + FP16 ayni
        modelde ~16 ms/kare.
        """
        try:
            import torch
        except Exception:
            print("[YOLO] torch yuklenemedi - CPU modunda calisiliyor", flush=True)
            return "cpu"

        zorla = os.environ.get("BORAN_YOLO_CIHAZ", "").strip()
        if zorla:
            return zorla
        if torch.cuda.is_available():
            return "cuda:0"
        if MACOS:
            # Pre/post-processing CPU'da torch thread havuzunu kullanir; tum
            # cekirdekleri acmak hiz kazandirmadan isi uretiyor.
            torch.set_num_threads(4)
            mps = getattr(torch.backends, "mps", None)
            if mps is not None and mps.is_available():
                return "mps"
        return "cpu"

    @property
    def _half(self) -> bool:
        return not self.cihaz.startswith("cpu")

    def _isit(self):
        """Ilk karede CUDA/MPS kernel derleme ve cuDNN benchmark gecikmesini onler."""
        if self.cihaz.startswith("cpu"):
            return
        try:
            # Gercek 16:9 kamera boyutunda isinma: rect=True letterbox uretimdeki
            # birebir ayni tensoru (Windows: 736x1280, macOS/Linux: 384x640) benchmark eder.
            bos = np.zeros((KAMERA_HEDEF_YUKSEKLIK, KAMERA_HEDEF_GENISLIK, 3), dtype=np.uint8)
            for _ in self.model.predict(bos, device=self.cihaz, half=self._half,
                                        imgsz=self.imgsz, verbose=False, stream=True):
                pass
        except Exception as e:
            print(f"[YOLO] Isinma atlandi: {e}", flush=True)

    def _yukle(self):
        if not YOLO_MEVCUT:
            print("[YOLO] ultralytics mevcut degil - yukleme atlandi", flush=True)
            return
        if not self.model_yolu.exists():
            print(f"[HATA] Model bulunamadi: {self.model_yolu}", flush=True)
            return

        cihaz = self._cihaz_sec()
        imgsz = self._imgsz_sec(cihaz)
        self._cuda_optimize_et(cihaz)

        try:
            self.model = YOLO(str(self.model_yolu))
            self.model.to(cihaz)
            try:
                self.model.fuse()
            except Exception:
                pass
            try:
                self.model.names.update(self.names)
            except Exception:
                pass
            self.cihaz = cihaz
            self.imgsz = imgsz
            self._isit()
            print(f"[YOLOv11] Aktif: {self.model_yolu.name} | Cihaz: {cihaz} | "
                  f"FP16: {self._half} | imgsz: {self.imgsz}", flush=True)
        except (RuntimeError, OSError, ValueError) as e:
            print(f"[HATA] YOLOv11 yukleme hatasi: {e}", flush=True)
            traceback.print_exc()
            self.model = None

    @property
    def hazir(self):
        return self.model is not None

    def algila(self, kare: np.ndarray) -> List[Tuple]:
        if not self.hazir:
            return []

        tespitler = []
        try:
            # device acikca verilmeli: verilmezse ultralytics predictor CUDA
            # yoksa modeli sessizce CPU'ya geri tasir (MPS kullanilmaz).
            results = self.model.predict(
                kare,
                conf=self.guven_esik,
                verbose=False,
                device=self.cihaz,
                half=self._half,
                imgsz=self.imgsz,
                stream=True,
            )
            model_names = getattr(self.model, "names", {})
            for r in results:
                if r.boxes is None or len(r.boxes) == 0:
                    continue
                # Tum kutulari tek seferde CPU'ya cek: kutu basina 3 ayri
                # CUDA senkronizasyon bekleyisini (3*N sync) 1'e indirir.
                xyxy = r.boxes.xyxy.cpu().numpy().astype(int)
                confs = r.boxes.conf.cpu().numpy()
                clss = r.boxes.cls.cpu().numpy().astype(int)
                for (x1, y1, x2, y2), conf, cls_id in zip(xyxy, confs, clss):
                    cid = int(cls_id)
                    sinif = self.names.get(cid, model_names.get(cid, "obj"))
                    tespitler.append((
                        int(x1), int(y1), int(x2 - x1), int(y2 - y1),
                        float(conf), sinif, "YOLOv11",
                    ))
        except Exception as e:
            print(f"[HATA] Inference hatasi: {e}", flush=True)
        return tespitler


class HibritAlgilayici:
    """
    YOLO govde tespiti + HSV beyaz nokta kilidi.
    Hassas modda servo beyaz balon/nokta merkezine gider; govde modu sadece fallback'tir.
    """

    def __init__(self, hsv_ayar: HSVAyarlari,
                 yolo: Optional[YoloManager] = None,
                 renk: Optional[RenkDogrulayici] = None):
        self.hsv_algilayici = BeyazAlgilayici(hsv_ayar)
        self.yolo = yolo
        self.renk = renk
        # "HIBRIT" (YOLO govde + HSV hassas kilit), "YOLO" (sadece YOLO govde,
        # HSV yenileme yapilmaz), "HSV" (sadece HSV, YOLO hic calismaz).
        # Ayri ayri test edebilmek icin arayuzden secilebilir (bkz. main_window).
        self.algilama_modu = "HIBRIT"
        self._son_balon_merkez: Optional[Tuple[float, float]] = None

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

    def _balon_adayi_sec(self, balon_sonuclar: List[Tuple],
                         x1_exp: int, y1_exp: int,
                         roi_w: int, roi_h: int,
                         yolo_box: Tuple[int, int, int, int],
                         olcek: float = 1.0):
        if not balon_sonuclar:
            return None

        bx, by, bw, bh = yolo_box
        yolo_area = max(float(bw * bh), 1.0)
        yolo_cx = bx + bw / 2.0
        yolo_cy = by + bh / 2.0
        gate_x1 = bx - bw * 0.15
        gate_x2 = bx + bw * 1.15
        gate_y1 = by - bh * 0.45
        gate_y2 = by + bh * 0.95
        edge_pad = max(3, int(min(roi_w, roi_h) * 0.01))

        en_iyi = None
        for aday in balon_sonuclar:
            bbx, bby, bbw, bbh, alan, _ = aday[:6]
            if bbw <= 0 or bbh <= 0:
                continue
            if (bbx <= edge_pad or bby <= edge_pad or
                    bbx + bbw >= roi_w - edge_pad or
                    bby + bbh >= roi_h - edge_pad):
                continue

            yerel_cx = float(aday[8]) if len(aday) > 8 else bbx + bbw / 2.0
            yerel_cy = float(aday[9]) if len(aday) > 9 else bby + bbh / 2.0
            hsv_cx = x1_exp + yerel_cx
            hsv_cy = y1_exp + yerel_cy
            if not (gate_x1 <= hsv_cx <= gate_x2 and gate_y1 <= hsv_cy <= gate_y2):
                continue

            area_ratio = float(alan) / yolo_area
            side_ratio = max(bbw / max(float(bw), 1.0),
                             bbh / max(float(bh), 1.0))
            if area_ratio > 0.28 or side_ratio > 0.70:
                continue

            doluluk = float(aday[7]) if len(aday) > 7 else float(alan) / max(bbw * bbh, 1)
            dairesellik = float(aday[6]) if len(aday) > 6 else 0.0
            oran = float(bbw) / max(float(bbh), 1.0)
            aspect_score = min(oran, 1.0 / max(oran, 1e-6))
            fill_score = min(1.0, doluluk / 0.78)
            circ_score = min(1.0, dairesellik / 0.86) if dairesellik > 0 else 0.55
            size_score = max(0.0, 1.0 - abs(math.log(max(area_ratio, 1e-5) / 0.045)) / 3.0)
            merkez_norm = math.hypot((hsv_cx - yolo_cx) / max(float(bw), 1.0),
                                     (hsv_cy - yolo_cy) / max(float(bh), 1.0))
            center_score = max(0.0, 1.0 - merkez_norm / 0.95)
            inside_yolo = 1.0 if (bx <= hsv_cx <= bx + bw and by <= hsv_cy <= by + bh) else 0.65

            track_score = 0.0
            if self._son_balon_merkez is not None:
                sx, sy = self._son_balon_merkez
                track_gate = max(60.0 * olcek, min(180.0 * olcek, max(bw, bh) * 0.45))
                track_score = max(0.0, 1.0 - math.hypot(hsv_cx - sx, hsv_cy - sy) / track_gate)

            score = (
                0.22 * circ_score +
                0.22 * fill_score +
                0.16 * aspect_score +
                0.16 * size_score +
                0.10 * center_score +
                0.05 * inside_yolo +
                0.09 * track_score
            )
            if en_iyi is None or score > en_iyi["score"]:
                en_iyi = {
                    "x": int(round(hsv_cx)),
                    "y": int(round(hsv_cy)),
                    "w": int(bbw),
                    "h": int(bbh),
                    "box_x": int(x1_exp + bbx),
                    "box_y": int(y1_exp + bby),
                    "alan": float(alan),
                    "score": float(score),
                }

        if en_iyi is None or en_iyi["score"] < 0.55:
            return None
        return en_iyi

    def algila(self, kare: np.ndarray, uzak_nesneler=False) -> List[Tuple]:
        if self.algilama_modu == "HSV":
            return self.hsv_algilayici.algila(kare, uzak_nesneler=uzak_nesneler)

        yolo_aktif = self.yolo is not None and self.yolo.hazir
        if not yolo_aktif:
            return []

        yolo_sonuclar = self.yolo.algila(kare)
        if not yolo_sonuclar:
            self._son_balon_merkez = None
            return []

        fh, fw = kare.shape[:2]
        olcek = max(fw, 1) / REFERANS_GENISLIK
        final = []
        balon_kilit_bulundu = False

        for bx, by, bw, bh, conf, sinif, model_ad in yolo_sonuclar:
            x1 = max(0, bx)
            x2 = min(fw, bx + bw)
            y1 = max(0, by)
            y2 = min(fh, by + bh)
            if y2 - y1 < 5 or x2 - x1 < 5:
                continue

            pad_ust = bh // 2
            pad_yan = bw // 8
            x1_exp = max(0, x1 - pad_yan)
            x2_exp = min(fw, x2 + pad_yan)
            y1_exp = max(0, y1 - pad_ust)
            roi = kare[y1_exp:y2, x1_exp:x2_exp]

            if self.algilama_modu == "YOLO":
                # Sadece YOLO: HSV hassas kilit araması yapılmaz, her zaman
                # ham YOLO gövde kutusu kullanılır (aşağıdaki "else" dalı).
                balon_adayi = None
            else:
                balon_sonuclar = self.hsv_algilayici.beyaz_algila(roi)
                balon_adayi = self._balon_adayi_sec(
                    balon_sonuclar, x1_exp, y1_exp, roi.shape[1], roi.shape[0],
                    (bx, by, bw, bh), olcek=olcek)

            if balon_adayi:
                target_x = balon_adayi["x"]
                target_y = balon_adayi["y"]
                out_w = max(int(balon_adayi["w"] * 1.7), 18)
                out_h = max(int(balon_adayi["h"] * 1.7), 18)
                out_area = max(float(balon_adayi["alan"]), 1.0)
                renk = "beyaz"
                kaynak = "HSV+BALON-BEYAZ"
                kilit_tipi = "HASSAS (BALON)"
                kilit_kalitesi = balon_adayi["score"]
                hsv_box = (
                    balon_adayi["box_x"], balon_adayi["box_y"],
                    balon_adayi["w"], balon_adayi["h"],
                )
                self._son_balon_merkez = (float(target_x), float(target_y))
                balon_kilit_bulundu = True
            else:
                target_x = bx + bw // 2
                target_y = by + bh // 2
                out_w = bw
                out_h = bh
                out_area = float(bw * bh)
                renk_dur = self.renk.siniflandir(kare, bx, by, bw, bh) if self.renk else "bilinmiyor"
                renk = renk_dur if renk_dur in ("mavi", "yesil") else "kirmizi"
                kaynak = f"{model_ad}+GOVDE"
                kilit_tipi = "GOVDE"
                kilit_kalitesi = 0.0
                hsv_box = (0, 0, 0, 0)

            final.append((
                target_x - out_w // 2, target_y - out_h // 2, out_w, out_h,
                out_area,
                sinif,
                conf,
                renk,
                kaynak,
                kilit_tipi,
                kilit_kalitesi,
                x1,
                y1,
                x2,
                y2,
                hsv_box[0],
                hsv_box[1],
                hsv_box[2],
                hsv_box[3],
            ))

        if not balon_kilit_bulundu:
            self._son_balon_merkez = None
        return final
