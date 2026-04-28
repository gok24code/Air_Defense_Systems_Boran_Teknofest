# BORAN Hava Savunma Sistemi - ÖTR Yazılım Mimarisi ve Sistem Detayları

Bu doküman, BORAN Hava Savunma Sistemi'nin Ön Tasarım Raporu'nda (ÖTR) sunulan yazılım bileşenlerini, modüler mimarisini ve karar algoritmalarını detaylandırmaktadır. 

## 1. Temel Yazılım Bileşenleri ve Teknolojiler

[cite_start]Sistem, gerçek zamanlı performans ve yüksek doğruluk sağlamak amacıyla aşağıdaki temel bileşenler üzerine inşa edilmiştir[cite: 1]:

| Bileşen | Üretici / Versiyon | Özellikler ve Kullanım Amacı |
| :--- | :--- | :--- |
| **YOLOv8** | Ultralytics (8.x) | [cite_start]Şekil ve nesne bazlı dost/düşman sınıflandırması yapan derin öğrenme modelidir[cite: 1]. [cite_start]GPU üzerinde FP16 çıkarım (inference) ve katman birleştirme (fuse) işlemleri ile gerçek zamanlı performans optimizasyonu sağlar[cite: 1]. |
| **OpenCV** | OpenCV | [cite_start]HSV renk uzayı analizi ile renk bazlı hedef tespiti yapar[cite: 1]. [cite_start]4 durumlu (x, y, vx, vy) sabit hız modeli kullanan Kalman Filtresi algoritması ile tahmine dayalı takip yapar ve hedef kaybolduğunda 8 kareye kadar kurtarma sağlar[cite: 1]. |
| **PyQt6** | Qt / Riverbank Computing (6.x) | [cite_start]Masaüstü kullanıcı arayüzüdür[cite: 1]. [cite_start]QThread mimarisi ile kamera yakalama işlemleri arayüzden bağımsız çalışır ve donmalar engellenir[cite: 1]. [cite_start]135° operasyonel radar ekranı, canlı HSV maske önizlemesi ve HUD (Head-Up Display) sunar[cite: 1]. |
| **Flask** | Pallets / Flask | [cite_start]Sistemin arayüzüne paralel çalışan REST API sunucusu ve Web Dashboard'udur[cite: 1]. [cite_start]Tarayıcı üzerinden FPS, servo açıları, hedef sayısı ve kalibrasyon verilerinin uzaktan izlenmesini ve yönetilmesini sağlar[cite: 1]. |
| **Atış Kontrol Yazılımı** | Kendi Geliştirmemiz | [cite_start]Özgün hedef önceliklendirme algoritmamızdır[cite: 1]. [cite_start]Hedefleri 5 farklı kritere göre puanlar, özgün PID kontrolcüsü ile servoları yönetir ve 15px ölü bölge (dead zone) kontrolü ile otonom ateş onayı verir[cite: 1]. |

---

## 2. Modüler ve Çok Katmanlı Yazılım Mimarisi

[cite_start]Yazılım altyapısı, donanım soyutlaması ve çoklu çıktı verebilme esnekliği sağlamak adına üç ana katmana ayrılmıştır[cite: 1]:

### 2.1. Üst Katman: Arayüz ve API (Arayüz/API Katmanı)
[cite_start]Bu katman, operatör ile sistemin etkileşime girdiği noktadır[cite: 1].
* [cite_start]**PyQt6 Ana Ekran (QMainWindow):** Kamera görünümü, 135° saha görüşlü Radar Widget'ı, sistem durum paneli ve sekmeli (dockable) HSV ayar panelini barındırır[cite: 1].
* [cite_start]**Flask Web Dashboard:** Çekirdek motordan gelen verilerle paralel olarak çalışan web tabanlı izleme ekranıdır[cite: 1].

