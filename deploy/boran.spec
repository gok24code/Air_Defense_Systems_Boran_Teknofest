# -*- mode: python ; coding: utf-8 -*-
"""
BORAN — Tek PyInstaller spec dosyasi (macOS .app, Windows .exe, Linux binary).

Calistir (repo kokunden):
    pyinstaller --clean --noconfirm deploy/boran.spec
"""
import json
import os
import sys
from pathlib import Path
from typing import Optional

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent

datas = []
logo = ROOT / "logo.png"
if logo.is_file():
    datas.append((str(logo), "."))


def _env_dosyasi_oku(yol: Path) -> dict:
    """Repo kokunde .env varsa KEY=VALUE satirlarini okur."""
    sonuc = {}
    if not yol.is_file():
        return sonuc
    for satir in yol.read_text(encoding="utf-8").splitlines():
        s = satir.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        sonuc[k.strip()] = v.strip().strip('"').strip("'")
    return sonuc


def _gomulu_r2_config_hazirla() -> Optional[Path]:
    """
    Derleme aninda environment degiskenlerinden (veya repo kokundeki
    .env / r2_config.json dosyalarindan) R2 ayarlarini toplayip
    build/_embedded_r2_config.json olusturur ve pakete gomer.
    """
    env_harita = {
        "BORAN_R2_ACCOUNT_ID": "r2_account_id",
        "BORAN_R2_ENDPOINT": "r2_endpoint",
        "BORAN_R2_BUCKET": "r2_bucket",
        "BORAN_R2_ACCESS_KEY_ID": "r2_access_key_id",
        "BORAN_R2_SECRET_ACCESS_KEY": "r2_secret_access_key",
        "BORAN_R2_MODEL_KEY": "r2_model_key",
        "BORAN_R2_PERFLOG_PREFIX": "r2_perflog_prefix",
        "BORAN_R2_MODEL_URL": "model_url",
        "BORAN_R2_WORKER_URL": "worker_url",
        "BORAN_R2_UPLOAD_TOKEN": "upload_token",
        "BORAN_PERFLOG_PERIYOT_SN": "perflog_periyot_sn",
        "BORAN_PERFLOG_MAX_KAYIT": "perflog_max_kayit",
    }

    veri = {}
    yerel_json = ROOT / "r2_config.json"
    if yerel_json.is_file():
        try:
            okunan = json.loads(yerel_json.read_text(encoding="utf-8"))
            if isinstance(okunan, dict):
                veri.update(okunan)
        except Exception as e:
            print(f"[BUILD UYARI] r2_config.json okunamadi: {e}")

    dotenv_degerleri = _env_dosyasi_oku(ROOT / ".env")
    for env_ad, json_anahtar in env_harita.items():
        val = os.environ.get(env_ad) or dotenv_degerleri.get(env_ad)
        if val is not None and str(val).strip():
            veri[json_anahtar] = str(val).strip()

    if not veri:
        print("[BUILD BILGI] R2 env/r2_config.json bulunamadi -> paket R2 ayari olmadan derleniyor.")
        return None

    hedef_dir = ROOT / "build"
    hedef_dir.mkdir(parents=True, exist_ok=True)
    hedef = hedef_dir / "r2_config.json"
    hedef.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[BUILD BILGI] R2 ayarlari paket icine gomuldu ({len(veri)} alan, anahtarlar gizlendi).")
    return hedef


_gomulu_r2 = _gomulu_r2_config_hazirla()
if _gomulu_r2 is not None:
    datas.append((str(_gomulu_r2), "."))

# ultralytics cfg/yaml dosyalari runtime'da gereklidir
try:
    datas += collect_data_files("ultralytics")
except Exception:
    pass

hiddenimports = [
    "cv2",
    "numpy",
    "serial",
    "serial.tools.list_ports",
    "PyQt6.QtCore",
    "PyQt6.QtGui",
    "PyQt6.QtWidgets",
]

try:
    hiddenimports += collect_submodules("ultralytics")
except Exception:
    pass

if sys.platform == "darwin":
    hiddenimports += ["Foundation", "objc"]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib.tests", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="BORAN",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="BORAN",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="BORAN.app",
        icon=None,
        bundle_identifier="com.teknofest.boran",
        info_plist={
            "CFBundleDisplayName": "BORAN",
            "CFBundleShortVersionString": "1.0.0",
            "NSHighResolutionCapable": True,
            # macOS'ta .app paketinin kameraya erisebilmesi icin zorunludur:
            "NSCameraUsageDescription": "BORAN hedef algilama ve takip icin kameraya erisim gerektirir.",
        },
    )
