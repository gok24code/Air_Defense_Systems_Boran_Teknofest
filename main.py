"""
Teknofest Hava Savunma Sistemi - Giris Noktasi
Moduler yapi:
    core/           -> Sabitler, veri modelleri
    detection/      -> HSV + YOLO + Hibrit algilayici
    tracking/       -> Kalman + PID + Takip motoru
    communication/  -> Arduino seri haberlesme
    ui/             -> Tum Qt widget'lari
    utils/          -> Simulasyon, performans log
"""
import ctypes
import importlib.util
import os
import site
import sys
from pathlib import Path


def _windows_cuda_dll_hazirla():
    """Torch CUDA DLL dizinini PyQt/ultralytics importlarindan once hazirla."""
    if sys.platform != "win32":
        return

    adaylar = []
    try:
        spec = importlib.util.find_spec("torch")
        if spec and spec.origin:
            adaylar.append(Path(spec.origin).parent / "lib")
    except (ImportError, ValueError):
        pass

    py_base = Path(sys.executable).resolve().parent
    adaylar.append(py_base / "Lib" / "site-packages" / "torch" / "lib")
    for sp in getattr(site, "getsitepackages", lambda: [])():
        adaylar.append(Path(sp) / "torch" / "lib")
    try:
        adaylar.append(Path(site.getusersitepackages()) / "torch" / "lib")
    except AttributeError:
        pass

    torch_lib = None
    for yol in adaylar:
        if yol.is_dir() and (yol / "c10.dll").exists():
            torch_lib = yol
            break
    if torch_lib is None:
        return

    if hasattr(os, "add_dll_directory"):
        try:
            os.add_dll_directory(str(torch_lib))
        except OSError:
            pass
    if str(torch_lib) not in os.environ.get("PATH", ""):
        os.environ["PATH"] = str(torch_lib) + os.pathsep + os.environ.get("PATH", "")

    for dll in ("cudart64_12.dll", "c10.dll", "torch_cpu.dll", "torch_cuda.dll"):
        dll_path = torch_lib / dll
        if dll_path.exists():
            try:
                ctypes.CDLL(str(dll_path))
            except OSError:
                pass
    print(f"[DLL] CUDA DLL'leri on-yuklendi: {torch_lib}", flush=True)


_windows_cuda_dll_hazirla()

# PyQt6 ve uygulama modulleri DLL duzeltmesinden sonra import edilmeli
# pylint: disable=wrong-import-position
from PyQt6.QtWidgets import QApplication  # noqa: E402
from ui.main_window import AnaEkran  # noqa: E402


def main():
    """Uygulamayi baslatir ve ana pencereyi tam ekran acar."""
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    pencere = AnaEkran()
    pencere.showFullScreen()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
