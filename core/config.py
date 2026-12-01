"""
BORAN — Cloudflare R2 (Direkt S3 API veya Worker) ve performans log yapilandirmasi.

Oncelik sirasi (en yuksekten en dusuge):
    1. Ortam degiskenleri (BORAN_R2_ACCOUNT_ID, BORAN_R2_BUCKET, ...)
    2. Repo kokundeki .env dosyasi (gelistirme modunda otomatik okunur, .gitignore'dadir)
    3. ~/Documents/BORAN/config/r2_config.json (kullanici ozel ayari)
    4. Paket/proje kokundeki gomulu r2_config.json (derleme aninda otomatik gomulur)
    5. Bu dosyadaki varsayilan sabitler

ONEMLI: Git gecmisine anahtar dusmemesi icin anahtarlari koda degil environment
veya .gitignore icindeki r2_config.json dosyasina yazman onerilir.
"""
import json
import os
from dataclasses import dataclass
from pathlib import Path

from core.paths import proje_koku, r2_config_dosya_yolu

# ── 1) Direkt Cloudflare R2 S3 API ayarlari (onerilen — Worker gerektirmez) ──
# Cloudflare Dashboard -> R2 -> Manage R2 API Tokens -> sadece bu bucket'a
# "Object Read & Write" yetkili token olustur.
VARSAYILAN_R2_ACCOUNT_ID = ""          # Ornek: "a1b2c3d4e5f6..."
VARSAYILAN_R2_ENDPOINT = ""            # Bos birakilirsa https://<account_id>.r2.cloudflarestorage.com
VARSAYILAN_R2_BUCKET = ""              # Ornek: "boran-storage"
VARSAYILAN_R2_ACCESS_KEY_ID = ""
VARSAYILAN_R2_SECRET_ACCESS_KEY = ""
VARSAYILAN_R2_MODEL_KEY = "models/best.pt"
VARSAYILAN_R2_PERFLOG_PREFIX = "perflogs"  # -> perflogs/<windows|macos|linux>/<cihaz>/perflog.json

# ── 2) Opsiyonel alternatif: Public URL veya Cloudflare Worker ──
VARSAYILAN_R2_MODEL_URL = ""
VARSAYILAN_R2_WORKER_URL = ""
VARSAYILAN_R2_UPLOAD_TOKEN = ""

# ── Performans log periyodu ve kayit siniri ──
VARSAYILAN_PERFLOG_PERIYOT_SN = 300    # 5 dakika
VARSAYILAN_PERFLOG_MAX_KAYIT = 5       # Tek JSON objesinde max 5 kayit, sonra sifirla


@dataclass(frozen=True)
class R2Ayarlari:
    # Direkt R2 S3 API
    account_id: str
    endpoint: str
    bucket: str
    access_key_id: str
    secret_access_key: str
    model_key: str
    perflog_prefix: str
    # Opsiyonel Worker / Public URL
    model_url: str
    worker_url: str
    upload_token: str
    # Perflog zamanlama
    perflog_periyot_sn: int
    perflog_max_kayit: int
    indirme_zaman_asimi_sn: int = 120
    yukleme_zaman_asimi_sn: int = 15

    @property
    def etkin_endpoint(self) -> str:
        if self.endpoint:
            return self.endpoint.rstrip("/")
        if self.account_id:
            return f"https://{self.account_id}.r2.cloudflarestorage.com"
        return ""

    @property
    def s3_api_hazir(self) -> bool:
        return bool(
            self.etkin_endpoint
            and self.bucket
            and self.access_key_id
            and self.secret_access_key
        )

    @property
    def model_kaynagi_hazir(self) -> bool:
        return bool((self.s3_api_hazir and self.model_key) or self.model_url)

    @property
    def perflog_hedefi_hazir(self) -> bool:
        return bool(self.s3_api_hazir or self.worker_url)


def _dotenv_oku(yol: Path) -> dict:
    """Repo kokunde .env dosyasi varsa KEY=VALUE satirlarini okur."""
    sonuc = {}
    if not yol.is_file():
        return sonuc
    try:
        for satir in yol.read_text(encoding="utf-8").splitlines():
            s = satir.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            sonuc[k.strip()] = v.strip().strip('"').strip("'")
    except OSError as e:
        print(f"[CONFIG] {yol} okunamadi: {e}", flush=True)
    return sonuc


def _tek_json_oku(yol: Path) -> dict:
    if not yol.is_file():
        return {}
    try:
        with open(yol, "r", encoding="utf-8") as f:
            veri = json.load(f)
            return veri if isinstance(veri, dict) else {}
    except (OSError, ValueError) as e:
        print(f"[CONFIG] {yol} okunamadi: {e}", flush=True)
        return {}


