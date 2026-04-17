"""
Teknofest Hava Savunma Sistemi — Giriş Noktası
Modüler yapı:
    core/           → Sabitler, veri modelleri
    detection/      → HSV + YOLO + Hibrit algılayıcı
    tracking/       → Kalman + PID + Takip motoru
    communication/  → Arduino seri haberleşme (DÜZELTİLMİŞ protokol)
    ui/             → Tüm Qt widget'ları
    utils/          → Simülasyon, performans log
"""
import torch
import os
import sys
import importlib.util
import site
from pathlib import Path

# Windows CUDA DLL düzeltmesi — PyQt6 yüklenmeden önce çalışması gerekir
if sys.platform == "win32":
    _dirs = []
    try:
        _spec = importlib.util.find_spec("torch")
        if _spec and _spec.origin:
            _dirs.append(Path(_spec.origin).parent / "lib")
    except (ImportError, ValueError):
        pass
    for _sp in getattr(site, "getsitepackages", lambda: [])():
        _dirs.append(Path(_sp) / "torch" / "lib")
    for _d in _dirs:
        if _d.is_dir():
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(str(_d))
                except OSError:
                    pass
            if str(_d) not in os.environ.get("PATH", ""):
                os.environ["PATH"] = str(_d) + os.pathsep + os.environ.get("PATH", "")

# PyQt6 ve uygulama modülleri DLL düzeltmesinden sonra import edilmeli
# pylint: disable=wrong-import-position
from PyQt6.QtWidgets import QApplication  # noqa: E402
from ui.main_window import AnaEkran  # noqa: E402


def main():
    """Uygulamayı başlatır ve ana pencereyi tam ekran açar."""
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    pencere = AnaEkran()
    pencere.showFullScreen()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
