"""
BORAN — Cloudflare R2 model indirme ve performans log senkronizasyonu.

Desteklenen modlar:
  1. Direkt Cloudflare R2 S3 API (AWS SigV4 — saf Python, boto3 gerekmez)
     - Model  : GET <endpoint>/<bucket>/<r2_model_key>  (varsayilan: models/best.pt)
     - Perflog: PUT <endpoint>/<bucket>/perflogs/<windows|macos|linux>/<cihaz>/perflog.json
  2. Alternatif Public URL / Cloudflare Worker modu
"""
import hashlib
import hmac
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

from core.config import R2Ayarlari
from core.paths import cihaz_kimligi, platform_klasor_adi

USER_AGENT = "BORAN-Client/1.0"
R2_REGION = "auto"
R2_SERVICE = "s3"
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()

IlerlemeCallback = Callable[[int, int], None]


def _hmac_sha256(anahtar: bytes, mesaj: str) -> bytes:
    return hmac.new(anahtar, mesaj.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_imzalama_anahtari(secret_key: str, date_stamp: str, region: str = R2_REGION, service: str = R2_SERVICE) -> bytes:
    k_date = _hmac_sha256(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    return _hmac_sha256(k_service, "aws4_request")


def _canonical_uri_olustur(bucket: str, object_key: str) -> str:
    parcalar = [bucket.strip("/")] + [p for p in object_key.lstrip("/").split("/") if p]
    kodlu = "/".join(urllib.parse.quote(p, safe="-_.~") for p in parcalar)
    return "/" + kodlu


def r2_s3_istek_hazirla(
    metod: str,
    ayarlar: R2Ayarlari,
    object_key: str,
    govde: bytes = b"",
    content_type: Optional[str] = None,
    zaman_utc: Optional[datetime] = None,
) -> Tuple[str, Dict[str, str]]:
    """
    Cloudflare R2 S3 uyumlu endpoint icin AWS Signature Version 4 (SigV4)
    imzali URL ve HTTP basliklarini uretir.
    """
    endpoint = ayarlar.etkin_endpoint
    parsed = urllib.parse.urlparse(endpoint)
    host = parsed.netloc
    canonical_uri = _canonical_uri_olustur(ayarlar.bucket, object_key)
    tam_url = f"{parsed.scheme}://{host}{canonical_uri}"

    simdi = (zaman_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    amz_date = simdi.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = simdi.strftime("%Y%m%d")

    payload_hash = hashlib.sha256(govde).hexdigest() if govde else EMPTY_SHA256

    imzali_map = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    sirali_anahtarlar = sorted(imzali_map.keys())
    canonical_headers = "".join(f"{k}:{imzali_map[k]}\n" for k in sirali_anahtarlar)
    signed_headers = ";".join(sirali_anahtarlar)

    canonical_request = "\n".join([
        metod.upper(),
        canonical_uri,
        "",  # canonical query string
        canonical_headers,
        signed_headers,
        payload_hash,
    ])

    credential_scope = f"{date_stamp}/{R2_REGION}/{R2_SERVICE}/aws4_request"
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256",
        amz_date,
        credential_scope,
        hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
    ])

    imza_anahtari = _sigv4_imzalama_anahtari(ayarlar.secret_access_key, date_stamp)
    imza = hmac.new(imza_anahtari, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    authorization = (
        f"AWS4-HMAC-SHA256 Credential={ayarlar.access_key_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={imza}"
    )

    basliklar = {
        "Host": host,
        "User-Agent": USER_AGENT,
        "x-amz-date": amz_date,
        "x-amz-content-sha256": payload_hash,
        "Authorization": authorization,
    }
    if content_type:
        basliklar["Content-Type"] = content_type

    return tam_url, basliklar


def perflog_r2_nesne_anahtari(ayarlar: R2Ayarlari) -> str:
    """
    Isletim sistemine gore ayri klasor + cihaz bazli perflog.json yolu:
        perflogs/windows/<cihaz>/perflog.json
        perflogs/macos/<cihaz>/perflog.json
        perflogs/linux/<cihaz>/perflog.json
    """
    prefix = ayarlar.perflog_prefix.strip("/")
    parcalar = [p for p in (prefix, platform_klasor_adi(), cihaz_kimligi(), "perflog.json") if p]
    return "/".join(parcalar)


def _http_hatasi_ozetle(err: urllib.error.HTTPError) -> str:
    try:
        detay = err.read(300).decode("utf-8", errors="replace").strip().replace("\n", " ")
    except Exception:
        detay = ""
    return f"HTTP {err.code} {err.reason}" + (f" ({detay})" if detay else "")


def _akistan_dosya_indir(
    hedef_yol: Path,
    istek: urllib.request.Request,
    ilerleme_cb: Optional[IlerlemeCallback] = None,
    iptal_kontrol: Optional[Callable[[], bool]] = None,
    zaman_asimi: int = 120,
) -> Tuple[bool, str]:
    hedef_yol.parent.mkdir(parents=True, exist_ok=True)
    gecici_yol = hedef_yol.with_suffix(hedef_yol.suffix + ".part")

    try:
        with urllib.request.urlopen(istek, timeout=zaman_asimi) as yanit:
            toplam_str = yanit.headers.get("Content-Length")
            toplam = int(toplam_str) if (toplam_str and toplam_str.isdigit()) else 0
            indirilen = 0
            blok = 256 * 1024  # 256 KB

            with open(gecici_yol, "wb") as f:
                while True:
                    if iptal_kontrol and iptal_kontrol():
                        raise InterruptedError("Kullanici tarafindan iptal edildi")
                    parca = yanit.read(blok)
                    if not parca:
                        break
                    f.write(parca)
                    indirilen += len(parca)
                    if ilerleme_cb:
                        ilerleme_cb(indirilen, toplam)

        if gecici_yol.stat().st_size == 0:
            gecici_yol.unlink(missing_ok=True)
            return False, "Indirilen model dosyasi bos"

        os.replace(gecici_yol, hedef_yol)
        return True, f"Model indirildi: {hedef_yol}"

    except InterruptedError as e:
        gecici_yol.unlink(missing_ok=True)
        return False, str(e)
    except urllib.error.HTTPError as e:
        gecici_yol.unlink(missing_ok=True)
        return False, f"Model indirilemedi: {_http_hatasi_ozetle(e)}"
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        gecici_yol.unlink(missing_ok=True)
        return False, f"Model indirilemedi: {e}"


def model_indir(
    hedef_yol: Path,
    url: str,
    ilerleme_cb: Optional[IlerlemeCallback] = None,
    iptal_kontrol: Optional[Callable[[], bool]] = None,
    zaman_asimi: int = 120,
) -> Tuple[bool, str]:
    """Dogrudan public URL / Worker uzerinden tek sabit YOLO modelini (.pt) indirir."""
    if not url:
        return False, "R2 model URL tanimli degil"

    istek = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT},
        method="GET",
    )
    return _akistan_dosya_indir(hedef_yol, istek, ilerleme_cb, iptal_kontrol, zaman_asimi)


