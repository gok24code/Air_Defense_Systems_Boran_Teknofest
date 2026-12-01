"""
BORAN — Merkezi platform ve veri dizini yonetimi.

Tum isletim sistemlerinde kullanici verileri (model agirliklari, kalibrasyon,
performans loglari) uygulama kodundan/.app paketinden bagimsiz olarak:
    ~/Documents/BORAN/
altinda saklanir. BORAN_DATA_DIR ortam degiskeni ile ozellestirilebilir.
"""
import os
import re
import shutil
import socket
import sys
from pathlib import Path

APP_NAME = "BORAN"
MODEL_DOSYA_ADI = "best.pt"
KALIBRASYON_DOSYA_ADI = "kalibrasyon.json"
PERFLOG_DOSYA_ADI = "perflog.json"
R2_CONFIG_DOSYA_ADI = "r2_config.json"


def platform_klasor_adi() -> str:
    """R2 ve log gruplamasi icin normalize isletim sistemi adi: windows | macos | linux."""
    if sys.platform == "darwin":
        return "macos"
    if sys.platform == "win32":
        return "windows"
    return "linux"


def cihaz_kimligi() -> str:
    """R2 dosya yolu icin guvenli, kucuk harfli cihaz/hostname etiketi."""
    raw = os.environ.get("BORAN_DEVICE_ID") or socket.gethostname() or "unknown"
    temiz = re.sub(r"[^a-zA-Z0-9._-]+", "-", raw.strip().lower()).strip("-")
    return temiz[:48] or "unknown"


def proje_koku() -> Path:
    """
    Uygulama kaynak/bundle koku.
    PyInstaller paketinde sys._MEIPASS, normal calismada repo kokudur.
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def documents_dizini() -> Path:
    """Kullanicinin Documents dizini (Windows / macOS / Linux)."""
    if sys.platform == "win32":
        # Windows'ta USERPROFILE/Documents standart; yoksa Path.home()/Documents
        userprofile = os.environ.get("USERPROFILE")
        if userprofile:
            return Path(userprofile) / "Documents"
    return Path.home() / "Documents"


def veri_dizini(olustur: bool = True) -> Path:
    """Ana kullanici veri dizini: ~/Documents/BORAN (veya BORAN_DATA_DIR)."""
    ozel = os.environ.get("BORAN_DATA_DIR", "").strip()
    kok = Path(ozel).expanduser() if ozel else (documents_dizini() / APP_NAME)
    if olustur:
        kok.mkdir(parents=True, exist_ok=True)
    return kok


def weights_dizini(olustur: bool = True) -> Path:
    yol = veri_dizini(olustur=olustur) / "weights"
    if olustur:
        yol.mkdir(parents=True, exist_ok=True)
    return yol


def config_dizini(olustur: bool = True) -> Path:
    yol = veri_dizini(olustur=olustur) / "config"
    if olustur:
        yol.mkdir(parents=True, exist_ok=True)
    return yol


def logs_dizini(olustur: bool = True) -> Path:
    yol = veri_dizini(olustur=olustur) / "logs"
    if olustur:
        yol.mkdir(parents=True, exist_ok=True)
    return yol


def model_dosya_yolu() -> Path:
    """Tek model agirlik dosyasi: ~/Documents/BORAN/weights/best.pt"""
    return weights_dizini(olustur=True) / MODEL_DOSYA_ADI


def kalibrasyon_dosya_yolu() -> Path:
    """Kalibrasyon dosyasi: ~/Documents/BORAN/config/kalibrasyon.json"""
    return config_dizini(olustur=True) / KALIBRASYON_DOSYA_ADI


def perflog_dosya_yolu() -> Path:
    """Tek JSON performans log dosyasi: ~/Documents/BORAN/logs/perflog.json"""
    return logs_dizini(olustur=True) / PERFLOG_DOSYA_ADI


def r2_config_dosya_yolu() -> Path:
    """Opsiyonel kullanici R2 ayar dosyasi: ~/Documents/BORAN/config/r2_config.json"""
    return config_dizini(olustur=True) / R2_CONFIG_DOSYA_ADI


def yerel_verileri_goc_et() -> None:
    """
    Ilk geciste repo icindeki mevcut weights/best.pt veya kalibrasyon.json
    dosyalarini (Documents/BORAN altinda henuz yoksa) kopyalar.
    Boylece mevcut gelistirme makinelerinde yeniden indirme gerekmez.
    """
    kok = proje_koku()

    hedef_model = model_dosya_yolu()
    if not hedef_model.exists():
        eski_model = kok / "weights" / MODEL_DOSYA_ADI
        if eski_model.is_file() and eski_model.stat().st_size > 0:
            try:
                shutil.copy2(eski_model, hedef_model)
                print(f"[VERI] Mevcut model kopyalandi -> {hedef_model}", flush=True)
            except OSError as e:
                print(f"[VERI] Model kopyalanamadi: {e}", flush=True)

    hedef_kal = kalibrasyon_dosya_yolu()
    if not hedef_kal.exists():
        eski_kal = kok / KALIBRASYON_DOSYA_ADI
        if eski_kal.is_file():
            try:
                shutil.copy2(eski_kal, hedef_kal)
                print(f"[VERI] Kalibrasyon tasindi -> {hedef_kal}", flush=True)
            except OSError as e:
                print(f"[VERI] Kalibrasyon kopyalanamadi: {e}", flush=True)
