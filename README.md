# 🛡️ BORAN — Hava Savunma Sistemi Komuta Kontrol Arayüzü - Stabil Sürüm

![Teknofest](https://img.shields.io/badge/Yarışma-TEKNOFEST-red?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.12+-blue?style=for-the-badge&logo=python)
![PyQt6](https://img.shields.io/badge/GUI-PyQt6-brightgreen?style=for-the-badge)
![YOLOv8](https://img.shields.io/badge/AI-YOLOv8-purple?style=for-the-badge)
![OpenCV](https://img.shields.io/badge/Görüntü_İşleme-OpenCV-orange?style=for-the-badge&logo=opencv)
![CUDA](https://img.shields.io/badge/GPU-CUDA_12.6-76B900?style=for-the-badge&logo=nvidia)

**BORAN**, TEKNOFEST Hava Savunma Sistemleri yarışması için geliştirilen, **hibrit yapay zeka destekli** komuta kontrol (C2) yazılımıdır. YOLOv8 derin öğrenme modeli ile HSV renk analizi birleştirilerek, gerçek zamanlı hedef algılama, Kalman filtreli takip, PID kontrollü servo yönlendirme ve otonom ateş doğrulama kabiliyetleri sunulur.

---

## 📋 İçindekiler

- [Temel Özellikler](#-temel-özellikler)
- [Sistem Mimarisi](#️-sistem-mimarisi)
- [Teknik Gereksinimler ve Kurulum](#️-teknik-gereksinimler--kurulum)
- [Kullanım](#-kullanım)
- [Modüller ve Sınıflar](#-modüller-ve-sınıflar)
- [🎯 Algılama Mantığı](#-algılama-mantığı)
- [Konfigürasyon ve Sabitler](#️-konfigürasyon-ve-sabitler)
- [Performans](#-performans)
- [Katkıda Bulunma](#️-katkıda-bulunma)

---

## ✨ Temel Özellikler

### 🤖 Hibrit Algılama (YOLOv8 + HSV)

- **YOLOv8** derin öğrenme modeli ile şekil/nesne bazlı **dost-düşman sınıflandırma** (`dost`, `düşman`)
- **HSV renk uzayı** analizi ile renk bazlı tespit (kırmızı = düşman, mavi/yeşil = dost)
- **Hassas Kilitlenme:** YOLO ile tespit edilen bölge içinde HSV taraması yaparak en hassas noktaya (örneğin balon merkezi) kilitlenme.
- GPU üzerinde **FP16 (half-precision)** çıkarım + `fuse()` katman birleştirme ile optimize performans

### 🎯 Gelişmiş Hedef Takip

- **Kalman Filtresi** — 4 durumlu (x, y, vx, vy) sabit hız modeli ile tahmine dayalı takip
- **EMA (Exponential Moving Average)** düzleştirme — titreşimsiz, pürüzsüz koordinat çıkışı
- **Hız vektörü hesaplama** — son 8 konum geçmişi ile anlık hız ölçümü (piksel/saniye)
- **Kayıp hedef kurtarma** — hedef kaybolduğunda Kalman tahmini ile 8 kareye kadar takip sürdürme
- **Otomatik eşleme** — Kalman tahminine dayalı akıllı hedef-tespit eşlemesi

### 🏆 Hedef Önceliklendirme

Çoklu hedef senaryolarında 5 kriterli ağırlıklı puanlama sistemi:

| Kriter            | Ağırlık | Açıklama                          |
| ----------------- | ------- | --------------------------------- |
| Mesafe Yakınlığı  | %30     | Yakın hedef = daha tehlikeli      |
| Merkez Yakınlığı  | %25     | Nişangaha yakın = öncelikli       |
| Hız/Hareket       | %15     | Hızlı hareket = tehlikeli         |
| Takip Stabilitesi | %15     | Düşük kayıp kare = güvenilir      |
| YOLO Güven Skoru  | %15     | Yüksek güven = güvenilir algılama |

### 🕹️ PID Servo Kontrol

- **PID kontrolcü** (Kp=0.4, Ki=0.02, Kd=0.15) — anti-windup ve çıkış sınırlaması dahil
- **Pan servo:** 0°–135° | **Tilt servo:** -30°–+30°
- Canlı PID katsayı ayarlama (slider ile çalışma anında)
- İki seri port modu: **Açı** (`p-tilt, y-pan`) veya **Delta** (`dx, dy`)

### 🔫 Ateş Doğrulama Sistemi

- **Ölü bölge kontrolü** — hedef merkeze 20px yarıçap içine girdiğinde ateş hazırlığı
- **Zamanlayıcı** — hedef 0.5 saniye boyunca merkezde kalırsa ateş onayı
- Görsel geri bildirim (kilitlenme animasyonu, nişangah renk değişimi)

### 📡 Radar ve HUD

- **135° operasyonel sahayı** kapsayan dairesel radar ekranı
- Dost (mavi) ve düşman (kırmızı) hedefler ayrı renk kodlarıyla işaretli
- **Head-Up Display:** Hedef ID, açı, mesafe, hız, sınıf, güven skoru, tehdit seviyesi
- Gerçek zamanlı FPS, servo pozisyon ve sistem durumu telemetrisi

### 🎥 Kamera ve Görüntü

- **Ayrı thread'te (QThread)** çalışan kamera yakalama — GUI donması önlenir
- **Kamera aynalama** (cv2.flip) — optik düzeltme
- Canlı **HSV maske önizleme** (maskeleme kalitesi kontrolü)
- **Ekran görüntüsü kaydetme** (F5)
- **Tam ekran** (F11) ve çoklu kamera desteği
- HSV eşik değerleri, morfoloji çekirdek boyutu, min/maks alan — çalışma anında ayarlanabilir

### 📊 Performans Loglama

- CSV formatında otomatik performans kaydı
- Kaydedilen metrikler: zaman damgası, FPS, hedef sayısı, kilitli hedef ID, hedef koordinatları, servo açıları, mesafe tahmini

### 🎮 Simülasyon Modu

- Fiziksel donanım olmadan 14 yapay hedef ile test
- Rastgele hareket, boyut ve yön ile gerçekçi senaryo

---

## 🏗️ Sistem Mimarisi

```
┌─────────────────────────────────────────────────────────┐
│                    AnaEkran (QMainWindow)                │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌─────────┐ │
│  │Kamera    │  │Radar     │  │Durum     │  │HSV Ayar │ │
│  │Görünümü  │  │Widget    │  │Paneli    │  │Paneli   │ │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬────┘ │
│       │              │             │              │      │
│  ┌────┴──────────────┴─────────────┴──────────────┴────┐ │
│  │              HedefTakipMotoru                        │ │
│  │  ┌────────────┐ ┌──────────┐ ┌───────────────────┐  │ │
│  │  │KalmanTakip │ │PID       │ │Önceliklendirme    │  │ │
│  │  │(per hedef) │ │Kontrolcü │ │(5 kriter ağırlık) │  │ │
│  │  └────────────┘ └──────────┘ └───────────────────┘  │ │
│  └────────────────────┬────────────────────────────────┘ │
│                       │                                  │
│  ┌────────────────────┴────────────────────────────────┐ │
│  │            HibritAlgilayici (Orkestratör)            │ │
│  │  ┌──────────────┐  ┌──────────────┐  ┌───────────┐  │ │
│  │  │YoloAlgilayici│  │Kırmızı       │  │Renk       │  │ │
│  │  │(YOLOv8+CUDA) │  │Algilayici    │  │Dogrulayici│  │ │
│  │  │FP16 | fuse() │  │(HSV analiz)  │  │(HSV renk) │  │ │
│  │  └──────────────┘  └──────────────┘  └───────────┘  │ │
│  └─────────────────────────────────────────────────────┘ │
│                                                          │
│  ┌─────────────────┐  ┌──────────────┐  ┌────────────┐  │
│  │KameraWorker     │  │Seri Port     │  │Performans  │  │
│  │(QThread)        │  │(Arduino/ESP) │  │Log (CSV)   │  │
│  └─────────────────┘  └──────────────┘  └────────────┘  │
└─────────────────────────────────────────────────────────┘
```

---

## 🛠️ Teknik Gereksinimler & Kurulum

### Yazılım Gereksinimleri

| Bileşen         | Minimum            | Önerilen   |
| --------------- | ------------------ | ---------- |
| Python          | 3.12+              | 3.14       |
| GPU             | CUDA uyumlu NVIDIA | RTX 3050+  |
| CUDA Toolkit    | 12.x               | 12.6       |
| NVIDIA Driver   | 530+               | 590+       |
| İşletim Sistemi | Windows 10/11      | Windows 11 |

### Donanım Gereksinimleri

| Bileşen              | Açıklama                                  |
| -------------------- | ----------------------------------------- |
| **Kamera**           | En az 720p 60fps USB kamera               |
| **GPU**              | NVIDIA CUDA destekli (YOLO çıkarımı için) |
| **Mikrodenetleyici** | Arduino / ESP32 (seri port haberleşme)    |
| **Mekanizma**        | 2 eksenli Pan/Tilt servo düzeneği         |

### Kurulum

**1. Depoyu klonlayın:**

```bash
git clone https://github.com/<kullanici>/Air_Defense_Systems_Boran_Teknofest.git
cd Air_Defense_Systems_Boran_Teknofest
```

**2. Otomatik kurulum scriptini çalıştırın:**

```bash
python install.py
```

Bu script; `requirements.txt` bağımlılıklarını, GPU'yu otomatik tespit ederek doğru PyTorch sürümünü (NVIDIA GPU varsa CUDA `cu126`, yoksa CPU-only) ve `ultralytics`'i kurar, ardından `weights/best.pt`'in gerçekten yüklenip yüklenmediğini ve CUDA'nın kullanılıp kullanılmadığını doğrular. Elle kurmak isterseniz:

```bash
pip install -r requirements.txt
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126   # GPU yoksa --index-url'siz çalıştırın
pip install ultralytics
```

**3. YOLO model dosyasını yerleştirin:**

Eğitilmiş model dosyanızı (`best.pt`) `weights/` klasörüne kopyalayın.

> **Not:** Model dosyası 2 sınıf içermelidir: `dost` ve `düşman` (veya `dusman`).

**4. (Opsiyonel) Logo ikonu:**

`logo.png` dosyasını proje kök dizinine koyarsanız pencere ikonu otomatik yüklenir.

---

## 🚀 Kullanım

### Uygulamayı Başlatma

```bash
python waybetter_uı_air_defence_teknofest.py
```

Uygulama varsayılan olarak **tam ekran** açılır. Çıkış için `Escape` veya pencere kapatma.

### Klavye Kısayolları

| Tuş        | İşlev                  |
| ---------- | ---------------------- |
| **F5**     | Ekran görüntüsü kaydet |
| **F11**    | Tam ekran aç/kapa      |
| **Escape** | Çıkış                  |

### Arayüz Panelleri

- **Kamera Görünümü** — Canlı kamera akışı + HUD overlay (hedef kutuları, nişangah, bilgi etiketleri)
- **Radar Ekranı** — 135° operasyonel saha, hedef konumları, dost/düşman renk kodları
- **Durum Paneli** — Servo açıları, FPS, hedef sayısı, sistem durumu bilgileri
- **HSV Ayar Paneli** — Dockable panel: HSV eşikleri, morfoloji, alan filtreleri (canlı ayarlanır)
- **Maske Önizleme** — HSV maskeleme sonucunun gerçek zamanlı görüntüsü

---

## 📦 Modüller ve Sınıflar

### Veri Yapıları

| Sınıf          | Açıklama                                                                             |
| -------------- | ------------------------------------------------------------------------------------ |
| `Hedef`        | 33 alanlı dataclass — konum, hız, Kalman tahmini, sınıf, güven, öncelik puanı vb.    |
| `HSVAyarlari`  | Canlı ayarlanabilir HSV eşik değerleri (2 kırmızı aralık + mavi + yeşil + morfoloji) |
| `SeriModu`     | Enum — `ACI` (açı gönder), `DELTA` (delta piksel gönder)                             |

### Algılama Katmanı

| Sınıf               | Açıklama                                                                          |
| ------------------- | --------------------------------------------------------------------------------- |
| `KirmiziAlgilayici` | HSV renk uzayında kırmızı nesne tespiti (çift aralık, morfoloji, alan filtreleme) |
| `RenkDogrulayici`   | YOLO tespitlerinin renk sınıfını HSV analizi ile doğrular (kırmızı/mavi/yeşil)    |
| `YoloAlgilayici`    | YOLOv8 modeli — CUDA üzerinde FP16 çıkarım, `fuse()` optimizasyonu, 640px giriş   |
| `HibritAlgilayici`  | **Orkestratör** — YOLO ile gövde tespiti yapar ve gövde içinde HSV ile hassas kilitlenme noktası arar. |

### Takip ve Kontrol

| Sınıf              | Açıklama                                                                        |
| ------------------ | ------------------------------------------------------------------------------- |
| `KalmanTakip`      | OpenCV Kalman filtresi — 4 durum (x, y, vx, vy), sabit hız modeli               |
| `PIDKontrolcu`     | PID kontrolcü — anti-windup, çıkış sınırlaması, canlı katsayı ayarlama          |
| `HedefTakipMotoru` | Ana takip sistemi — Kalman + EMA + hız + önceliklendirme + kayıp hedef kurtarma |
| `PerformansLog`    | CSV performans kaydı (FPS, hedef, servo açıları, zaman damgası)                 |

### Arayüz (GUI) Katmanı

| Sınıf              | Açıklama                                                                             |
| ------------------ | ------------------------------------------------------------------------------------ |
| `AnaEkran`         | QMainWindow — tüm bileşenleri birleştirir, PID slider'ları, seri port, ateş kontrolü |
| `KameraGorunumu`   | Kamera görüntüsü + HUD overlay (hedef kutuları, nişangah, bilgi etiketleri)          |
| `RadarWidget`      | 135° radar ekranı (dost/düşman renk kodları, süpürme animasyonu)                     |
| `DurumPaneli`      | Sistem durumu, servo pozisyon, FPS, hedef sayısı göstergesi                          |
| `HSVAyarPaneli`    | Dock widget — HSV eşik slider'ları, morfoloji, alan filtresi                         |
| `MaskeOnizleme`    | HSV maske sonucunun gerçek zamanlı önizlemesi                                        |
| `KameraWorker`     | QThread — kamera yakalama ve algılama işini GUI'den bağımsız yürütür                 |
| `SimulasyonMotoru` | 14 hedefli yapay simülasyon (donanımsız test)                                        |

---

## 🎯 Algılama Mantığı

Sistem artık tek bir optimize edilmiş **Hibrit** modda çalışmaktadır:

1. **YOLO Öncelikli Algılama**: Sistem tüm karede nesne tespiti için YOLO modellerini kullanır.
2. **ROI (Bölge) Analizi**: YOLO tarafından tespit edilen her nesne için bir "ilgi bölgesi" (Bounding Box) oluşturulur.
3. **Hassas HSV Taraması**: YOLO kutusunun içinde, nesnenin (örneğin bir balon veya hassas nokta) merkezini tam olarak belirlemek için yüksek hassasiyetli HSV taraması yapılır.
4. **Hassas Kilitlenme**: Servo motorlar (Pan ve Tilt), YOLO kutusunun merkezi yerine, bu kutu içindeki HSV ile tespit edilen hassas noktaya göre yönlendirilir.
5. **Gövde Modu (Fallback)**: Eğer YOLO kutusu içinde HSV ile belirli bir nokta tespit edilemezse, sistem YOLO kutusunun geometrik merkezine kilitlenir.

---

## ⚙️ Konfigürasyon ve Sabitler

| Sabit                 | Değer             | Açıklama                              |
| --------------------- | ----------------- | ------------------------------------- |
| `SERVO_PAN_MIN/MAX`   | 0° / 135°         | Pan servo hareket aralığı             |
| `SERVO_TILT_MIN/MAX`  | -30° / +30°       | Tilt servo hareket aralığı            |
| `PID_KP / KI / KD`    | 0.4 / 0.02 / 0.15 | PID varsayılan katsayıları            |
| `EMA_ALPHA`           | 0.35              | Pozisyon düzleştirme faktörü          |
| `ATES_OLU_BOLGE`      | 20 px             | Ateş merkez ölü bölge yarıçapı        |
| `ATES_BEKLEME_SURESI` | 0.5 s             | Merkezde kalma süresi                 |
| `maks_kayip`          | 15 kare           | Kalman ile takip sürdürme limiti      |
| `esleme_mesafe`       | 100 px            | Hedef-tespit eşleme maksimum mesafesi |
| YOLO `imgsz`          | 640               | Model giriş çözünürlüğü               |
| YOLO `guven_esik`     | 0.50              | Minimum güven skoru                   |

---

## ⚡ Performans

| Metrik              | Değer                                  |
| ------------------- | -------------------------------------- |
| **YOLO Çıkarım**    | ~15-30ms (RTX 3050, FP16, 640px)       |
| **HSV İşleme**      | ~2-5ms                                 |
| **Kalman Filtre**   | <0.1ms per hedef                       |
| **Toplam Pipeline** | 25-40 FPS (hibrit mod, GPU)            |
| **GUI Thread**      | Bağımsız — kamera thread ile donma yok |

---

## ⚠️ Bilinen Notlar

- **PyQt6 + CUDA DLL Çakışması:** PyQt6, CUDA torch DLL'lerinin yüklenmesini engelleyebilir. Bu nedenle kod içinde `torch` / `ultralytics` import'ları PyQt6'dan **önce** yapılır. Bu sıralama bozulmamalıdır.
- **Seri Port Protokolü:** Mevcut protokol basit metin formatındadır (`p-10.0, y-20.0`). Üretim ortamı için checksum eklenebilir.
- **Mesafe Tahmini:** Alan bazlı tahmin yapılır. Hassas ölçüm için stereo vision veya LiDAR entegrasyonu önerilir.
- **Model Dosyası:** `best (1).pt` repo'ya dahil değildir — kendi eğittiğiniz modeli kullanın.

---

## 👨‍💻 Katkıda Bulunma

1. Projeyi fork'layın
2. Yeni bir özellik dalı açın (`git checkout -b feature/yeni-ozellik`)
3. Değişikliklerinizi kaydedin (`git commit -am 'Yeni özellik eklendi'`)
4. Push yapın (`git push origin feature/yeni-ozellik`)
5. Pull Request oluşturun

---

## 📄 Lisans

Bu proje TEKNOFEST yarışması kapsamında geliştirilmiştir.

---

_Bu proje, milli teknoloji hamlesi vizyonuyla savunma sanayii odaklı çalışmalar için bir temel teşkil etmektedir._
