# BORAN Hava Savunma Sistemi — İyileştirme Raporu

**Tarih:** 25 Ağustos 2026
**Konu:** Arduino–yazılım haberleşme protokolü yeniden yapılandırması, hedefleme kararlılığı düzeltmeleri, YOLO algılama arızası ve destekleyici iyileştirmeler
**Kapsam:** `communication/`, `tracking/`, `ui/`, `core/`, `detection/`, `ardu/X_Y_oriented_step_motor_fully_functional/`, `install.py`

---

## 1. Özet

Bu oturumda sistem üç ana başlıkta test edildi ve iyileştirildi:

1. **Arduino haberleşme protokolü** — sistem iki ayrı step motor Arduino'sundan (X ve Y ayrı seri port) tek, birleşik bir Arduino'ya (`X_Y_oriented_step_motor_fully_functional.ino`, AccelStepper tabanlı) geçirildi; yazılım tarafı bu yeni protokole göre yeniden kuruldu.
2. **Hedefleme kararlılığı** — "hedefe kilitlenmek yerine rastgele noktalara yönelme" ve "sağa-sola kaçma" şikâyetleri araştırıldı; kök sebepler tek tek izole edilip düzeltildi (bkz. Bölüm 3).
3. **YOLO algılama arızası** — "YOLO görmüyor" sorunu, CUDA/torchvision sürüm uyuşmazlığından kaynaklanan sessiz bir çökme olarak tespit edilip giderildi.

Aşağıda her değişiklik; **sorun**, **kök sebep**, **çözüm** ve **etkilenen dosyalar** başlıklarıyla detaylandırılmıştır.

---

## 2. Arduino Haberleşme Protokolü Yeniden Yapılandırması

### 2.1 Durum
Proje daha önce iki ayrı Arduino (`pan_x_axis.ino`, `tilt_y_axis.ino`) ve iki ayrı seri port üzerinden çalışacak şekilde tasarlanmıştı (`"P067.5\n"` / `"T+02.3\n"` formatında). Donanım tarafı, X ve Y eksenini **tek bir Arduino'da** (AccelStepper kütüphanesiyle, iki step motoru aynı anda süren) birleştiren yeni bir sketch'e (`X_Y_oriented_step_motor_fully_functional.ino`) geçti. Yazılım tarafı bu değişikliğe göre güncellenmemişti.

### 2.2 Yapılan Değişiklikler

**`communication/serial_manager.py`** — baştan yazıldı:
- İki port (`port_x`, `port_y`) yerine **tek port** yönetimi.
- Yeni protokol: `"<X_açı>,<Y_açı>\n"` (örn. `"067.5,045.0\n"`) — düz virgüllü format, `.ino`'nun `Serial.readStringUntil('\n')` + `indexOf(',')` ayrıştırmasıyla uyumlu.
- `home_komutu_gonder()` eklendi — `.ino`'nun desteklediği `"HOME\n"` komutunu tetikler (limit switch ile sıfırlama + X=90°/Y=45° merkeze gidiş).
- `ates_komutu_gonder()` korundu — `"F1\n"` gönderir.

**`ardu/.../X_Y_oriented_step_motor_fully_functional.ino`**:
- Ateş komutu desteği eklendi: `"F1"` alındığında `LASER` pini `HIGH` olur; başka bir komut (hareket veya `HOME`) geldiğinde tekrar `LOW`'a çekilir (önceden LASER `setup()`'ta sabit `HIGH` idi, seri üzerinden hiç kontrol edilmiyordu).
- `Serial.setTimeout(50)` eklendi — varsayılan 1000ms yerine, bozuk/yarım bir paket geldiğinde motor döngüsünün uzun süre kilitlenmesi önlendi.

**`ui/main_window.py`**:
- Seri port arayüzü, X-Port/Y-Port ayrı seçim kutuları yerine **tek "Port" seçimi**ne indirgendi.
- Protokolün desteklediği `HOME` komutunu tetiklemek için **"🏠 HOME"** butonu eklendi.

### 2.3 Etkilenen Dosyalar
`communication/serial_manager.py`, `ui/main_window.py`, `ardu/X_Y_oriented_step_motor_fully_functional/X_Y_oriented_step_motor_fully_functional.ino`

