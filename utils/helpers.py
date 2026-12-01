"""
Simulasyon motoru ve R2 destekli JSON performans log yoneticisi.
"""
import json
import math
import os
import platform
import random
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from core.config import r2_ayarlarini_yukle
from core.constants import MIN_AZIMUT, MAX_AZIMUT
from core.models import Hedef
from core.paths import cihaz_kimligi, perflog_dosya_yolu, platform_klasor_adi
from utils.r2_sync import perflog_r2_gonder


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
            if h.aci < MIN_AZIMUT:
                h.aci, h.sim_yon = MIN_AZIMUT, 1.0
            elif h.aci > MAX_AZIMUT:
                h.aci, h.sim_yon = MAX_AZIMUT, -1.0
            h.yukselti_aci += math.sin(time.time() * 0.3 + h.id) * 0.04

    @staticmethod
    def goruyor_mu(h, azimut, gov):
        return abs(h.aci - azimut) <= gov / 2.0


class PerformansLog:
    """
    Sistem performans metriklerini periyodik (varsayilan 5 dk) olarak
    ~/Documents/BORAN/logs/perflog.json dosyasina TEK bir JSON objesi
    halinde kaydeder ve Cloudflare R2'ye isletim sistemine ozel klasore
    (perflogs/<windows|macos|linux>/<cihaz>/perflog.json) gonderir.

    Kural:
    - 60 Hz dongude RAM'de hafif istatistik toplar (disk I/O uretmez).
    - Her periyot doldugunda tek JSON objesindeki `kayitlar` dizisine ekler.
    - Maksimum 5 kayit tutar; 5 kayit dolduktan sonraki yazmada dosyayi
      sifirlayip yeni 5'lik dongunun ilk kaydiyla devam eder.
    """

    def __init__(
        self,
        aktif: bool = True,
        cihaz_bilgisi: str = "cpu",
        periyot_sn: Optional[int] = None,
        max_kayit: Optional[int] = None,
        dosya_yolu: Optional[Path] = None,
    ):
        self.aktif = aktif
        self._ayarlar = r2_ayarlarini_yukle()
        self._periyot_sn = int(periyot_sn if periyot_sn is not None else self._ayarlar.perflog_periyot_sn)
        self._max_kayit = int(max_kayit if max_kayit is not None else self._ayarlar.perflog_max_kayit)
        self._dosya_yolu = Path(dosya_yolu) if dosya_yolu is not None else perflog_dosya_yolu()
        self._cihaz_bilgisi = cihaz_bilgisi

        self._kilit = threading.Lock()
        self._yukleme_thread: Optional[threading.Thread] = None

        self._periyot_sifirla()

    def cihaz_guncelle(self, cihaz: str) -> None:
        """YOLO baslatildiktan sonra gercek cikarim cihazini (cuda:0 / mps / cpu) gunceller."""
        if cihaz:
            self._cihaz_bilgisi = cihaz

    def _periyot_sifirla(self) -> None:
        self._periyot_baslangic_mono = time.monotonic()
        self._periyot_baslangic_iso = datetime.now().astimezone().isoformat(timespec="seconds")
        self._ornek_sayisi = 0
        self._fps_toplam = 0.0
        self._fps_min = float("inf")
        self._fps_max = 0.0
        self._hedef_toplam = 0
        self._tehdit_toplam = 0
        self._kilitli_sayisi = 0
        self._ates_hazir_sayisi = 0
        self._abs_dx_toplam = 0.0
        self._abs_dy_toplam = 0.0
        self._oncelik_toplam = 0.0
        self._son_pan = 0.0
        self._son_tilt = 0.0
        self._son_mod = "Hibrit"

    def kaydet(
        self,
        fps,
        hedef_sayisi,
        tehdit_sayisi,
        kilitli_id,
        delta_x,
        delta_y,
        servo_pan,
        servo_tilt,
        algilama_modu,
        ates_hazir,
        oncelik_puani,
    ) -> None:
        if not self.aktif:
            return

        fps_f = float(fps)
        self._ornek_sayisi += 1
        self._fps_toplam += fps_f
        if fps_f < self._fps_min:
            self._fps_min = fps_f
        if fps_f > self._fps_max:
            self._fps_max = fps_f

        self._hedef_toplam += int(hedef_sayisi)
        self._tehdit_toplam += int(tehdit_sayisi)
        if kilitli_id is not None:
            self._kilitli_sayisi += 1
        if ates_hazir:
            self._ates_hazir_sayisi += 1

        self._abs_dx_toplam += abs(float(delta_x))
        self._abs_dy_toplam += abs(float(delta_y))
        self._oncelik_toplam += float(oncelik_puani)
        self._son_pan = float(servo_pan)
        self._son_tilt = float(servo_tilt)
        self._son_mod = str(algilama_modu)

        if (time.monotonic() - self._periyot_baslangic_mono) >= self._periyot_sn:
            self.periyodu_yaz()

    def _periyot_kaydi_olustur(self) -> Optional[dict]:
        n = self._ornek_sayisi
        if n <= 0:
            return None

        sure_sn = max(0.1, time.monotonic() - self._periyot_baslangic_mono)
        return {
            "baslangic": self._periyot_baslangic_iso,
            "bitis": datetime.now().astimezone().isoformat(timespec="seconds"),
            "sure_sn": round(sure_sn, 1),
            "ornek_sayisi": n,
            "algilama_modu": self._son_mod,
            "cihaz": self._cihaz_bilgisi,
            "fps": {
                "ort": round(self._fps_toplam / n, 1),
                "min": round(self._fps_min if self._fps_min != float("inf") else 0.0, 1),
                "max": round(self._fps_max, 1),
            },
            "hedef_ort": round(self._hedef_toplam / n, 2),
            "tehdit_ort": round(self._tehdit_toplam / n, 2),
            "kilit_orani_yuzde": round((self._kilitli_sayisi / n) * 100.0, 1),
            "ates_hazir_orani_yuzde": round((self._ates_hazir_sayisi / n) * 100.0, 1),
            "hata_px": {
                "ort_abs_dx": round(self._abs_dx_toplam / n, 1),
                "ort_abs_dy": round(self._abs_dy_toplam / n, 1),
            },
            "oncelik_ort": round(self._oncelik_toplam / n, 2),
            "son_servo": {
                "pan": round(self._son_pan, 2),
                "tilt": round(self._son_tilt, 2),
            },
        }

    def _mevcut_dokumani_oku(self) -> dict:
        if self._dosya_yolu.is_file():
            try:
                with open(self._dosya_yolu, "r", encoding="utf-8") as f:
                    veri = json.load(f)
                if isinstance(veri, dict) and isinstance(veri.get("kayitlar"), list):
                    return veri
            except (OSError, ValueError):
                pass
        return {"dongu_no": 1, "kayitlar": []}

    def _sistem_meta(self) -> dict:
        return {
            "platform": platform_klasor_adi(),
            "os_detay": platform.platform(),
            "arch": platform.machine(),
            "cihaz_id": cihaz_kimligi(),
            "cikarim_cihazi": self._cihaz_bilgisi,
        }

    def periyodu_yaz(self, asenkron_gonder: bool = True) -> Optional[dict]:
        """
        Birikmis metrikleri tek JSON objesi olarak diske yazar.
        5 kayit dolduysa dosyayi sifirlayip yeni 5'lik dongunun 1. kaydi olarak yazar,
        ardindan R2'ye gonderir.
        """
        if not self.aktif:
            return None

        yeni_kayit = self._periyot_kaydi_olustur()
        self._periyot_sifirla()
        if yeni_kayit is None:
            return None

        with self._kilit:
            mevcut = self._mevcut_dokumani_oku()
            kayitlar = mevcut.get("kayitlar", [])
            dongu_no = int(mevcut.get("dongu_no", 1))

            # Max 5 kayit dolduysa dosyayi sifirla ve yeni 5'li donguye basla
            if len(kayitlar) >= self._max_kayit:
                kayitlar = []
                dongu_no += 1
                print(
                    f"[LOG] {self._max_kayit} kayit tamamlandi -> perflog.json sifirlandi (dongu #{dongu_no})",
                    flush=True,
                )

            kayitlar.append(yeni_kayit)

            dokuman = {
                "sistem": self._sistem_meta(),
                "periyot_sn": self._periyot_sn,
                "max_kayit": self._max_kayit,
                "dongu_no": dongu_no,
                "kayit_sayisi": len(kayitlar),
                "son_guncelleme": yeni_kayit["bitis"],
                "kayitlar": kayitlar,
            }

            try:
                self._dosya_yolu.parent.mkdir(parents=True, exist_ok=True)
                gecici = self._dosya_yolu.with_suffix(".json.tmp")
                with open(gecici, "w", encoding="utf-8") as f:
                    json.dump(dokuman, f, ensure_ascii=False, indent=2)
                os.replace(gecici, self._dosya_yolu)
                print(
                    f"[LOG] perflog.json guncellendi ({len(kayitlar)}/{self._max_kayit}) -> {self._dosya_yolu}",
                    flush=True,
                )
            except OSError as e:
                print(f"[LOG HATA] perflog.json yazilamadi: {e}", flush=True)
                return None

        if self._ayarlar.perflog_hedefi_hazir:
            if asenkron_gonder:
                self._r2_asenkron_gonder(dokuman)
            else:
                ok, mesaj = perflog_r2_gonder(dokuman, self._ayarlar)
                print(f"[LOG-R2] {'OK' if ok else 'ATLANDI'}: {mesaj}", flush=True)

        return dokuman

    def _r2_asenkron_gonder(self, dokuman: dict) -> None:
        def _is():
            ok, mesaj = perflog_r2_gonder(dokuman, self._ayarlar)
            print(f"[LOG-R2] {'OK' if ok else 'ATLANDI'}: {mesaj}", flush=True)

        t = threading.Thread(target=_is, name="boran-r2-perflog", daemon=True)
        self._yukleme_thread = t
        t.start()

    def kapat(self) -> None:
        """Kapanista birikmis veri varsa son kaydi yazar ve R2 gonderimini kisa sure bekler."""
        if not self.aktif:
            return
        if self._ornek_sayisi > 0:
            self.periyodu_yaz(asenkron_gonder=True)
        if self._yukleme_thread and self._yukleme_thread.is_alive():
            self._yukleme_thread.join(timeout=3.0)
