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
import cv2  # pylint: disable=import-outside-toplevel

# PyQt6 ve uygulama modulleri DLL duzeltmesinden sonra import edilmeli
# pylint: disable=wrong-import-position
from PyQt6.QtWidgets import QApplication  # noqa: E402
from ui.main_window import AnaEkran  # noqa: E402
from ui.model_downloader import model_hazirla_gui  # noqa: E402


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


def _macos_hazirla():
    """
    macOS'ta torch/ultralytics importundan once cagrilmali.
    - MPS'te desteklenmeyen nadir bir operator olursa cokmek yerine CPU'ya duser.
    - OpenCV thread havuzu: varsayilan tum cekirdekler (M5'te 10); kucuk ROI
      islemleri icin bu kadar thread hiz kazandirmadan uyanma/isi uretiyor.
    """
    if sys.platform != "darwin":
        return
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    cv2.setNumThreads(4)


def _macos_app_nap_kapat():
    """
    Pencere arkada/ortulu kaldiginda macOS App Nap, QTimer'lari kisip 60 Hz
    kontrol dongusunu (PID + seri gonderim) yavaslatabilir. pyobjc kuruluysa
    App Nap bu surec icin kapatilir (sistem uykusu engellenmez).
    Donen nesne tutulmali; birakilirsa aktivite sona erer.
    """
    if sys.platform != "darwin":
        return None
    try:
        from Foundation import (  # pylint: disable=import-outside-toplevel
            NSProcessInfo, NSActivityUserInitiatedAllowingIdleSystemSleep,
        )
    except ImportError:
        print("[MACOS] pyobjc yok - App Nap acik kalabilir "
              "(pip install pyobjc-framework-Cocoa)", flush=True)
        return None
    return NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
        NSActivityUserInitiatedAllowingIdleSystemSleep, "BORAN takip/kontrol dongusu")


_windows_cuda_dll_hazirla()
_macos_hazirla()


def main():
    """Uygulamayi baslatir, gerekirse R2'den modeli indirir ve ana pencereyi acar."""
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app._app_nap_aktivite = _macos_app_nap_kapat()  # pylint: disable=protected-access
    model_hazirla_gui()
    pencere = AnaEkran()
    pencere.showFullScreen()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