---

## 3. Hedefleme Kararlılığı: "Rastgele Noktalara Yönelme" ve "Sağa-Sola Kaçma"

Bu şikâyet tek bir bug değil, **birbirinden bağımsız dört ayrı kök sebebin** üst üste binmesinden kaynaklanıyordu. Her biri izole edilip ayrı ayrı düzeltildi.

### 3.1 Yazılım–Motor Hız Senkronizasyonu (asıl kök sebep)

**Sorun:** Yazılım, PID çıktısını her karede (16ms, ~62.5 Hz) sabit bir dereceyle (`SERVO_PAN_MAX_DELTA=10°`, `SERVO_TILT_MAX_DELTA=8°`) sınırlıyordu. Bu sabitler, **artık kullanılmayan eski iki-Arduino'lu firmware'in** komut-başı hareket limitine göre ayarlanmıştı; yeni AccelStepper tabanlı `.ino`'da böyle bir sınır yok.

**Etki:** Teorik olarak yazılım saniyede 500-625° sanal hareket komutlayabiliyordu, motor ise fiziksel olarak çok daha yavaştı. Python'daki "sanal" servo pozisyonu gerçek motor pozisyonundan hızla kopuyor, kamera görüntüsü gerçek (geride kalmış) pozisyonu yansıttığından PID bu farkı sürekli "hata" sanıp tutarsız yeni açılar gönderiyordu — dışarıdan bakıldığında "rastgele noktalara sıçrama" gibi görünüyordu.

**Çözüm:** `core/constants.py`'ye motorun **gerçek** fiziksel hızından türetilen `SERVO_MAX_DEG_PER_SEC` sabiti eklendi (`STEPPER_MAX_SPEED_PPS / STEPPER_STEPS_PER_DEGREE`). `ui/main_window.py`'de kırpma artık sabit bir sayı değil, **gerçek geçen süreye göre** (`SERVO_MAX_DEG_PER_SEC * dt`) hesaplanıyor. Bu iki değer (Python'daki `STEPPER_MAX_SPEED_PPS` ve `.ino`'daki `MAX_SPEED_NORMAL`) **birbirleriyle senkron tutulmalı** — bkz. Bölüm 7 (Açık Konular).

### 3.2 Hedef Kilidi Sıçraması (histerezis eksikliği)

**Sorun:** Birden fazla tehdit hedefi varken, en yüksek öncelikli hedef **her karede sıfırdan** yeniden seçiliyordu (`max(uygun, key=...)`). Mesafe/güven skorlarındaki kare-kare küçük dalgalanmalar, kilidin farklı hedefler arasında sıçramasına yol açıyor; her sıçrama PID'i sıfırlayıp ekranın tamamen farklı bir noktasına yönelmesine sebep oluyordu.

**Çözüm:** `KILIT_HISTEREZİS_PAYI = 15.0` puanlık bir eşik eklendi — mevcut kilitli hedef, rakip en az bu kadar daha yüksek puan almadıkça korunuyor (`ui/main_window.py`, `_guncelle()`).

### 3.3 PID Türev Gürültüsü

**Sorun:** `PIDKontrolcu`'nun türev terimi (`d = kd*(hata-önceki_hata)/dt`), yüksek kare hızında (~60 Hz) piksel/algılama gürültüsünü doğrudan yükseltip ani "D-kick" sıçramalarına yol açıyordu.

**Çözüm:** `tracking/tracker.py`'deki `PIDKontrolcu`'ya üstel hareketli ortalamalı bir **türev filtresi** eklendi (`D_FILTRE_ALPHA=0.35`). Gürültüye tepki azaltıldı, gerçek hataya tepki korundu.

### 3.4 Sahte Hız / Hatalı "Önleme" (Lead Prediction)

**Sorun:** `onleme_x = hedef.x + hedef.hiz_x * 0.15` (hedefin ileride olacağı noktayı tahmin edip ona nişan alma) hesaplaması, **hedef hiç hareket etmese bile** her zaman uygulanıyordu. `hiz_x/hiz_y`, ham (filtrelenmemiş) piksel konumlarından türetildiğinden, durağan bir hedefte bile algılama kutusunun küçük titremesi "sahte hız" üretiyor ve nişangahın sağa-sola sallanmasına yol açıyordu.

