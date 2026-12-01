"""
BORAN — Otomatik kurulum scripti.

Calistir:
    python install.py

Ne yapar:
    1. requirements.txt icindeki temel bagimliliklari kurar (PyQt6, opencv, numpy, pyserial)
    2. NVIDIA GPU var mi diye bakar (nvidia-smi) -- varsa CUDA'li torch/torchvision (cu126)
       kurar, yoksa CPU-only surumu kurar
    3. ultralytics (YOLO) kurar
    4. weights/best.pt var mi ve YOLO modeli gercekten yukleniyor mu dogrular, GPU'nun
       kullanilip kullanilmadigini raporlar

Bu adimlarin hicbiri "opsiyonel" degildir — hepsi otomatik yapilir ki GPU'nun
CPU-only torch ile sessizce devre disi kalmasi gibi durumlar bir daha gozden kacmasin.
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TORCH_CUDA_INDEX = "https://download.pytorch.org/whl/cu126"


def calistir(cmd: list[str]) -> None:
    print(f"\n$ {' '.join(cmd)}")
    subprocess.run(cmd, check=True)


def nvidia_gpu_var_mi() -> bool:
    if shutil.which("nvidia-smi") is None:
        return False
    try:
        sonuc = subprocess.run(["nvidia-smi"], capture_output=True, timeout=10)
        return sonuc.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def kur():
    py = sys.executable

    print("== 1/3: Temel bagimliliklar (requirements.txt) ==")
    calistir([py, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")])

    print("\n== 2/3: PyTorch ==")
    if nvidia_gpu_var_mi():
        print("[KURULUM] NVIDIA GPU bulundu -> CUDA'li torch/torchvision kuruluyor (cu126)")
        # --force-reinstall SART: pip, onceden kurulu CPU-only torchvision'i
        # (ornegin "0.28.0") surum numarasi acisindan cu126 build'iyle
        # (ornegin "0.28.0+cu126") "zaten karsilaniyor" sanip atlayabiliyor.
        # Sonuc: torch CUDA'li, torchvision CPU-only kalir -> torchvision'in
        # CUDA'da derlenmemis olan NMS (non-max suppression) operatoru YOLO
        # cikariminda sessizce patlar ve HER ZAMAN 0 tespit doner (try/except
        # ile yutulur, konsola hata basar ama arayuzde hicbir sey gorunmez).
        calistir([py, "-m", "pip", "install", "--force-reinstall",
                   "torch", "torchvision", "--index-url", TORCH_CUDA_INDEX])
    else:
        # macOS'ta PyPI'daki standart torch MPS (Apple GPU) destegiyle gelir.
        print("[KURULUM] NVIDIA GPU bulunamadi -> standart torch/torchvision kuruluyor"
              + (" (macOS: MPS destekli)" if sys.platform == "darwin" else " (CPU)"))
        calistir([py, "-m", "pip", "install", "torch", "torchvision"])

    print("\n== 3/3: ultralytics (YOLO) ==")
    calistir([py, "-m", "pip", "install", "ultralytics"])


def model_hazirla():
    print("\n== 4/4: YOLO Modeli (Documents/BORAN/weights/best.pt) ==")
    from core.config import r2_ayarlarini_yukle
    from core.paths import model_dosya_yolu, yerel_verileri_goc_et
    from utils.r2_sync import model_indir_otomatik

    yerel_verileri_goc_et()
    hedef = model_dosya_yolu()
    if hedef.is_file() and hedef.stat().st_size > 0:
        print(f"[MODEL] Hazir: {hedef}")
        return

    ayarlar = r2_ayarlarini_yukle()
    if not ayarlar.model_kaynagi_hazir:
        print(f"[UYARI] {hedef} bulunamadi ve R2 API / model_url tanimli degil.")
        print("        ~/Documents/BORAN/config/r2_config.json icine R2 API bilgilerini ekleyebilirsiniz.")
        return

    print(f"[MODEL] R2'den indiriliyor -> {hedef}")
    son_yuzde = [-1]

    def _ilerleme(indirilen: int, toplam: int):
        if toplam > 0:
            yuzde = int((indirilen / toplam) * 100)
            if yuzde >= son_yuzde[0] + 10 or yuzde == 100:
                son_yuzde[0] = yuzde
                print(f"  %{yuzde:3d} ({indirilen / 1048576:.1f} / {toplam / 1048576:.1f} MB)", flush=True)

    ok, mesaj = model_indir_otomatik(hedef, ayarlar, ilerleme_cb=_ilerleme)
    print(f"[MODEL] {mesaj}")


def dogrula():
    print("\n== DOGRULAMA ==")
    from core.paths import model_dosya_yolu

    weights = model_dosya_yolu()
    if not weights.exists():
        print(f"[UYARI] {weights} bulunamadi - YOLO modeli yuklenemeyecek, HSV-only modda calisilacak.")
        return

    try:
        import torch
    except ImportError:
        print("[HATA] torch import edilemedi — kurulum basarisiz olmus olabilir.")
        return

    cuda_ok = torch.cuda.is_available()
    mps_ok = sys.platform == "darwin" and torch.backends.mps.is_available()
    if cuda_ok:
        print(f"[DOGRULAMA] torch {torch.__version__} | CUDA: VAR - {torch.cuda.get_device_name(0)}")
    elif mps_ok:
        print(f"[DOGRULAMA] torch {torch.__version__} | Apple MPS: VAR - YOLO GPU'da (FP16) calisacak")
    elif sys.platform == "darwin":
        print(f"[DOGRULAMA] torch {torch.__version__} | MPS: YOK - CPU modunda calisacak (isinma beklenir)")
    else:
        print(f"[DOGRULAMA] torch {torch.__version__} | CUDA: YOK - CPU modunda calisacak (yavas olabilir)")
        if nvidia_gpu_var_mi():
            print("[UYARI] NVIDIA GPU tespit edildi ama torch CUDA'yi gormuyor - CPU-only build kurulmus olabilir.")

    try:
        from ultralytics import YOLO
        YOLO(str(weights))
        print(f"[DOGRULAMA] YOLO modeli basariyla yuklendi: {weights}")
    except Exception as e:
        print(f"[HATA] YOLO modeli yuklenemedi: {e}")


if __name__ == "__main__":
    kur()
    model_hazirla()
    dogrula()
    print("\nKurulum tamamlandi.")
