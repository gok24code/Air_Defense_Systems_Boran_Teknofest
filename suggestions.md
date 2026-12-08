# BORAN Hava Savunma Sistemi — Yapay Zeka Geliştirme Önerileri

Bu doküman, BORAN Hava Savunma Sistemi kod tabanı ve mevcut model ağırlıkları (`weights/best.pt`) incelenerek hazırlanmış yapay zeka, bilgisayarla görü, hedef takip ve otonom karar verme geliştirme önerilerini içerir.

---

## 1. Mevcut Durum Özeti

- **Derin Öğrenme Modeli:** `weights/best.pt` — `yolo11m.pt` tabanlı (39 MB), `imgsz=640`, 4 sınıf (`F16`, `Drone`, `UH60`, `Missile`), `multi_scale=0.0`, `degrees=0.0`, `copy_paste=0.0`, `cos_lr=False`.
- **Hibrit Algılama (`detection/hybrid_detector.py`, `detection/hsv_detector.py`):** YOLO gövde tespiti + genişletilmiş ROI içinde HSV/LAB adaptif beyaz balon tespiti + fallback durumunda HSV tabanlı renk doğrulama.
- **Takip ve Kontrol (`tracking/tracker.py`, `ui/main_window.py`):** 4 durumlu sabit hızlı OpenCV Kalman filtresi (`[x, y, vx, vy]`), açgözlü (greedy) mesafe eşlemesi, statik ağırlıklı öncelik puanlama, sabit gecikmeli lineer önleme (`gecikme = 0.15 s`) ve PID kontrollü pan/tilt yönlendirme.

---

## 2. Mevcut Kodda Tespit Edilen Kritik YZ / Algoritma Açıkları

Yeni modeller eklemeden önce mevcut performansı doğrudan etkileyen aşağıdaki teknik sorunların giderilmesi önceliklidir:

1. **Kalman Filtresinde Çift `predict()` ve Sabit `dt` Hatası** (`tracking/tracker.py` L20–L55, L149–L182, L243–L246)
   - Her karede eşleme öncesi `kalman.tahmin()` (`kf.predict()`) çağrılıyor; eşleşme gerçekleştiğinde `kf.guncelle()` içinde **ikinci kez** `kf.predict()` çalışıyor. Kayıp karelerde de tekrar `tahmin()` çağrılıyor.
   - `dt = 1/30` sabit tanımlı; oysa gerçek çıkarım hızı donanıma ve sahne yoğunluğuna göre değişken (15–40 FPS).
   - **Etki:** Filtre her karede 2 adım ileri giderek konum/hız tahminini ve önleme (lead) doğruluğunu bozuyor.

2. **Gökyüzü / Arka Plan Kaynaklı Dost-Düşman (IFF) Yanlış Sınıflandırması** (`detection/hsv_detector.py` L278–L300, `detection/hybrid_detector.py` L372–L399)
   - `RenkDogrulayici.siniflandir()` tüm YOLO kutusu içindeki piksellerin `%8`'inden fazlası mavi veya yeşil ise hedefi **DOST** kabul ediyor. Mavi gökyüzü veya yeşil ağaç/bitki örtüsü önündeki bir düşman `F16`/`FUZE` bu nedenle yanlışlıkla dost sayılabilir.
   - Kırmızı renk doğrulaması bulunmuyor (mavi/yeşil dışındaki her şey `"kirmizi"`/tehdit sayılıyor).
   - Beyaz balon adayı bulunduğunda `RenkDogrulayici` tamamen atlanıyor; dost bir aracın üzerindeki beyaz parlama veya arka plandaki bulut, dost hedefi tehdit (hassas beyaz kilit) olarak sınıflandırabilir (**dost ateşi riski**).

3. **Çoklu Hedefte Global Balon Merkezi Çakışması** (`detection/hybrid_detector.py` L223, L299–L302, L386)
   - `self._son_balon_merkez` tüm hedefler için tek bir global tuple olarak tutuluyor. Sahnede 2 veya daha fazla hedef varken hedefler birbirinin balon takip skorunu bozuyor.

4. **Eğitim ve Çıkarım Çözünürlüğü Uyumsuzluğu** (`detection/hybrid_detector.py` L51–L69)
   - Model `imgsz=640` ve `multi_scale=0.0` ile eğitilmiş olmasına rağmen Windows CUDA ortamında `imgsz=1280` ile çalıştırılıyor. Bu durum ~4x daha fazla işlem yükü oluştururken multi-scale/yüksek çözünürlüklü eğitim kadar küçük-nesne kazanımı sağlamıyor.

5. **Performans Logunda Sabit Mod Kaydı** (`ui/main_window.py` L756)
   - `perf_log.kaydet(...)` çağrısında `algilama_modu="Hibrit"` sabit yazılıyor; gerçekte seçili olan `HİBRİT / YOLO / HSV` modu loglanmıyor.

---

## 3. Yapay Zeka Geliştirme Alanları

### A. Algılama (Detection) ve Model Mimarisi