**Çözüm:** `HIZ_ONLEME_ESIK_PXPS = 40.0` (px/s) eşiği eklendi — hedefin ham piksel hızı bu eşiğin altındaysa "duruyor" sayılır, önleme uygulanmaz (`core/constants.py`, `ui/main_window.py`).

### 3.5 Radar/Kamera Referans Uyuşmazlığı

**Sorun:** `main_window.py`'de `self.azimut`, sadece programın başında `MERKEZ_AZIMUT` (67.5°) olarak atanıyor ve **bir daha hiç güncellenmiyordu**. Buna karşın her hedefin mutlak açısı (`hedef.aci`) bu **sabit** referansa göre hesaplanıyordu, radar'ın GÖV konisi ise **gerçek, hareket eden** `servo_pan` değerine göre çiziliyordu. Sonuç: koni gerçek pozisyona göre dönerken, hedef noktası sabit bir referansa göre hesaplanıyor, hedef koninin dışına kaçıyormuş gibi görünüyordu.

**Çözüm:** `_on_yeni_kare()` içinde `self.takip.guncelle(tespitler, self.azimut, ...)` çağrısı `self.takip.guncelle(tespitler, self.durum.servo_pan, ...)` olarak değiştirildi — artık hem koni hem hedef noktası aynı gerçek referansı paylaşıyor.

### Etkilenen Dosyalar
`core/constants.py`, `tracking/tracker.py`, `ui/main_window.py`

---

## 4. Kamera Aynalama (Mirror) — Sol-Sağ Ters Gösterme

**Sorun:** "Kamera Aynala" ayarı varsayılan olarak **açık**tı (`self.aynala = True`). Görüntü çevirme (`cv2.flip`), algılama koordinatları hesaplanmadan **önce** uygulanıyor; yani hem kamera görüntüsü hem de tüm piksel-tabanlı açı/pozisyon hesapları (radar dahil) aynalanmış koordinat uzayında çalışıyordu. Bu ayar "selfie" tarzı kendine bakan bir kamera için doğrudur, ama **sabit/dönen bir turret kamerası için yanlıştır** — fiziksel dünyada sol olan hedef ekranda ve radarda sağ görünüyordu.

**Çözüm:** `self.aynala` ve ilgili arayüz checkbox'ının varsayılanı `False` yapıldı. Radar'ın kendi açı matematiğine dokunulmadı (matematiksel olarak tutarlıydı, sorun kaynağı mirror ayarıydı).

### Etkilenen Dosyalar
`ui/main_window.py`

---

## 5. Motor Ekseni Yönü Ters Çevirme (Pan Ekseni Kalibrasyonu)

**Sorun:** Motorun fiziksel 0°-180° ekseni **sağdan sola**, yazılımdaki `pan_aci` değeri ise **soldan sağa** artıyordu — motor ile yazılımın sıfır noktası/yönü ters.

**Çözüm:** `communication/serial_manager.py`'de, sadece Arduino'ya giden **son adımda** eksen çevriliyor (yazılımın kendi iç koordinat sistemine — radar, kamera görünümü, PID — dokunulmuyor):

```python
x_arduino = PAN_EKSEN_MAKS - pan_aci   # 135 - pan_aci
```

Yazılımda `pan_aci=0` (tam sol) → Arduino'ya `135` (motorun solu); `pan_aci=135` (tam sağ) → Arduino'ya `0` (motorun sağı). Merkez (67.5°) değişmedi, sadece uçlar yer değiştirdi.

### Etkilenen Dosyalar
`communication/serial_manager.py`

---

## 6. YOLO Algılama Arızası ("YOLO Görmüyor")

### 6.1 Kök Sebep
Model dosyası (`weights/best.pt`) sorunsuzdu ve doğru konumdaydı. Asıl sorun iki katmanlıydı:

