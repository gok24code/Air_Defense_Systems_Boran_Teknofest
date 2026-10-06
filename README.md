# 🛡️ BORAN — Hava Savunma Sistemi Komuta Kontrol Arayüzü - Stabil Sürüm

![Teknofest](https://img.shields.io/badge/Yarışma-TEKNOFEST-red?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.12+-blue?style=for-the-badge&logo=python)
![PyQt6](https://img.shields.io/badge/GUI-PyQt6-brightgreen?style=for-the-badge)
![YOLOv11](https://img.shields.io/badge/AI-YOLOv11-purple?style=for-the-badge)
![OpenCV](https://img.shields.io/badge/Görüntü_İşleme-OpenCV-orange?style=for-the-badge&logo=opencv)
![CUDA](https://img.shields.io/badge/GPU-CUDA_12.6-76B900?style=for-the-badge&logo=nvidia)

**BORAN**, TEKNOFEST Hava Savunma Sistemleri yarışması için geliştirilen, **hibrit yapay zeka destekli** komuta kontrol (C2) yazılımıdır. YOLOv11 derin öğrenme modeli ile HSV renk analizi birleştirilerek, gerçek zamanlı hedef algılama, Kalman filtreli takip, PID kontrollü pan/tilt step motor yönlendirme ve otonom ateş doğrulama kabiliyetleri sunulur.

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

### 🤖 Hibrit Algılama (YOLOv11 + HSV)

- **YOLOv11** derin öğrenme modeli ile nesne tipi sınıflandırma: `F16`, `DRONE`, `UH60 BLACKHAWK`, `FUZE`
- **Dost/düşman ayrımı YOLO sınıfından bağımsız, renk tabanlıdır:** YOLO kutusu içinde HSV ile doğrulanan renk mavi/yeşil ise **dost**, kırmızı veya belirsiz/beyaz ise **tehdit** kabul edilir.
- **Beyaz Hedef Hassas Kilit:** YOLO kutusu içinde dairesel, beyaz bir hedef (ör. balon) varsa servo, kutunun geometrik merkezi yerine bu hassas noktaya kilitlenir; bulunamazsa YOLO kutusunun merkezine geri düşülür (fallback).
- **3 ayrı algılama modu**, arayüzden anlık geçiş yapılabilir: **HİBRİT** (YOLO gövde + HSV hassas kilit), **SADECE YOLO** (ham gövde kutusu), **SADECE HSV** (YOLO hiç çalışmaz, saf HSV beyaz tespiti).
- GPU üzerinde **FP16 (half-precision)** çıkarım + `fuse()` katman birleştirme ile optimize performans

### 🎯 Gelişmiş Hedef Takip

- **Kalman Filtresi** — 4 durumlu (x, y, vx, vy) sabit hız modeli ile tahmine dayalı takip
- **EMA (Exponential Moving Average)** düzleştirme — titreşimsiz, pürüzsüz koordinat çıkışı
- **Hız vektörü hesaplama** — son 8 konum geçmişi ile anlık hız ölçümü (piksel/saniye), hareket eşiğinin (40 px/s) altındaki sahte hızlarda "önleme" (lead) uygulanmaz
- **Kayıp hedef kurtarma** — hedef kaybolduğunda ilk 4 karede Kalman tahminiyle konum sürdürülür, toplamda 6 kareye kadar takip düşürülmez
- **Kilit histerezisi** — kilitli hedef, rakip aday en az 15 puan daha yüksek almadıkça değiştirilmez (kilit sıçramasını önler)
- **Otomatik eşleme** — Kalman tahminine dayalı akıllı hedef-tespit eşlemesi; hassas (balon/beyaz) kilitlerde eşleme kapısı daraltılır

### 🏆 Hedef Önceliklendirme

Çoklu hedef senaryolarında ağırlıklı puanlama sistemi (`tracking/tracker.py`, `_oncelik_hesapla`):

| Bileşen             | Maks. Puan | Açıklama                                                        |
| -------------------- | ---------- | ---------------------------------------------------------------- |
| Nesne Sınıfı          | 150        | FUZE/mermi en yüksek, sonra F16/jet, DRONE, UH60/helikopter      |
| Mesafe Yakınlığı      | 50         | Yakın hedef = daha yüksek puan                                   |
| Hassas Kilit Kalitesi | 80         | Beyaz hedef hassas kilidi varsa ekstra puan                      |
| Güven Skoru           | 40         | YOLO güven skoru ile orantılı                                    |
| Takip Stabilitesi     | 30         | Düşük kayıp kare oranı = güvenilir                               |

Sadece `tehdit=True` ve vurulmamış hedefler puanlanır; vurulan veya dost hedeflerin önceliği sıfırdır.

### 🕹️ PID Servo Kontrol (Step Motor)

- **PID kontrolcü** (varsayılan Kp=18.0, Ki=0.4, Kd=2.5) — anti-windup, çıkış sınırlaması ve türev gürültü filtresi dahil, arayüzden canlı ayarlanabilir (Kp 0.01–50, Ki 0–2, Kd 0–10)
- **Pan (X):** 0°–135° | **Tilt (Y) menzili:** varsayılan ±30°, arayüzden 10°–90° arasında canlı ayarlanabilir (**Tilt Menzili** slider'ı)
- **Yatay/dikey görüş açısı (GÖV/DGÖV)** arayüzden canlı ayarlanabilir: GÖV 20°–120° (varsayılan 90°), Dikey GÖV 20°–90° (varsayılan 45°)
- Motorun gerçek fiziksel hızını (`STEPPER_MAX_SPEED_PPS`) aşmayacak şekilde, komut her karede geçen gerçek süreye göre sınırlanır — yazılım ile motor pozisyonunun birbirinden kopması engellenir
- Tek Arduino, tek seri port, `"<X_açı>,<Y_açı>\n"` protokolüyle iki step motoru (AccelStepper, 28BYJ-48) aynı anda sürer; `HOME` komutu ile limit switch tabanlı sıfırlama ve merkeze (90°/90°) dönüş

### 🔫 Ateş Doğrulama Sistemi

- **Ölü bölge kontrolü** — hedef merkeze 15px yarıçap içine girdiğinde ateş hazırlığı
- **Zamanlayıcı** — hedef ~0.3 saniye (kilit kalitesine göre uyarlanır) boyunca merkezde kalırsa ateş onayı
- **Güven eşiği** — YOLO güven skoru 0.55'in altındaki tespitlerde ateşe izin verilmez
- Görsel geri bildirim (kilitlenme animasyonu, nişangah renk değişimi, "ATEŞ: HAZIR/HEDEFLENİYOR/HEDEF YOK" göstergesi)

### 📡 Radar ve HUD

- Ayarlanabilir açıklıkta (varsayılan 90°) operasyonel sahayı kapsayan dairesel radar ekranı
- Dost (mavi/yeşil) ve düşman (kırmızı/beyaz) hedefler ayrı renk kodlarıyla işaretli
- **Head-Up Display:** Hedef ID, açı, mesafe, hız, sınıf, güven skoru, tehdit seviyesi
- Gerçek zamanlı FPS, servo pozisyon ve sistem durumu telemetrisi

### 🎥 Kamera ve Görüntü

- **Ayrı thread'te (QThread)** çalışan kamera yakalama — GUI donması önlenir
- **Kamera aynalama** (cv2.flip) — varsayılan **kapalı** (sabit/dönen turret kamerası için); gerektiğinde checkbox ile açılabilir
- Canlı **HSV maske önizleme** (maskeleme kalitesi kontrolü)
- **Ekran görüntüsü kaydetme** (F5)
- **Tam ekran** (F11) ve çoklu kamera / simülasyon modu desteği
- HSV eşik değerleri, morfoloji çekirdek boyutu, min/maks alan — çalışma anında ayarlanabilir

### 📊 Performans Loglama

- CSV formatında otomatik performans kaydı (`runtime/captures/`)
- Kaydedilen metrikler: zaman damgası, FPS, hedef sayısı, tehdit sayısı, kilitli hedef ID, delta_x/delta_y, servo pan/tilt açıları, algılama modu, ateş hazır durumu, öncelik puanı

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
│  │  │(per hedef) │ │Kontrolcü │ │(sınıf+mesafe+kilit)│  │ │
│  │  └────────────┘ └──────────┘ └───────────────────┘  │ │
│  └────────────────────┬────────────────────────────────┘ │
│                       │                                  │
│  ┌────────────────────┴────────────────────────────────┐ │
│  │            HibritAlgilayici (Orkestratör)            │ │
│  │  ┌──────────────┐  ┌──────────────┐  ┌───────────┐  │ │
│  │  │YoloManager   │  │BeyazAlgilayici│ │Renk       │  │ │
│  │  │(YOLOv11+CUDA)│  │(HSV analiz)  │  │Dogrulayici│  │ │
│  │  │FP16 | fuse() │  │beyaz/balon   │  │(HSV renk) │  │ │
│  │  └──────────────┘  └──────────────┘  └───────────┘  │ │
│  └─────────────────────────────────────────────────────┘ │
│                                                          │
│  ┌─────────────────┐  ┌──────────────┐  ┌────────────┐  │
│  │KameraWorker     │  │Seri Port     │  │Performans  │  │
│  │(QThread)        │  │(tek Arduino, │  │Log (CSV)   │  │
│  │                 │  │ X+Y birleşik)│  │            │  │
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

| Bileşen              | Açıklama                                                                                   |
| -------------------- | ------------------------------------------------------------------------------------------- |
| **Kamera**           | En az 720p 60fps USB kamera                                                                 |
| **GPU**              | NVIDIA CUDA destekli (YOLO çıkarımı için)                                                    |
| **Mikrodenetleyici** | Tek Arduino — `ardu/X_Y_oriented_step_motor_fully_functional` firmware'i (AccelStepper)      |
| **Mekanizma**        | 2 eksenli Pan/Tilt 28BYJ-48 step motor düzeneği + 2 limit switch (X ve Y eksen homing için) |

> **Not:** `ardu/pan_x_axis` ve `ardu/tilt_y_axis` klasörleri, eski iki-Arduino'lu tasarımdan kalma referans dosyalardır ve artık kullanılmamaktadır. Aktif firmware **`X_Y_oriented_step_motor_fully_functional.ino`**'dur; tek Arduino üzerinde iki step motoru ve iki limit switch'i birlikte yönetir.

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

> **Not:** Model dosyası varsayılan olarak 4 sınıf beklemektedir: `F16`, `DRONE`, `UH60 BLACKHAWK`, `FUZE` (`detection/hybrid_detector.py` içindeki `YoloManager.names`). Dost/düşman ayrımı bu sınıflardan bağımsız olarak HSV renk analiziyle yapılır.

**4. Arduino firmware'ini yükleyin:**

`ardu/X_Y_oriented_step_motor_fully_functional/X_Y_oriented_step_motor_fully_functional.ino` dosyasını Arduino IDE ile karta yükleyin. X ve Y limit switch'lerinin doğru pinlere (varsayılan D2/D3) bağlı olduğundan emin olun — açılışta otomatik homing yapılır.

**5. (Opsiyonel) Logo ikonu:**

`logo.png` dosyasını proje kök dizinine koyarsanız pencere ikonu otomatik yüklenir.

---

## 🚀 Kullanım

### Uygulamayı Başlatma

```bash
python main.py
```

Uygulama varsayılan olarak **tam ekran** açılır.

### Klavye Kısayolları

| Tuş        | İşlev                    |
| ---------- | ------------------------ |
| **Space**  | Ateş et                  |
| **R**      | Sıfırla (imha sayacı)    |
| **F5**     | Ekran görüntüsü kaydet   |
| **F11**    | Tam ekran aç/kapa        |
| **H**      | HSV ayar paneli aç/kapa  |
| **Q**      | Çıkış                    |

### Arayüz Panelleri

- **Kamera Görünümü** — Canlı kamera akışı + HUD overlay (hedef kutuları, nişangah, bilgi etiketleri)
- **Radar Ekranı** — Ayarlanabilir açıklıkta operasyonel saha, hedef konumları, dost/düşman renk kodları
- **Durum Paneli** — Servo açıları, FPS, hedef sayısı, sistem durumu bilgileri
- **GÖV / Dikey GÖV / Tilt Menzili** — Yatay ve dikey görüş açısı ile Y ekseni fiziksel hareket menzilini canlı ayarlayan slider'lar
- **Algılama Modu** — HİBRİT / SADECE YOLO / SADECE HSV seçimi
- **PID Katsayı Manuel Ayarlama Menüsü** — Kp/Ki/Kd canlı slider'ları
- **Seri Port Kontrol** — Port/baud seçimi, Bağlan/Kes, **HOME** (limit switch ile sıfırlama) butonu
- **HSV Ayar Paneli** — Dockable panel: HSV eşikleri, morfoloji, alan filtreleri (canlı ayarlanır)
- **Maske Önizleme** — HSV maskeleme sonucunun gerçek zamanlı görüntüsü

---

## 📦 Modüller ve Sınıflar

### Veri Yapıları

| Sınıf          | Açıklama                                                                             |
| -------------- | ------------------------------------------------------------------------------------ |
| `Hedef`        | Dataclass — konum, hız, Kalman tahmini, sınıf, güven, kilit tipi/kalitesi, öncelik puanı, YOLO/HSV kutu koordinatları vb. |
| `HSVAyarlari`  | Canlı ayarlanabilir HSV eşik değerleri (beyaz + mavi + yeşil + morfoloji + adaptif eşik) |

### Algılama Katmanı

| Sınıf               | Açıklama                                                                                     |
| ------------------- | ---------------------------------------------------------------------------------------------- |
| `BeyazAlgilayici`   | HSV renk uzayında beyaz hedef/balon tespiti (adaptif eşik, morfoloji, dairesellik/doluluk filtreleri) |
| `RenkDogrulayici`   | YOLO kutusu içindeki baskın rengi (beyaz/mavi/yeşil) belirleyip dost/düşman kararını verir     |
| `YoloManager`       | YOLOv11 modeli — CUDA üzerinde FP16 çıkarım, `fuse()` optimizasyonu, 640px giriş               |
| `HibritAlgilayici`  | **Orkestratör** — YOLO ile gövde tespiti yapar, kutu içinde HSV ile beyaz hassas kilit noktası arar; `algilama_modu` (HIBRIT/YOLO/HSV) ile mod seçimi yapılır |

### Takip ve Kontrol

| Sınıf              | Açıklama                                                                        |
| ------------------ | --------------------------------------------------------------------------------- |
| `KalmanTakip`      | OpenCV Kalman filtresi — 4 durum (x, y, vx, vy), sabit hız modeli                  |
| `PIDKontrolcu`     | PID kontrolcü — anti-windup, çıkış sınırlaması, türev gürültü filtresi, canlı katsayı ayarlama |
| `HedefTakipMotoru` | Ana takip sistemi — Kalman + EMA + hız + önceliklendirme + kayıp hedef kurtarma + kilit histerezisi |
| `ArduinoSeriManager` | Tek Arduino'ya X+Y birleşik seri haberleşme — açı komutu, `HOME`, `F1` (ateş)    |
| `PerformansLog`    | CSV performans kaydı (FPS, hedef, servo açıları, zaman damgası)                   |

### Arayüz (GUI) Katmanı

| Sınıf              | Açıklama                                                                             |
| ------------------ | ------------------------------------------------------------------------------------ |
| `AnaEkran`         | QMainWindow — tüm bileşenleri birleştirir, GÖV/DGÖV/Tilt/PID slider'ları, seri port, ateş kontrolü |
| `KameraGorunumu`   | Kamera görüntüsü + HUD overlay (hedef kutuları, nişangah, bilgi etiketleri)          |
| `RadarWidget`      | Radar ekranı (dost/düşman renk kodları, süpürme animasyonu)                          |
| `DurumPaneli`      | Sistem durumu, servo pozisyon, FPS, hedef sayısı göstergesi                          |
| `HSVAyarPaneli`    | Dock widget — HSV eşik slider'ları, morfoloji, alan filtresi                         |
| `MaskeOnizleme`    | HSV maske sonucunun gerçek zamanlı önizlemesi                                        |
| `KameraWorker`     | QThread — kamera yakalama ve algılama işini GUI'den bağımsız yürütür                 |
| `SimulasyonMotoru` | 14 hedefli yapay simülasyon (donanımsız test)                                        |

---

## 🎯 Algılama Mantığı

Sistem tek bir optimize edilmiş **Hibrit** modda çalışır (arayüzden SADECE YOLO / SADECE HSV moduna da geçilebilir):

1. **YOLO Öncelikli Algılama**: Sistem tüm karede nesne tespiti için YOLOv11 modelini kullanır ve her nesneyi tipine göre sınıflandırır (`F16`, `DRONE`, `UH60 BLACKHAWK`, `FUZE`).
2. **ROI (Bölge) Analizi**: YOLO tarafından tespit edilen her nesne için bir "ilgi bölgesi" (Bounding Box, hafif genişletilmiş) oluşturulur.
3. **Hassas HSV Taraması**: YOLO kutusunun içinde, dairesel/beyaz bir hedefin (ör. balon) merkezini tam olarak belirlemek için yüksek hassasiyetli HSV taraması yapılır; adaylar dairesellik, doluluk, boyut, merkeze yakınlık ve önceki kilide yakınlık kriterleriyle puanlanır.
4. **Hassas Kilitlenme**: Servo motorlar (Pan ve Tilt), yeterli puanı geçen bir aday varsa YOLO kutusunun merkezi yerine bu hassas noktaya göre yönlendirilir.
5. **Gövde Modu (Fallback)**: Hassas nokta bulunamazsa sistem YOLO kutusunun geometrik merkezine kilitlenir; bu durumda renk (dost/düşman) YOLO kutusu üzerinde HSV ile ayrıca doğrulanır.
6. **Dost/Düşman Kararı**: YOLO sınıfından bağımsız olarak, kutu içindeki baskın renk mavi/yeşil ise **dost**, kırmızı veya belirsiz ise **düşman/tehdit** kabul edilir.

---

## ⚙️ Konfigürasyon ve Sabitler

| Sabit                    | Değer                  | Açıklama                                          |
| ------------------------ | ---------------------- | -------------------------------------------------- |
| `SERVO_PAN_MIN/MAX`      | 0° / 135°               | Pan servo hareket aralığı                         |
| `VARSAYILAN_TILT_MENZIL` | ±30° (10°–90° ayarlanabilir) | Tilt (Y) servo hareket menzili, arayüzden canlı ayarlanır |
| `VARSAYILAN_GOV`         | 90° (20°–120°)          | Yatay görüş açısı, arayüzden canlı ayarlanır      |
| `VARSAYILAN_DIKEY_GOV`   | 45° (20°–90°)           | Dikey görüş açısı, arayüzden canlı ayarlanır      |
| `PID_KP / KI / KD`       | 18.0 / 0.4 / 2.5        | PID varsayılan katsayıları (arayüzden ayarlanır)  |
| `EMA_ALPHA`              | 0.5                     | Pozisyon düzleştirme faktörü                      |
| `ATES_OLU_BOLGE`         | 15 px                   | Ateş merkez ölü bölge yarıçapı                    |
| `ATES_BEKLEME_SURESI`    | 0.3 s                   | Merkezde kalma süresi (kilit kalitesine göre kısalır) |
| `ATES_GUVEN_ESIK`        | 0.55                    | Ateş için minimum YOLO güven skoru                |
| `KILIT_HISTEREZIS_PAYI`  | 15 puan                 | Kilit değişimi için gereken minimum puan farkı    |
| `maks_kayip`             | 6 kare                  | Kalman ile takip sürdürme limiti                  |
| `esleme_mesafe`          | 250 px (uzak hedefte 300 px) | Hedef-tespit eşleme maksimum mesafesi        |
| `HIZ_ONLEME_ESIK_PXPS`   | 40 px/s                 | Bu hızın altında "önleme" (lead) uygulanmaz       |
| YOLO `imgsz`             | 640                     | Model giriş çözünürlüğü                           |
| YOLO `guven_esik`        | 0.45 (arayüzden 0.10–0.95 ayarlanabilir) | Minimum güven skoru               |

---

## ⚡ Performans

| Metrik              | Değer                                  |
| ------------------- | --------------------------------------- |
| **YOLO Çıkarım**    | ~15-30ms (RTX 3050, FP16, 640px)        |
| **HSV İşleme**      | ~2-5ms                                  |
| **Kalman Filtre**   | <0.1ms per hedef                        |
| **Toplam Pipeline** | 25-40 FPS (hibrit mod, GPU)             |
| **GUI Thread**      | Bağımsız — kamera thread ile donma yok  |

### 🍎 macOS (Apple Silicon) — `mac-stable`

macOS'ta CUDA olmadığı için YOLO eskiden CPU'da çalışıyor ve makineyi ısıtıyordu. Bu sürümde:

- **YOLO cihazı:** CUDA → Apple **MPS (FP16)** → CPU sırasıyla otomatik seçilir. `BORAN_YOLO_CIHAZ=cpu` gibi bir ortam değişkeniyle zorlanabilir.
- **Kamera:** AVFoundation backend'i, 30 FPS (`KAMERA_HEDEF_FPS`). GUI önceki kareyi işlemeden yeni kare işlenmez, böylece gecikme ve boşa çıkarım birikmez.
- **Çizim:** Kontrol döngüsü (hedef seçimi, PID, seri gönderim) 60 Hz kalır. Kamera görünümü en fazla 30 Hz, radar ve durum paneli 15 Hz'de çizilir. Animasyonlar gerçek zamana bağlıdır.
- **Thread sınırları:** torch ve OpenCV için 4 thread. Font olarak Consolas yerine Menlo kullanılır.
- **App Nap:** `pyobjc-framework-Cocoa` kuruluysa kapatılır; böylece pencere arkada kaldığında kontrol döngüsü yavaşlamaz.
- **Tanılama çıktısı:** `[Y-DEBUG]` satırları yalnızca `BORAN_DEBUG=1` ile basılır.

Ölçüm (Apple M5, sentetik 30 FPS kamera, hibrit mod, 20 s):

| | Önce | Sonra |
| --- | --- | --- |
| Süreç CPU kullanımı | %123 | %36 |
| İşlenen kare (YOLO) | 7,7/s | 15/s |
| YOLO cihazı | CPU | MPS FP16 |

Not: Apple GPU, kareler arasında boşluk olduğunda saatini düşürür. Bu yüzden kamera temposunda tek bir karenin çıkarımı ~40-55 ms sürer; arka arkaya ölçümde bu süre ~16 ms'dir. Bu bir enerji tasarrufu davranışıdır.

---

## ⚠️ Bilinen Notlar

- **PyQt6 + CUDA DLL Çakışması:** PyQt6, CUDA torch DLL'lerinin yüklenmesini engelleyebilir. Bu nedenle `main.py` içinde CUDA DLL dizini, PyQt6/ultralytics import'larından **önce** hazırlanır. Bu sıralama bozulmamalıdır.
- **Seri Port Protokolü:** Tek Arduino, tek port; düz metin formatı (`"<X_açı>,<Y_açı>\n"`, ör. `"090.0,090.0\n"`) kullanılır. Üretim ortamı için checksum eklenebilir.
- **Homing / Kalibrasyon:** Açı-fiziksel yön eşlemesi limit switch tabanlı `HOME` komutuyla kurulur. Motor yönü ters bağlıysa `communication/serial_manager.py` içindeki eksen dönüşüm formülleri (`x_arduino`/`y_arduino`) donanıma göre kalibre edilmelidir.
- **Mesafe Tahmini:** Alan bazlı tahmin yapılır. Hassas ölçüm için stereo vision veya LiDAR entegrasyonu önerilir.
- **Model Dosyası:** `weights/best.pt` repo'ya dahil değildir — kendi eğittiğiniz modeli kullanın.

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

---

not: x ekseninin şu anki fiziksel/yazılımsal sınırı 0°-90° (merkez 45°), y ekseninin merkezi 90° olarak ayarlandı (bkz. `communication/serial_manager.py`, `PAN_ARDUINO_MERKEZ`/`PAN_ARDUINO_MAKS` ve `.ino`'daki `autoHome(45.0, 90.0)`). x ekseninin gerçek mekanik menzili netleştikçe bu değerler (özellikle 90° sınırı) değişebilir, henüz kesinleşmiş bir kalibrasyon değil.
