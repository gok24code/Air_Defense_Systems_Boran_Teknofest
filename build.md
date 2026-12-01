# BORAN — Build ve Paketleme Rehberi

Bu rehber, BORAN uygulamasının **macOS**, **Windows** ve **Linux** için kurulum paketi olarak nasıl derleneceğini adım adım anlatır.

> **Önemli Kural:** PyInstaller çapraz derleme (cross-compile) yapmaz.
> - macOS `.app` / `.dmg` → **macOS** üzerinde derlenir
> - Windows `.exe` / kurulum sihirbazı → **Windows** üzerinde derlenir
> - Linux paketi → **Linux** üzerinde derlenir

---

## 0. Build Almadan Önce (Tüm Platformlar)

1. **`.env` dosyasını hazırla** (repo kökünde):
   ```bash
   cp .env.example .env
   ```
   İçine kendi Cloudflare R2 bilgilerini doldur:
   ```env
   BORAN_R2_ACCOUNT_ID=...
   BORAN_R2_BUCKET=boran-storage
   BORAN_R2_ACCESS_KEY_ID=...
   BORAN_R2_SECRET_ACCESS_KEY=...
   ```
   *(Not: `.env` dosyası `.gitignore` içindedir, GitHub'a asla gönderilmez. Derleme sırasında `deploy/boran.spec` bu bilgileri otomatik okuyup uygulamanın içine gömer.)*

2. **Proje bağımlılıklarının kurulu olduğu Python ortamını aktif et:**
   - **macOS / Linux:** `source .venv/bin/activate` *(sanal ortam kullanıyorsan)*
   - **Windows (PowerShell):** `.\.venv\Scripts\Activate.ps1`

3. **Bağımlılıklar henüz kurulu değilse** önce kurulum scriptini çalıştır:
   ```bash
   python install.py
   ```
   PyInstaller, o an aktif olan Python ortamındaki `PyQt6`, `opencv-python`, `torch`, `ultralytics`, `pyserial` kütüphanelerini paketler.

---

## 1. macOS Build (`.app` + `.dmg`)

Repo kökünde terminali aç ve çalıştır:
```bash
chmod +x deploy/build_macos.sh
./deploy/build_macos.sh
```

### Ne Yapar?
1. `pyinstaller` kurulu değilse otomatik kurar.
2. `deploy/boran.spec` ile `.env` içindeki R2 ayarlarını gömerek **`dist/BORAN.app`** uygulamasını derler (`NSCameraUsageDescription` kamera izni dahildir).
3. `hdiutil` ile sürükle-bırak kurulum imajı oluşturur: **`deploy/output/BORAN-macOS.dmg`**.

### Başka Bir Mac'te İlk Açılış Notu
Uygulama Apple Developer sertifikasıyla imzalanmadığı için başka bir Mac'te ilk açılışta *"Geliştirici doğrulanamadı"* uyarısı çıkabilir:
- Uygulamaya **Sağ Tık → Aç** (veya *Sistem Ayarları → Gizlilik ve Güvenlik → Yine de Aç*), veya
- Terminalde karantina bayrağını kaldır:
  ```bash
  xattr -cr /Applications/BORAN.app
  ```

---

## 2. Windows Build (`.exe` + Kurulum Sihirbazı)

1. Kurulum sihirbazı (`Setup.exe`) üretmek için **[Inno Setup 6](https://jrsoftware.org/isinfo.php)** kur.
2. **GPU / CPU seçimi:**
   - NVIDIA GPU'lu makineler için derlerken ortamda **CUDA'lı PyTorch** (`python install.py` NVIDIA GPU varsa otomatik kurar) bulunmalıdır.
   - GPU'suz makineler için hafif paket istiyorsan CPU-only PyTorch ortamında derle.
3. Repo kökünde `.env` dosyanın olduğundan emin ol ve PowerShell'de çalıştır:
   ```powershell
   .\deploy\build_windows.ps1
   ```
   *(Script çalıştırma izni hatası alırsan: `powershell -ExecutionPolicy Bypass -File .\deploy\build_windows.ps1`)*

### Çıktılar
- Taşınabilir uygulama klasörü: `dist\BORAN\BORAN.exe`
- Kurulum sihirbazı: **`deploy\output\BORAN-Windows-Setup.exe`**
  - Varsayılan kurulum yolu: `C:\Users\<Kullanici>\AppData\Local\Programs\BORAN`
  - Kullanıcı kurulum sırasında klasörü değiştirebilir ve masaüstü kısayolu oluşturabilir.
  - Yönetici (Admin) izni gerektirmez.

---

## 3. Linux Build (`.tar.gz` + `install.sh`)

Repo kökünde çalıştır:
```bash
chmod +x deploy/build_linux.sh
./deploy/build_linux.sh
```

### Çıktı
- **`deploy/output/BORAN-Linux.tar.gz`**
- Kullanıcı arşivi çıkarıp `./install.sh` çalıştırdığında kurulum klasörünü seçebilir ve uygulama menüsü + masaüstü için `.desktop` kısayolu otomatik oluşturulur.

---

## 4. Build Sonrası Doğrulama Kontrol Listesi

1. **R2 ayarlarının gömüldüğünü doğrula:** Derleme çıktısında şu satır görünmelidir:
   ```text
   [BUILD BILGI] R2 ayarlari paket icine gomuldu (... alan, anahtarlar gizlendi).
   ```
2. **R2 model indirmeyi test et:**
   - `~/Documents/BORAN/weights/best.pt` dosyasını geçici olarak başka bir klasöre taşı.
   - Derlenen `BORAN.app` / `BORAN.exe` uygulamasını aç.
   - Açılışta model indirme penceresinin çıkıp R2'den `models/best.pt` dosyasını otomatik indirdiğini doğrula.
3. **Performans logunu ve veri dizinini kontrol et:**
   - Tüm kullanıcı verileri kurulum klasöründen bağımsız olarak `~/Documents/BORAN/` altında saklanır:
     - `Documents/BORAN/weights/best.pt`
     - `Documents/BORAN/config/kalibrasyon.json`
     - `Documents/BORAN/logs/perflog.json` (her 5 dakikada bir güncellenir, max 5 kayıt sonrası sıfırlanır)
   - R2 bucket içinde işletim sistemine göre şu klasörlere yazılır:
     - `perflogs/macos/<cihaz>/perflog.json`
     - `perflogs/windows/<cihaz>/perflog.json`
     - `perflogs/linux/<cihaz>/perflog.json`