def model_indir_r2_api(
    hedef_yol: Path,
    ayarlar: R2Ayarlari,
    ilerleme_cb: Optional[IlerlemeCallback] = None,
    iptal_kontrol: Optional[Callable[[], bool]] = None,
) -> Tuple[bool, str]:
    """Direkt Cloudflare R2 S3 API (SigV4) uzerinden tek sabit model dosyasini indirir."""
    if not ayarlar.s3_api_hazir:
        return False, "R2 S3 API bilgileri eksik"
    if not ayarlar.model_key:
        return False, "R2 model anahtari (r2_model_key) tanimli degil"

    url, basliklar = r2_s3_istek_hazirla("GET", ayarlar, ayarlar.model_key)
    istek = urllib.request.Request(url, headers=basliklar, method="GET")
    return _akistan_dosya_indir(
        hedef_yol, istek, ilerleme_cb, iptal_kontrol, ayarlar.indirme_zaman_asimi_sn
    )


def model_indir_otomatik(
    hedef_yol: Path,
    ayarlar: R2Ayarlari,
    ilerleme_cb: Optional[IlerlemeCallback] = None,
    iptal_kontrol: Optional[Callable[[], bool]] = None,
) -> Tuple[bool, str]:
    """
    Ayarli yonteme gore modeli indirir:
      1. Direkt R2 S3 API hazirsa R2 API'den ceker.
      2. Degilse model_url (public URL / Worker) uzerinden ceker.
    """
    if ayarlar.s3_api_hazir and ayarlar.model_key:
        return model_indir_r2_api(hedef_yol, ayarlar, ilerleme_cb, iptal_kontrol)
    if ayarlar.model_url:
        return model_indir(
            hedef_yol,
            ayarlar.model_url,
            ilerleme_cb=ilerleme_cb,
            iptal_kontrol=iptal_kontrol,
            zaman_asimi=ayarlar.indirme_zaman_asimi_sn,
        )
    return False, "R2 API veya model_url tanimli degil"