### 2.2. Orta Katman: Karar ve Orkestrasyon (Çekirdek Motor)
[cite_start]Sistemin beyni olarak çalışan bu katman, algılama ve takip süreçlerini yönetir[cite: 1].
* [cite_start]**Hibrit Algılayıcı:** YOLO (FP16 fuse) ve Kırmızı Algılayıcı (HSV) verilerini alır ve "Renk Doğrulayıcı" ile harmanlayarak kesin hedef tespiti yapar[cite: 1].
* [cite_start]**Hedef Takip Motoru:** Her bir hedef için ayrı çalışan Kalman Takip mekanizmasını, hedef önceliklendirme algoritmasını ve pan/tilt motorlarını süren PID kontrolcüsünü içerir[cite: 1].

### 2.3. Alt Katman: Donanım ve İş Parçacıkları (Donanım Katmanı)
[cite_start]Yazılımın donanımla konuştuğu ve asenkron işlemlerin yürütüldüğü katmandır[cite: 1].
* [cite_start]**KameraWorker (QThread):** Kamera (Video Akışı) verilerini GUI'yi dondurmadan arka planda işler (Modüler İzolasyon)[cite: 1].
* [cite_start]**Seri Port:** Arduino/ESP32 tabanlı 2 Eksenli Pan/Tilt mekanizmasıyla ACI (p-tilt, y-pan) veya DELTA (dx, dy) modlarında haberleşir (Donanım Soyutlama)[cite: 1].
* [cite_start]**Performans Log (CSV):** Sistemin FPS, koordinat ve açı gibi verilerini anlık olarak kaydeder[cite: 1].

---

## 3. Basitleştirilmiş İşlem Akışı ve Operasyon

[cite_start]Sistem döngüsü aşağıdaki adımları sırasıyla takip eder[cite: 1]:

1. [cite_start]**Veri Girişi ve Ön İşleme:** Kameradan alınan video akışı ön işlemeye tabi tutulur[cite: 1].
2. [cite_start]**Algılama Modu Seçimi:** Operatör veya sistem durumuna göre HSV, YOLO veya Hibrit mod seçilir[cite: 1].
3. [cite_start]**Veri Füzyonu ve Tespit:** Seçilen mod(lar) üzerinden hedefler tespit edilir[cite: 1].
4. [cite_start]**Takip ve Konum Analizi:** * Tespit edilen hedeflerin vektör ve mesafe analizi yapılır[cite: 1].
   * [cite_start]Görüntü kayıplarına karşı Kalman Filtresi ile tahmine dayalı takip uygulanır[cite: 1].
5. [cite_start]**Öncelik Puanlama (Tehdit Değerlendirme):** Sistem çoklu hedefleri değerlendirir ve en tehlikeli olana odaklanır[cite: 1].
6. [cite_start]**Ateş Doğrulama:** Tüm koşullar sağlandığında sistem otonom ateş onayı üretir[cite: 1].
7. [cite_start]**İzleme ve Loglama:** Tüm süreç Gerçek Zamanlı İzleme ekranlarına (Radar, Telemetri, HUD) yansıtılır ve eşzamanlı loglanır[cite: 1].

---

## 4. Özgün Atış Kontrol ve Hedef Önceliklendirme Algoritması

[cite_start]Geliştirilen özgün sistem, hedefleri sadece tespit etmekle kalmaz, muharebe ortamı mantığıyla önceliklendirir ve vurur[cite: 1].

* [cite_start]**Ağırlıklı Puanlama Kriterleri:** Hedefler 5 farklı kritere göre değerlendirilerek bir tehdit skoru oluşturulur[cite: 1]:
  * [cite_start]Mesafe: %30 [cite: 1]
  * [cite_start]Merkez Yakınlığı: %25 [cite: 1]
  * [cite_start]Hız: %15 [cite: 1]
  * [cite_start]Stabilite: %15 [cite: 1]
  * [cite_start]Güven Skoru (Confidence): %15 [cite: 1]

* [cite_start]**Hassas Motor Kontrolü:** Pan/tilt servolara hareket komutu üretmek için Kp=0.65, Ki=0.02, Kd=0.35 katsayılarına sahip, "anti-windup" özellikli özgün bir PID kontrolcüsü kullanılmaktadır[cite: 1].
* [cite_start]**Otonom Ateş Onayı:** Motorlar hedefi ortaladığında, hedefin sistem merkezine olan uzaklığı 15px ölü bölge (dead zone) içerisine girerse otonom ateş onayı tetiklenir[cite: 1].