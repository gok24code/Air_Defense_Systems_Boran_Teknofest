# BORAN — Dağıtım, Cloudflare R2 ve Kurulum Rehberi

## 1. Veri Dizini (`Documents/BORAN`)
Tüm işletim sistemlerinde uygulama verileri kurulum klasöründen ayrı olarak şurada tutulur:
- **macOS / Linux:** `~/Documents/BORAN/`
- **Windows:** `C:\Users\<Kullanici>\Documents\BORAN\`

İçerik:
```text
Documents/BORAN/
├── weights/best.pt          # R2'den otomatik indirilen tek YOLO modeli
├── config/kalibrasyon.json  # Kalibrasyon ayarları
├── config/r2_config.json    # (Opsiyonel) R2 URL / token geçersiz kılma
└── logs/perflog.json        # 5 dk periyotlu, max 5 kayıtlı tek JSON object
```

---

## 2. Cloudflare R2 Kurulumu

### a) R2 Bucket oluştur ve tek modeli yükle
1. Cloudflare Dashboard → **R2** → `boran-storage` (veya kendi adın) bucket oluştur.
2. Bucket içine `models/best.pt` yoluna eğitilmiş tek model dosyanı yükle.
3. **Manage R2 API Tokens** → **Create API Token** → **Object Read & Write** seç, **Apply to specific buckets only** ile sadece bu bucket'ı seçip `Access Key ID` ve `Secret Access Key` al.

### b) Direkt R2 API ile Bağlan (Son Kullanıcıya Sıfır Ayar)
Derleme sırasında (`build_macos.sh` / `build_windows.ps1` / `build_linux.sh`) R2 ayarları **`BORAN.app` / `BORAN.exe` paketinin içine otomatik gömülür** — son kullanıcının hiçbir ayar yapması gerekmez ve anahtarlar Git'e asla girmez.

Derlemeden önce 3 yöntemden birini seçebilirsin:
1. **Terminal ortam değişkenleriyle (veya GitHub Actions Secrets ile):**
   ```bash
   export BORAN_R2_ACCOUNT_ID="CLOUDFLARE_ACCOUNT_ID"
   export BORAN_R2_BUCKET="boran-storage"
   export BORAN_R2_ACCESS_KEY_ID="R2_ACCESS_KEY_ID"
   export BORAN_R2_SECRET_ACCESS_KEY="R2_SECRET_ACCESS_KEY"
   ./deploy/build_macos.sh
   ```
   *(Windows PowerShell'de `$env:BORAN_R2_ACCOUNT_ID="..."` şeklinde)*
2. **Repo köküne `.gitignore`'lu `.env` dosyası koyarak** (aynı `BORAN_R2_*` değişkenleriyle).
3. **Repo köküne `.gitignore`'lu `r2_config.json` dosyası koyarak:**
   ```json
   {
     "r2_account_id": "CLOUDFLARE_ACCOUNT_ID",
     "r2_bucket": "boran-storage",
     "r2_access_key_id": "R2_ACCESS_KEY_ID",
     "r2_secret_access_key": "R2_SECRET_ACCESS_KEY",
     "r2_model_key": "models/best.pt",
     "r2_perflog_prefix": "perflogs",
     "perflog_periyot_sn": 300,
     "perflog_max_kayit": 5
   }
   ```
*(Not: Geliştirme ortamında `python main.py` ile çalışırken de repo kökündeki `r2_config.json` veya `~/Documents/BORAN/config/r2_config.json` otomatik okunur.)*

### c) (Opsiyonel) Ekip Dışı Dağıtım İçin Cloudflare Worker
Uygulamayı ekip dışına dağıtacaksan API anahtarı yerine `deploy/r2-worker/` üzerinden Worker kullanabilirsin:
```bash
cd deploy/r2-worker
npx wrangler login
npx wrangler secret put UPLOAD_TOKEN
npx wrangler deploy
```
Ardından `r2_config.json` içine `model_url`, `worker_url` ve `upload_token` eklemen yeterli.

### d) R2 Bucket içindeki klasör yapısı
Performans logları işletim sistemlerine göre ayrı klasörlerde ve cihaz bazlı saklanır:
```text
boran-storage/
├── models/
│   └── best.pt
└── perflogs/
    ├── windows/<cihaz_adi>/perflog.json
    ├── macos/<cihaz_adi>/perflog.json
    └── linux/<cihaz_adi>/perflog.json
```

---

## 3. Platform Paketlerini Derleme

### macOS (`.app` + `.dmg`)
```bash
chmod +x deploy/build_macos.sh
./deploy/build_macos.sh
```
Çıktı: `dist/BORAN.app` ve `deploy/output/BORAN-macOS.dmg`

### Windows (`.exe` + Inno Setup Kurulum Sihirbazı)
1. GPU varsa `python install.py` ile CUDA'lı PyTorch ortamının hazır olduğundan emin ol.
2. [Inno Setup 6](https://jrsoftware.org/isinfo.php) kuruluysa otomatik kurulum sihirbazı üretilir:
```powershell
.\deploy\build_windows.ps1
```
Çıktı: `deploy\output\BORAN-Windows-Setup.exe`
- Varsayılan kurulum yolu: `C:\Users\<Kullanici>\AppData\Local\Programs\BORAN`
- Kurulum sırasında kullanıcı klasörü değiştirebilir ve masaüstü kısayolu ekleyebilir.

### Linux (`.tar.gz` + `install.sh` + `.desktop` kısayolu)
```bash
chmod +x deploy/build_linux.sh
./deploy/build_linux.sh
```
Çıktı: `deploy/output/BORAN-Linux.tar.gz`