def _json_dosyasi_oku() -> dict:
    """
    Once paket/proje kokundeki gomulu r2_config.json dosyasini,
    ardindan kullanicinin ~/Documents/BORAN/config/r2_config.json dosyasini
    okuyup birlestirir (kullanici dosyasi gomulu olani ezer).
    """
    birlesik = _tek_json_oku(proje_koku() / "r2_config.json")
    kullanici = _tek_json_oku(r2_config_dosya_yolu())
    for k, v in kullanici.items():
        if v is not None and str(v).strip() != "":
            birlesik[k] = v
    return birlesik


def _str_ayari(env_adi: str, dotenv_veri: dict, dosya_veri: dict, anahtar: str, varsayilan: str) -> str:
    deger = os.environ.get(env_adi)
    if deger is None or not deger.strip():
        deger = dotenv_veri.get(env_adi)
    if deger is None or not str(deger).strip():
        deger = dosya_veri.get(anahtar)
    if deger is None or not str(deger).strip():
        deger = varsayilan
    return str(deger).strip()


def _int_ayari(
    env_adi: str,
    dotenv_veri: dict,
    dosya_veri: dict,
    anahtar: str,
    varsayilan: int,
    alt_sinir: int = 1,
) -> int:
    ham = os.environ.get(env_adi)
    if ham is None or not ham.strip():
        ham = dotenv_veri.get(env_adi)
    if ham is None or not str(ham).strip():
        ham = dosya_veri.get(anahtar)
    if ham is None:
        return varsayilan
    try:
        return max(alt_sinir, int(ham))
    except (TypeError, ValueError):
        return varsayilan


def r2_ayarlarini_yukle() -> R2Ayarlari:
    """Aktif R2 (direkt S3 API veya Worker) ve perflog ayarlarini yukler."""
    dotenv_veri = _dotenv_oku(proje_koku() / ".env")
    dosya = _json_dosyasi_oku()

    return R2Ayarlari(
        account_id=_str_ayari("BORAN_R2_ACCOUNT_ID", dotenv_veri, dosya, "r2_account_id", VARSAYILAN_R2_ACCOUNT_ID),
        endpoint=_str_ayari("BORAN_R2_ENDPOINT", dotenv_veri, dosya, "r2_endpoint", VARSAYILAN_R2_ENDPOINT),
        bucket=_str_ayari("BORAN_R2_BUCKET", dotenv_veri, dosya, "r2_bucket", VARSAYILAN_R2_BUCKET),
        access_key_id=_str_ayari(
            "BORAN_R2_ACCESS_KEY_ID", dotenv_veri, dosya, "r2_access_key_id", VARSAYILAN_R2_ACCESS_KEY_ID
        ),
        secret_access_key=_str_ayari(
            "BORAN_R2_SECRET_ACCESS_KEY",
            dotenv_veri,
            dosya,
            "r2_secret_access_key",
            VARSAYILAN_R2_SECRET_ACCESS_KEY,
        ),
        model_key=_str_ayari(
            "BORAN_R2_MODEL_KEY", dotenv_veri, dosya, "r2_model_key", VARSAYILAN_R2_MODEL_KEY
        ).lstrip("/"),
        perflog_prefix=_str_ayari(
            "BORAN_R2_PERFLOG_PREFIX", dotenv_veri, dosya, "r2_perflog_prefix", VARSAYILAN_R2_PERFLOG_PREFIX
        ).strip("/"),
        model_url=_str_ayari("BORAN_R2_MODEL_URL", dotenv_veri, dosya, "model_url", VARSAYILAN_R2_MODEL_URL),
        worker_url=_str_ayari("BORAN_R2_WORKER_URL", dotenv_veri, dosya, "worker_url", VARSAYILAN_R2_WORKER_URL),
        upload_token=_str_ayari(
            "BORAN_R2_UPLOAD_TOKEN", dotenv_veri, dosya, "upload_token", VARSAYILAN_R2_UPLOAD_TOKEN
        ),
        perflog_periyot_sn=_int_ayari(
            "BORAN_PERFLOG_PERIYOT_SN", dotenv_veri, dosya, "perflog_periyot_sn",
            VARSAYILAN_PERFLOG_PERIYOT_SN, alt_sinir=10,
        ),
        perflog_max_kayit=_int_ayari(
            "BORAN_PERFLOG_MAX_KAYIT", dotenv_veri, dosya, "perflog_max_kayit",
            VARSAYILAN_PERFLOG_MAX_KAYIT, alt_sinir=1,
        ),
    )