1. **HSV Balon ve Renk Bağımlılığını Derin Öğrenmeye Taşıma**
   - **YOLO11-Pose (Keypoint) veya Ek `balon` Sınıfı:** Beyaz balonu kırılgan HSV eşikleriyle aramak yerine, modelin doğrudan hedef gövde + **vuruş noktası anahtar noktasını (keypoint)** veya `balon` sınıfını tahmin etmesi. Ters ışık, bulutlu gökyüzü ve parlamalarda hassas kilit kararlılığını büyük ölçüde artırır.
   - **YOLO11-Seg (Instance Segmentation):** Dikdörtgen kutu (bbox) yerine nesne piksel maskesi üretir. Dost/düşman renk analizi yalnızca nesne pikselleri üzerinde yapılarak gökyüzü/ağaç arka plan gürültüsü tamamen elimine edilir.

2. **Dost / Düşman (IFF) için Güçlü Sınıflandırma + Zamansal Oylama**
   - **Kısa Vade:** YOLO kutusunun sadece iç merkez kırpımında (veya Seg maskesinde) aydınlatmadan bağımsız renk analizi (Lab + Gray-World beyaz dengesi), açık kırmızı maske doğrulaması ve **son N karelik zamansal oylama (temporal voting)** ile tek karelik dost/düşman sıçramalarının önlenmesi.
   - **İleri Seviye:** YOLO ROI'leri üzerinde çalışan çok hafif bir sınıflandırıcı (`YOLO11n-cls` veya `MobileNetV3-Small`, <1 ms) ile dost/düşman ve hedef durumu sınıflandırması.

3. **Küçük / Uzak Hedef Algılama (Small Object Detection)**
   - Uzak mesafedeki drone ve füzeler için YOLO11 mimarisine **P2 algılama kafası (stride=4)** eklenerek yeniden eğitim.
   - **2 Aşamalı Kaba→İnce (Coarse-to-Fine) ROI Zoom:** Kilitli hedefin çevresinden tam çözünürlüklü (1080p) kırpım alıp yüksek hassasiyetli ikinci bir rafine tespit çalıştırma.
   - **SAHI (Slicing Aided Hyper Inference):** Hedef yokken (arama fazında) isteğe bağlı kare dilimleme ile uzak tehdit taraması.

4. **Çıkarım Hızlandırma (Inference Acceleration)**
   - Ham PyTorch `.pt` çıkarımı yerine Windows NVIDIA GPU'da **TensorRT (`best.engine`, FP16 veya INT8 PTQ)**, macOS'ta **CoreML / ONNX** kullanılması.
   - Beklenen **2x–3.5x hız artışı** ile yüksek çözünürlükte (1280px) 60 FPS'e yaklaşan gerçek zamanlı çıkarım sağlanabilir.

---

### B. Çoklu Hedef Takip (MOT) ve Hareket Tahmini

1. **ByteTrack / BoT-SORT ve Hungarian Eşleme**
   - Açgözlü (greedy) Öklid mesafesi eşlemesi yerine **Hungarian (Linear Sum Assignment) + IoU / Mahalanobis mesafesi** kullanımı.
   - **İki aşamalı ByteTrack eşlemesi:** Hareket bulanıklığı veya kısmi kapanma (oklüzyon) anlarında güven skoru düşen (`0.15–0.45`) tespitlerle mevcut hedeflerin ID'sini koruma.

2. **Taret Hareketi Telafisi (Ego-Motion / GMC)**
   - Kamera pan/tilt eksenlerinde hareket ederken görüntüdeki tüm nesneler ters yönde kayar; bu durum piksel tabanlı hız hesabında (`hiz_x`, `hiz_y`) **sahte hız** üretir ve önleme (lead) hesabını bozar.
   - Takibi görüntü pikseli `(x, y)` yerine **dünya/taret-bağımsız küresel açılarda `(mutlak_azimut, mutlak_elevasyon)`** yürütmek veya pan/tilt açı değişimini (`Δpan, Δtilt`) Kalman tahminine kontrol girdisi (`B·u`) olarak eklemek gerekir.

3. **Manevra Yapan Hedefler için İvmeli / IMM Kalman Filtresi**
   - Gerçek kare aralığı (`dt`) ile güncellenen **6 durumlu sabit ivmeli `[x, y, vx, vy, ax, ay]`** Kalman filtresi.
   - İleri seviyede, sabit hız ve manevra (ivmeli/dönüş) modellerini anlık olasılıkla harmanlayan **IMM (Interacting Multiple Model)** filtresi.

4. **Kısa Süreli Görsel Takipçi (SOT Fallback)**
   - YOLO'nun 1–5 kare boyunca hedefi kaçırdığı anlarda sadece kör Kalman tahminine güvenmek yerine, kilitli hedef üzerinde hafif bir görsel takipçi (**NanoTrack / LightTrack** veya optik akış/KCF) ile hedefi tutma.

---

### C. Otonom Karar Verme, Önleme ve Vuruş Doğrulama

