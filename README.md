# 🛡️ BORAN - Hava Savunma Sistemi Komuta Kontrol Arayüzü

![Teknofest](https://img.shields.io/badge/Yar%C4%B1%C5%9Fma-TEKNOFEST-red?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.9+-blue?style=for-the-badge&logo=python)
![PyQt6](https://img.shields.io/badge/GUI-PyQt6-brightgreen?style=for-the-badge)
![OpenCV](https://img.shields.io/badge/G%C3%B6r%C3%BCnt%C3%BC%20%C4%B0%C5%9Fleme-OpenCV-orange?style=for-the-badge&logo=opencv)

**BORAN**, TEKNOFEST Hava Savunma Sistemleri yarışması için özel olarak geliştirilmiş, yüksek performanslı bir komuta kontrol (C2) yazılımıdır. Gerçek zamanlı nesne algılama, gelişmiş hedef takibi ve dinamik radar entegrasyonu ile otonom savunma sistemleri için uçtan uca bir çözüm sunar.

---

## ✨ Temel Özellikler

*   **🎯 Hassas Hedef Algılama:** OpenCV tabanlı HSV renk uzayı analizi ile kırmızı (tehdit) nesneleri milisaniyeler içinde tespit eder.
*   **📡 Dinamik Radar Sistemi:** 135 derecelik operasyonel sahayı gerçek zamanlı olarak dairesel radar ekranında görselleştirir.
*   **🎥 Çok İzlekli (Multithreading) Kamera Motoru:** GUI'den bağımsız çalışan kamera thread'i ile donma yaşanmadan yüksek FPS değerlerine ulaşılır.
*   **🕹️ Servo Entegrasyonu:** Tespit edilen hedeflerin koordinatlarını otomatik olarak seri port üzerinden Pan-Tilt mekanizmasına iletir.
*   **🛠️ Canlı Kalibrasyon:** Çalışma anında değiştirilebilen HSV eşik değerleri, filtreleme ve çekirdek boyutu ayarları ile her türlü ışık koşuluna uyum sağlar.
*   **📊 Gelişmiş HUD & Telemetri:** Hedeflerin ID, açı, mesafe ve tehdit durumlarını ekran üzerinde (Head-Up Display) anlık olarak gösterir.
*   **🎮 Simülasyon Modu:** Fiziksel donanım olmadan sistemin test edilebilmesi için yapay zeka destekli hedef simülasyonu içerir.

---

## 🛠️ Teknik Gereksinimler & Kurulum

Proje Python 3.9+ sürümü ile stabil çalışmaktadır. Gerekli kütüphaneleri yüklemek için:

```bash
pip install -r requirements.txt
```

### Gereken Donanımlar:
*   **Kamera:** En az 720p 60fps destekli USB Kamera.
*   **Kontrolcü:** Arduino, ESP32 veya benzeri seri port üzerinden haberleşen bir mikrodenetleyici.
*   **Mekanizma:** 2 eksenli (Pan/Tilt) Servo düzeneği.

---

## 🚀 Geliştirme Tavsiyeleri & Yol Haritası

Sistemi daha ileriye taşımak için aşağıdaki iyileştirmeler yapılabilir:

1.  **🤖 Derin Öğrenme Entegrasyonu:** Mevcut HSV tabanlı algılama yerine **YOLOv8-Nano** kullanılarak sadece renge değil, şekle ve nesne tipine (İHA, SİHA, Helikopter vb.) göre sınıflandırma yapılabilir.
2.  **📈 Kalman Filtresi:** Hedeflerin hareketlerini tahmin etmek (Prediction) için Kalman Filtresi eklenerek, hedef geçici olarak engellerin arkasına girse bile takibin sürdürülmesi sağlanabilir.
3.  **🛡️ Otomatik Karar Destek:** Hedefin hızı ve yaklaşma açısına göre "Tehdit Seviyesi Skoru" hesaplayan bir algoritma eklenebilir.
4.  **🌐 Coğrafi Bilgi Sistemi (GIS):** Simülasyon moduna gerçek dünya haritaları ve koordinat sistemi entegre edilebilir.
5.  **🌑 Gece Görüş Modu:** Görüntü işleme hattına (pipeline) kontrast artırıcı filtreler eklenerek düşük ışık performansı artırılabilir.

---

## ⚠️ Mevcut Eksiklikler & Çözüm Önerileri

*   **Seri Port Protokolü:** Şu anki protokol `p-10.0, y-20.0` formatında basit bir metin gönderiyor. Daha güvenilir bir haberleşme için **Checksum** içeren paket yapıları kullanılmalıdır.
*   **Hata Yakalama:** Seri port bağlantısı kopması durumunda arayüzün kilitlenmemesi için bağlantı kontrol mekanizması güçlendirilmelidir.
*   **Mesafe Tahmini:** Mevcut mesafe tahmini alan (area) tabanlıdır. Daha hassas ölçüm için **Stereo Vision** veya **LiDAR** verisi entegrasyonu önerilir.

---

## 👨‍💻 Katkıda Bulunma

1. Projeyi fork'layın.
2. Yeni bir özellik dalı (branch) açın (`git checkout -b feature/yeniozellik`).
3. Değişikliklerinizi kaydedin (`git commit -am 'Yeni özellik eklendi'`).
4. Dalınıza push yapın (`git push origin feature/yeniozellik`).
5. Bir Pull Request oluşturun.

---

*Bu proje, milli teknoloji hamlesi vizyonuyla savunma sanayii odaklı çalışmalar için bir temel teşkil etmektedir.*
