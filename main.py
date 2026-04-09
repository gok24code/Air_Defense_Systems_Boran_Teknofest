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
import sys

# Windows CUDA DLL düzeltmesi (PyQt6'dan ÖNCE)
if sys.platform == "win32":
    import os
    from pathlib import Path
    import importlib.util, site, ctypes
    dirs = []
    try:
        spec = importlib.util.find_spec("torch")
        if spec and spec.origin:
            dirs.append(Path(spec.origin).parent / "lib")
    except Exception: pass
    for sp in getattr(site, "getsitepackages", lambda: [])():
        dirs.append(Path(sp) / "torch" / "lib")
    for d in dirs:
        if d.is_dir():
            if hasattr(os, "add_dll_directory"):
                try: os.add_dll_directory(str(d))
                except OSError: pass
            if str(d) not in os.environ.get("PATH", ""):
                os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QIcon
from ui.main_window import AnaEkran


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    pencere = AnaEkran()
    pencere.showFullScreen()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