1. **`ultralytics` paketi hiç kurulu değildi** — `requirements.txt`'te yorum satırı olarak bırakılmıştı, bu yüzden `YoloManager` modeli hiç yüklemeye teşebbüs etmiyordu.
2. Kurulumdan sonra bile, `torch` CUDA'lı sürüme (`+cu126`) geçirilirken **`torchvision` CPU-only kalmıştı**. pip, sürüm numarası aynı göründüğü için (`0.28.0` vs `0.28.0+cu126`) CUDA'lı torchvision'ı hiç kurmamıştı. Sonuç: torchvision'ın CUDA için derlenmemiş NMS (non-max suppression — YOLO'nun tespit kutularını birleştirdiği son adım) fonksiyonu **her tek inference çağrısında** hata veriyor, tespit listesi sessizce boş dönüyordu (hata konsola basılıyordu ama arayüzde görünmüyordu).

### 6.2 Çözüm
- `ultralytics`, CUDA'lı `torch`/`torchvision` (cu126 index) kuruldu.
- `torchvision`, `--force-reinstall` ile **CUDA'lı sürüme** (`0.28.0+cu126`) zorla yükseltildi.
- Doğrulama: rastgele bir görüntüyle inference çalıştırıldı, önceki `torchvision::nms ... CUDA backend` hatası ortadan kalktı.
- `install.py`'deki GPU kurulum adımına `--force-reinstall` eklendi — bu senkron sorunu bir daha sessizce oluşmasın diye.

### 6.3 Otomatik Kurulum Scripti (`install.py`)
Kurulumun bir daha gözden kaçmaması için proje köküne `install.py` eklendi. `python install.py` çalıştırıldığında:
1. `requirements.txt` bağımlılıklarını kurar.
2. `nvidia-smi` ile GPU tespiti yapar — varsa CUDA'lı, yoksa CPU-only torch/torchvision kurar.
3. `ultralytics`'i kurar.
4. `weights/best.pt`'in gerçekten yüklenip yüklenmediğini ve CUDA'nın kullanılıp kullanılmadığını doğrulayıp raporlar.

### Etkilenen Dosyalar
`install.py`, `README.md` (kurulum talimatları güncellendi)

---

## 7. Algılama Modu Test Seçici

**İstek:** YOLO, HSV ve Hibrit algılama modlarını ayrı ayrı test edebilme imkânı.

**Yapılan:** "HSV Sadece Mod" checkbox'ı kaldırılıp yerine 3 seçenekli bir **"Algılama Modu"** açılır menüsü eklendi:
- **HİBRİT (YOLO+HSV)** — varsayılan: YOLO gövde tespiti + kutu içinde HSV hassas kilit.
- **SADECE YOLO** — HSV hassas kilit araması devre dışı, ham YOLO kutusu kullanılır.
- **SADECE HSV (Kırmızı)** — YOLO hiç çalışmaz, saf HSV renk tabanlı tespit.

`detection/hybrid_detector.py`'deki `HibritAlgilayici`'ye `algilama_modu` (`"HIBRIT"`/`"YOLO"`/`"HSV"`) alanı eklendi.

**Not:** Hibrit modda YOLO "kapı" görevi görür — YOLO hiçbir şey bulamazsa HSV hiç devreye girmez (HSV sadece YOLO kutusu içinde hassas nokta arar, bağımsız çalışmaz). Bu, mevcut mimarinin bilinçli bir tasarım kararı; değiştirilmesi ayrı bir karar gerektirir.

### Etkilenen Dosyalar
`detection/hybrid_detector.py`, `ui/main_window.py`

---

## 8. Arayüz Etiket Değişikliği

"◆ PID SERVO KONTROL" başlığı → **"◆ PID KATSAYI MANUEL AYARLAMA MENÜSÜ"** olarak değiştirildi (`ui/main_window.py`).

---

## 9. Test Durumu ve Sınırlamalar

Önemli bir dürüstlük notu: **bu oturumdaki tüm düzeltmeler, kamera fiziksel olarak sabit tutularak** (motor gerçek zamanlı kamerayı döndürmeden) test edildi. Yazılım mantığı (kod okuma, syntax/import kontrolleri, sentetik girdilerle pipeline testleri) doğrulandı, ancak **motor + kamera birlikte gerçek zamanlı çalışırken oluşabilecek kapalı-çevrim gecikmesi (feedback delay) hiç sınanmadı.**

Bu, özellikle şu noktada risk taşıyor: motor komut alıp fiziksel olarak dönene, kamera yeni açıyı yakalayana, görüntü işlenip PID'e geri ulaşana kadar geçen gerçek süre — statik kamera testlerinde bu gecikme sıfırdı, gerçek testte devreye girecek. Kontrol teorisinde, geri besleme döngüsünde gecikme varken agresif kazanç (`PID_KP=18` şu an oldukça yüksek) salınıma (hunting) yol açabilir.

**Önerilen ilk gerçek test protokolü:**
1. İlk testte `PID_KP`'yi geçici olarak düşürün (örn. 18 → 6-8).
2. Salınım (sağa-sola sallanma, merkezi geçip geri dönme) olup olmadığını gözlemleyin.
3. Salınım yoksa Kp'yi arayüzdeki canlı slider'dan kademeli artırarak en agresif kararlı noktayı bulun.

---

## 10. Açık Konular / Sonraki Adımlar

1. **⚠️ Senkron kontrolü gerekli:** `.ino` dosyasındaki `MAX_SPEED_NORMAL` şu anda `4000.0` (muhtemelen elle güncellendi), ancak `core/constants.py`'deki `STEPPER_MAX_SPEED_PPS` hâlâ `600.0`. Bu iki değer birbirini yansıtmalı — aksi halde Bölüm 3.1'de düzelttiğimiz "yazılım motordan daha hızlı komut gönderiyor" sorunu geri gelir. Gerçek motor testinden önce bu değer netleştirilip iki dosyada da eşitlenmeli.

2. **Motor güç kaynağı:** Step motorlar şu an Arduino'nun üzerindeki 5V hattından besleniyor. İki motorun (X+Y) eş zamanlı çektiği akım (~500-700mA+) bu hattı zorlayabilir, voltaj düşümüne (sag) ve dolayısıyla adım kaybına (stall) — hatta Arduino'nun kendi resetlenmesine (brownout) — yol açabilir. **Öneri:** ULN2003 sürücü kartlarını Arduino'dan bağımsız, yeterli akımlı (~5V/2A) ayrı bir kaynaktan besleyin; GND'yi Arduino ile ortaklaştırmayı unutmayın. Bu yapıldıktan sonra `MAX_SPEED_NORMAL`/`STEPPER_MAX_SPEED_PPS` değerleri güvenle yeniden yükseltilebilir.

3. **Limit switch homing devre dışı:** `.ino`'nun `setup()` fonksiyonunda `autoHome()` çağrısı yorum satırına alınmış durumda (`//Limit Switch Eklendiğinde Silinecek`) — sistem şu an açılışta bulunduğu fiziksel pozisyonu sıfır kabul ediyor. Limit switch'ler takıldığında bu satırın geri açılması gerekiyor.

4. **Kapalı-çevrim canlı testi henüz yapılmadı** — Bölüm 9'da belirtildiği gibi, motor+kamera birlikte hareket ederken oluşabilecek salınım/gecikme davranışı bir sonraki test aşamasında doğrulanmalı.

---

## 11. Değişen Dosyaların Özeti

| Dosya | Değişiklik Türü |
|---|---|
| `communication/serial_manager.py` | Baştan yazıldı — tek port, yeni protokol, eksen dönüşümleri |
| `ardu/X_Y_oriented_step_motor_fully_functional/*.ino` | F1/lazer desteği, Serial timeout, hız sabitleri |
| `ui/main_window.py` | Seri port arayüzü, hedef seçim histerezisi, fiziksel hız senkronu, önleme eşiği, radar referansı, aynalama varsayılanı, algılama modu seçici, PID etiketi |
| `tracking/tracker.py` | PID türev filtresi |
| `core/constants.py` | Yeni sabitler: `SERVO_MAX_DEG_PER_SEC`, `STEPPER_MAX_SPEED_PPS`, `KILIT_HISTEREZIS_PAYI`, `HIZ_ONLEME_ESIK_PXPS` |
| `detection/hybrid_detector.py` | `algilama_modu` (HİBRİT/YOLO/HSV) desteği |
| `install.py` | Yeni — otomatik kurulum + GPU/CUDA doğrulama scripti |
| `README.md` | Kurulum talimatları güncellendi |

---

*Bu rapor, 25 Ağustos 2026 tarihli hata ayıklama ve iyileştirme oturumunun teknik özetidir.*