def perflog_r2_gonder(payload: dict, ayarlar: R2Ayarlari) -> Tuple[bool, str]:
    """
    Tek JSON objesi halindeki perflog verisini R2'ye gonderir:
      - Direkt R2 S3 API hazirsa:
          PUT <endpoint>/<bucket>/perflogs/<windows|macos|linux>/<cihaz>/perflog.json
      - Aksi halde worker_url tanimliysa:
          POST <worker_url>
    """
    veri_bytes = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

    # 1) Direkt R2 S3 API (SigV4 PUT)
    if ayarlar.s3_api_hazir:
        object_key = perflog_r2_nesne_anahtari(ayarlar)
        url, basliklar = r2_s3_istek_hazirla(
            "PUT",
            ayarlar,
            object_key,
            govde=veri_bytes,
            content_type="application/json; charset=utf-8",
        )
        istek = urllib.request.Request(url, data=veri_bytes, headers=basliklar, method="PUT")
        try:
            with urllib.request.urlopen(istek, timeout=ayarlar.yukleme_zaman_asimi_sn) as yanit:
                durum = getattr(yanit, "status", 200)
                if 200 <= durum < 300:
                    return True, f"R2 API yazildi -> {object_key} (HTTP {durum})"
                return False, f"R2 API yanit kodu: HTTP {durum}"
        except urllib.error.HTTPError as e:
            return False, f"R2 API perflog yazilamadi: {_http_hatasi_ozetle(e)}"
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            return False, f"R2 API perflog yazilamadi: {e}"

    # 2) Fallback: Cloudflare Worker (POST)
    if not ayarlar.worker_url:
        return False, "R2 API veya worker_url tanimli degil (sadece yerel kayit)"

    basliklar = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": USER_AGENT,
        "X-Boran-Platform": platform_klasor_adi(),
        "X-Boran-Device": cihaz_kimligi(),
    }
    if ayarlar.upload_token:
        basliklar["X-Boran-Token"] = ayarlar.upload_token

    istek = urllib.request.Request(
        ayarlar.worker_url,
        data=veri_bytes,
        headers=basliklar,
        method="POST",
    )

    try:
        with urllib.request.urlopen(istek, timeout=ayarlar.yukleme_zaman_asimi_sn) as yanit:
            durum = getattr(yanit, "status", 200)
            if 200 <= durum < 300:
                return True, f"R2 Worker perflog gonderildi (HTTP {durum})"
            return False, f"R2 Worker yanit kodu: HTTP {durum}"
    except urllib.error.HTTPError as e:
        return False, f"R2 Worker perflog gonderilemedi: {_http_hatasi_ozetle(e)}"
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return False, f"R2 Worker perflog gonderilemedi: {e}"
