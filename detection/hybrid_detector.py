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


class YoloManager:
    """YOLOv11 model yöneticisi — tek bir 'best.pt' yükler ve yüksek performanslı inference yapar."""

    def __init__(self, model_klasoru="weights", guven_esik=0.45):
        self.guven_esik = guven_esik
        self.model = None
        self.names = {}
        self.model_yolu = Path(os.path.dirname(__file__)).parent / model_klasoru / "best.pt"
        self._yukle()

    def _yukle(self):
        if not YOLO_MEVCUT: return
        import torch
        # RTX 5080 için device=0 (CUDA:0) zorla, yoksa CPU
        cihaz = "cuda:0" if torch.cuda.is_available() else "cpu"
        try:
            if self.model_yolu.exists():
                self.model = YOLO(str(self.model_yolu))
                self.model.to(cihaz)
                self.model.fuse()
                
                # PROFESYONEL ETİKETLEME (DÜZELTİLMİŞ SIRALAMA): 
                # Model tahminlerindeki kaymayı gidermek için yeni sözlük yapısı
                self.names = {
                    0: 'F16',
                    1: 'DRONE',
                    2: 'UH60 BLACKHAWK',
                    3: 'FÜZE'
                }
                self.model.names.update(self.names)
                
                print(f"[YOLOv11] Aktif: {self.model_yolu.name} | Cihaz: {cihaz}")
            else:
                print(f"[HATA] Model bulunamadı: {self.model_yolu}")
        except (RuntimeError, OSError, ValueError) as e:
            print(f"[HATA] YOLOv11 yükleme hatası: {e}")

    @property
    def hazir(self): return self.model is not None

    def algila(self, kare: np.ndarray) -> List[Tuple]:
        if not self.hazir: return []
        
        tespitler = []
        try:
            # stream=True ile generator üzerinden sonuçları al (yüksek FPS için)
            results = self.model.predict(
                kare, conf=self.guven_esik, verbose=False, 
                half=(self.model.device.type != "cpu"), imgsz=640, stream=True)
            
            for r in results:
                if r.boxes:
                    for b in r.boxes:
                        x1, y1, x2, y2 = b.xyxy[0].cpu().numpy().astype(int)
                        cls_id = int(b.cls[0])
                        sinif = self.names.get(cls_id, "obj")
                        conf = float(b.conf[0])
                        
                        # (x, y, w, h, conf, sinif, model_ad)
                        tespitler.append((x1, y1, x2-x1, y2-y1, conf, sinif, "YOLOv11"))
        except Exception as e:
            print(f"[HATA] Inference hatası: {e}")
            
        return tespitler


class HibritAlgilayici:
    """YOLOv11 gövde tespiti + HSV balon araması hiyerarşik yapısı."""

    def __init__(self, hsv_ayar: HSVAyarlari,
                 yolo: Optional[YoloManager] = None,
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
        print(f"[YOLO] {len(yolo_sonuclar)} nesne algılandı")

        for idx, (bx, by, bw, bh, conf, sinif, model_ad) in enumerate(yolo_sonuclar):
            y1 = max(0, by); y2 = min(kare.shape[0], by+bh)
            x1 = max(0, bx); x2 = min(kare.shape[1], bx+bw)
            if y2-y1 < 5 or x2-x1 < 5: continue
            roi = kare[y1:y2, x1:x2]

            # ── Adım 1: Blob tespiti — hassas hedef merkezi ──
            # YOLO kutusunun içinde kırmızı şekil bul (balon, işaret).
            # Başarılıysa servo o noktaya kilitlenir (HASSAS mod).
            balon_sonuclar = self.hsv_algilayici.algila(roi, uzak_nesneler=True)
            print(f"  [{idx}] ROI:{roi.shape} → HSV bulduğu: {len(balon_sonuclar)} kırmızı")
            if balon_sonuclar:
                balon = max(balon_sonuclar, key=lambda b: b[4])
                bbx, bby, bbw, bbh, _, _ = balon
                hsv_bbx, hsv_bby, hsv_bbw, hsv_bbh = bbx, bby, bbw, bbh
                target_x = bx + bbx + bbw // 2
                target_y = by + bby + bbh // 2
                kilit_tipi = "HASSAS (BALON)"
            else:
                target_x = bx + bw // 2
                target_y = by + bh // 2
                kilit_tipi = "GOVDE"

            # ── Adım 2: Düşman/dost kararı (renk sınıflandırma) ──
            # Öncelik sırası:
            #  1. Blob tespiti başarılı → ROI'de kırmızı şekil bulundu → düşman
            #  2. kirmizi_var_mi: oran filtrelerinden kaçan küçük kırmızı
            #     (bayrak, işaret) mutlak piksel alanı ile tespit → düşman
            #  3. Mavi/yeşil dost işareti kontrol et
            #  4. Hiçbir renk bulunamadı → bilinmiyor (nötr)
            if balon_sonuclar:
                renk_dur = "kirmizi"
            elif self.renk and self.renk.kirmizi_var_mi(roi):
                renk_dur = "kirmizi"
            elif self.renk:
                # Kırmızı yok — mavi/yeşil dost işareti mi? Orijinal YOLO kutusu
                renk_dur = self.renk.siniflandir(kare, bx, by, bw, bh)
            else:
                renk_dur = "bilinmiyor"

            final.append((target_x - bw//2, target_y - bh//2, bw, bh,
                          float(bw*bh), sinif, conf, renk_dur,
                          f"{model_ad}+{kilit_tipi}", kilit_tipi, x1, y1, x2, y2,
                          hsv_bbx, hsv_bby, hsv_bbw, hsv_bbh, x1, y1))
        return final