1. **Adaptif Gecikme Ölçümlü Balistik Önleme (Adaptive Lead)**
   - Sabit `gecikme = 0.15` sn yerine anlık uçtan uca gecikmenin (`kamera yakalama + YOLO çıkarım + seri haberleşme + step motor tepki süresi`) ölçülmesi ve ivmeli hareket modeli (`x + vx·t + 0.5·ax·t²`) ile kesişim noktası hesaplanması.

2. **Dinamik Tehdit Değerlendirme ve Angajman Planlama**
   - Mevcut statik öncelik puanına ek olarak:
     - **Yaklaşma Hızı / TTC (Time-to-Collision):** Hedefin görünür alan büyüme oranı (`d(sqrt(alan))/dt`) üzerinden sisteme yaklaşan tehditlere yüksek öncelik.
     - **Dönüş Maliyeti (Slew Time):** Taretin mevcut açısından hedefe dönme süresi (`|hedef.aci - servo_pan| / SERVO_MAX_DEG_PER_SEC`) hesaba katılarak çoklu hedefte toplam angajman süresini minimize eden sıralama.

3. **Otomatik Vuruş Doğrulama (BDA — Battle Damage Assessment)**
   - Atış/lazer sonrası hedefi körlemesine `vuruldu = True` işaretlemek yerine, hedef ROI'sinde balonun gerçekten patlayıp patlamadığını (ani beyaz alan/dairesellik kaybı veya hafif "sağlam/patlamış" sınıflandırıcısı ile) doğrulayıp, patlamadıysa yeniden kilitlenen, patladıysa anında sonraki tehdide geçen tam otonom döngü.

4. **Sınıf-Bilinçli Mesafe Tahmini**
   - Tüm sınıflar için ortak `mesafe_k / sqrt(alan)` formülü yerine her sınıfın gerçek fiziksel boyutuna (`F16`, `UH60`, `DRONE`, `FUZE`, `BALON`) ve kamera odak uzaklığına (`fx, fy`) göre kalibre edilmiş pin-hole mesafe tahmini.

---

### D. Veri Seti, Eğitim Pipeline'ı ve MLOps

1. **Aktif Öğrenme (Active Learning) ve Zor Örnek Toplama**
   - Mevcut Cloudflare R2 senkronizasyon altyapısı (`utils/r2_sync.py`) genişletilerek, saha testlerinde düşük güvenli (`0.20–0.50`), kilit kaybı yaşanan veya dost/düşman kararsız kalınan karelerin otomatik kaydedilip eğitim veri setine geri beslenmesi.

2. **Eğitim Hiperparametreleri ve Dış Ortam Augmentasyonları**
   - Yeni eğitimlerde `multi_scale`, `cos_lr=True`, `copy_paste`, `degrees` parametrelerinin aktif edilmesi.
   - Dış ortam koşullarına dayanıklılık için Albumentations üzerinden **hareket bulanıklığı (`MotionBlur`)**, **güneş parlaması (`RandomSunFlare`)**, **ters ışık/kontrast değişimi** ve **bulutlu/parlak gökyüzü** sentetik veri artırmaları.

3. **Offline Video Replay Benchmark Sistemi**
   - Kayıtlı saha videoları üzerinde **MOTA, IDF1, ortalama piksel takip hatası, kilitlenme süresi, yanlış dost kilidi (false friendly lock) oranı ve FPS** metriklerini otomatik raporlayan test koşucusu. (ÖTR/KTR ve jüri sunumları için sayısal doğrulama kanıtı sağlar.)

---

## 4. Öncelikli Uygulama Yol Haritası

| Faz | Kapsam | Beklenen Etki |
| :--- | :--- | :--- |
| **Faz 1 — Hızlı Kazanımlar (Kod Düzeltmeleri)** | Çift Kalman `predict()` + gerçek `dt` düzeltmesi, hedef-bazlı balon takibi, `RenkDogrulayici`'ya kırmızı maske + iç kırpım + zamansal oylama, `perf_log` mod kaydı düzeltmesi | Anında daha kararlı takip, daha isabetli önleme, gökyüzü kaynaklı yanlış dost sınıflandırmasının azalması |
| **Faz 2 — Çekirdek YZ Yükseltme** | TensorRT / CoreML export, ByteTrack + Hungarian eşleme, taret hareketi telafili (dünya açılı) 6-durumlu Kalman, sınıf-bazlı mesafe tahmini | 2x–3.5x yüksek FPS, hızlı taret hareketinde kesintisiz takip ve doğru hız/önleme kestirimi |
| **Faz 3 — Yarışmada Fark Yaratan YZ** | `YOLO11-Seg` veya `YOLO11-Pose` (gövde + balon/vuruş noktası + arka plansız IFF), aktif öğrenme ile zor örnek toplama, otomatik vuruş doğrulama (BDA), offline benchmark | Işık ve hava koşullarından bağımsız hassas kilit, sıfıra yakın dost ateşi riski, tam otonom çoklu angajman |
