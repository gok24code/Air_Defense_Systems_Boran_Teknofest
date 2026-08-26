# BORAN Hava Savunma Sistemi — Hata Ayıklama Raporu

**Tarih:** 26 Ağustos 2026
**Konu:** Y ekseni step motor yön ve merkez ofseti kalibrasyonu, hedef takibinin servo hareketi sırasında donması sorunu, dikey görüş açısı (DGÖV) ve tilt menzili parametrikleştirilmesi, limit switch homing'in devreye alınması
**Kapsam:** `communication/`, `tracking/`, `ui/`, `core/`, `ardu/X_Y_oriented_step_motor_fully_functional/`

---

## 1. Özet

Bu oturumda beş ayrı sorun/istek bildirilmiş, kök sebepleri izole edilerek giderilmiştir:

1. **Y ekseni motorunun tepki vermemesi** — hedef dikey eksende hareket ettirildiğinde motorda herhangi bir hareket (adım sesi) gözlemlenmemiştir.
2. **Hedef takibinin servo döndükçe donması** — sistem bir hedefe ilk kilitlendiğinde doğru yöne dönmekte, ancak hedef hareketine devam ettikçe (veya servo merkez konumdan uzaklaştıkça) motor güncellemeyi bırakmakta; hedef kaybolup yeniden algılandığında ise tekrar kilitlenebilmektedir.
3. **Dikey görüş açısının sabit ve ayarlanamaz olması** — görüntünün alt/üst sınırlarına karşılık gelen açı değeri kod içinde sabit tanımlanmış olup arayüzden değiştirilememektedir.
4. **Y ekseninin en üst/alt noktalarda fiziksel olarak sabit kalması** — hedef ekranın en üstündeyken motorun beklenen açıya (120°–150° aralığı) ulaşamayıp erken bir noktada mekanik olarak sıkışması.
5. **Limit switch'lerin donanıma takılmış olması** — daha önce yazılımda geçici olarak devre dışı bırakılan gerçek homing (sıfırlama) mekanizmasının artık devreye alınabilir olması.

Tüm düzeltmeler sahada gerçek donanımla test edilmiş ve sistemin beklenen şekilde çalıştığı doğrulanmıştır.

Aşağıda her madde; **bildirilen belirti**, **kök sebep**, **uygulanan çözüm** ve **etkilenen dosyalar** başlıkları altında ayrıntılandırılmıştır.

---

## 2. Y Ekseni Motorunun Tepki Vermemesi

### 2.1 Bildirilen Belirti
Hedef görüntüde dikey eksende oynatıldığında Y ekseni step motorunda herhangi bir adım sesi duyulmamış, motorun tilt komutlarına tepki vermediği gözlemlenmiştir.

### 2.2 Tanılama
Sorunun yazılım kaynaklı mı (hesaplanan açı hiç değişmiyor / komut gönderilmiyor) yoksa donanım kaynaklı mı (komut Arduino'ya ulaşıyor ama motor dönmüyor) olduğunu ayırt etmek amacıyla iki noktaya geçici tanılama (debug) çıktısı eklenmiştir:

- `ui/main_window.py` içinde, Y ekseni komutu her gerçekten değiştiğinde hesaplanan piksel hatası, servo açısı ve Arduino'ya gönderilecek nihai değerin konsola basılması sağlanmıştır.
- `ardu/.../X_Y_oriented_step_motor_fully_functional.ino` içinde, her hareket komutunda hedef açı, hedef adım sayısı ve motorun o anki adım pozisyonunun Seri Port Ekranı'na (Serial Monitor) yazdırılması sağlanmıştır.

Yapılan test sonucunda, hesaplanan ve gönderilen Y açı değerlerinin **ters yönde** üretildiği doğrulanmıştır: yazılım hedefi bir yöne yönlendirmek için açıyı artırırken, motorun fiziksel olarak ters yöne dönmesi gerektiği görülmüştür.

### 2.3 Kök Sebep
`communication/serial_manager.py` içinde X ekseni için motorun fiziksel yönünün yazılımla ters olduğu daha önce tespit edilmiş ve `x_arduino = PAN_EKSEN_MAKS - pan_aci` dönüşümüyle telafi edilmişti. Y ekseni için ise böyle bir yön telafisi uygulanmamış, yalnızca merkez ofseti eklenmişti (`y_arduino = TILT_OFFSET_ARDUINO + tilt_aci`). Y motorunun da X motoru gibi fiziksel olarak ters bağlı olduğu, ancak bu durumun yazılıma yansıtılmadığı belirlenmiştir.

### 2.4 Uygulanan Çözüm
`communication/serial_manager.py` içindeki `gonder()` fonksiyonunda Y ekseni dönüşümü, X eksenindeki yön telafisiyle tutarlı olacak şekilde değiştirilmiştir:

```python
y_arduino = TILT_OFFSET_ARDUINO - tilt_aci   # önceki: TILT_OFFSET_ARDUINO + tilt_aci
```

Değişiklik sahada test edilmiş, Y ekseni motorunun beklenen yönde hareket ettiği doğrulanmıştır. Tanılama amacıyla eklenen konsol/Seri Port çıktıları, ileride benzer bir sorun yaşanması ihtimaline karşı kod içinde bırakılmıştır.

### 2.5 Etkilenen Dosyalar
`communication/serial_manager.py`, `ui/main_window.py`, `ardu/X_Y_oriented_step_motor_fully_functional/X_Y_oriented_step_motor_fully_functional.ino`

---

## 3. Hedef Takibinin Servo Hareketi Sırasında Donması

### 3.1 Bildirilen Belirti
Bir hedefe ilk kilitlenme anında sistemin doğru yöne döndüğü, ancak hedef hareketine devam ettikçe servo pozisyonunun güncellenmediği; hedef görüntüden çıkıp yeniden girdiğinde ise takibin tekrar başlayabildiği bildirilmiştir.

### 3.2 Kök Sebep
`ui/main_window.py` içinde `self.azimut` değişkeni, program başlangıcında bir kez `MERKEZ_AZIMUT` (67.5°) olarak atanmakta ve bu atamadan sonra **hiçbir yerde güncellenmemekteydi**. Buna karşın:

- Hedefin sisteme göre mutlak açısı (`hedef.aci`), servo'nun **gerçek, anlık** konumu (`durum.servo_pan`) referans alınarak hesaplanmaktaydı.
- Ateş adayı filtresi (`_ates_et`), hedef önceliklendirme filtresi (`_guncelle` içindeki `uygun` listesi) ve simülasyon modu delta hesabı ise hâlâ **sabit** `self.azimut` değerine göre karşılaştırma yapmaktaydı.

Sonuç olarak servo, görüş açısının (GÖV) yarısından fazla dönerek 67.5° referansından uzaklaştığında, hedef fiziksel olarak görüş alanının tam ortasında olsa dahi "uygun hedef" listesinden düşmekte, öncelikli hedef `None` olarak değerlendirilmekte ve servo son konumunda sabit kalmaktaydı. Hedefin kaybolup yeniden algılanması yeni bir eşleşme/kilit döngüsü başlattığından, tesadüfen uygun aralığa denk gelindiğinde tekrar kilitlenme izlenimi oluşmaktaydı.

### 3.3 Uygulanan Çözüm
`ui/main_window.py` içinde, sabit `self.azimut` yerine servo'nun gerçek anlık konumu olan `self.durum.servo_pan` kullanılacak şekilde üç noktada düzeltme yapılmıştır:

- Ateş adayı filtresi (`_ates_et` fonksiyonu),
- Hedef önceliklendirme/kilit filtresi (`_guncelle` fonksiyonu, `uygun` listesi),
- Simülasyon modu delta_x hesabı (`_guncelle` fonksiyonu).

Bu değişiklikle hedef seçimi ve konum hatası hesaplaması, servo'nun döndüğü her açıda kameranın gerçekte baktığı yöne göre yapılmakta; servo pan/tilt ekseninde ne kadar dönerse dönsün, hedef kilitli kaldığı sürece kesintisiz takip sağlanmaktadır.

### 3.4 Etkilenen Dosyalar
`ui/main_window.py`

---

## 4. Dikey Görüş Açısının (DGÖV) Parametrikleştirilmesi

### 4.1 Bildirilen İstek
Görüntünün alt ve üst sınırlarına karşılık gelen dikey açı aralığının genişletilmesi ve bu aralığın arayüzden manuel olarak ayarlanabilir hâle getirilmesi talep edilmiştir.

### 4.2 Mevcut Durum
`tracking/tracker.py` içindeki `_px_yukselti()` fonksiyonunda dikey görüş açısı `22.5°` (toplam 45°) olarak sabit kodlanmış durumdaydı: görüntünün en üstü daima +22.5°, en altı daima −22.5° olarak hesaplanmaktaydı. Bu değer, yatay görüş açısından (GÖV) farklı olarak arayüzden değiştirilememekteydi. Ayrıca `ui/camera_view.py` içindeki simülasyon modu çiziminde, aynı açının piksele geri çevrilmesinde `25.0` değeri kullanıldığı, bunun `22.5` ile tutarsız olduğu tespit edilmiştir.

### 4.3 Uygulanan Çözüm
- `core/constants.py`'ye `VARSAYILAN_DIKEY_GOV` (45.0), `DIKEY_GOV_MIN` (20) ve `DIKEY_GOV_MAX` (90) sabitleri eklenmiştir.
- `tracking/tracker.py` içindeki `_px_yukselti()` fonksiyonu ve `guncelle()` metodu, sabit `22.5` değeri yerine dışarıdan parametre olarak alınan `dikey_gov/2` değerini kullanacak şekilde güncellenmiştir.
- `ui/main_window.py`'ye, mevcut "GÖRÜŞ AÇISI (GÖV)" slider'ının hemen altına **"DİKEY GÖRÜŞ AÇISI"** başlıklı yeni bir slider eklenmiştir (aralık: 20°–90°, varsayılan: 45°).
- `ui/camera_view.py`'deki simülasyon modu çiziminde tespit edilen `25.0` tutarsızlığı giderilmiş, hesaplama aynı `dikey_gov` değerine bağlanmıştır.

### 4.4 Önemli Not
Bu slider, ekran pikselinin karşılık geldiği **hesaplanan** elevasyon açısını (`hedef.yukselti_aci` alanı) ve simülasyon modundaki hedef konum eşlemesini genişletmektedir; Y ekseni step motorunun **fiziksel** hareket menzili ayrı bir mekanizmayla yönetilmektedir (bkz. Bölüm 6).

### 4.5 Etkilenen Dosyalar
`core/constants.py`, `tracking/tracker.py`, `ui/main_window.py`, `ui/camera_view.py`

---

## 5. Yatay Görüş Açısı (GÖV) Varsayılan Değeri

Yatay görüş açısının varsayılan değeri, talep üzerine `60°`'den `90°`'ye çıkarılmıştır (`core/constants.py`, `VARSAYILAN_GOV`). Değer, arayüzdeki mevcut GÖV slider'ının (20°–120°) aralığı içinde kaldığından başka bir düzenleme gerekmemiştir.

---

## 6. Y Ekseninin Uç Noktalarda Fiziksel Olarak Sıkışması

### 6.1 Bildirilen Belirti
Hedef ekranın en üst noktasına getirildiğinde Y ekseni motorunun beklenen açıya (yaklaşık 120°–150° aralığı) ulaşamadan fiziksel olarak sabit bir noktada kaldığı, hareketin ilerlemediği bildirilmiştir.

### 6.2 Kök Sebep
`.ino` dosyasındaki `HOME` komutu Y eksenini **90°** merkezine götürmektedir (`autoHome(90.0, 90.0)`), ancak `communication/serial_manager.py` içindeki `TILT_OFFSET_ARDUINO` sabiti yanlışlıkla **45°** olarak tanımlanmıştı. Bu uyuşmazlık nedeniyle uygulama, motoru olması gerekenden farklı ve kaymış bir merkez etrafında, dar bir açı penceresinde (15°–75°) çalıştırmaya çalışmakta; bu da beklenen uç noktalara ulaşılamamasına ve motorun mekanik olarak zorlanmasına yol açmaktaydı. Ayrıca bu açı penceresinin genişliği (`SERVO_TILT_MIN`/`SERVO_TILT_MAX`, ±30°) sabit kodlanmış olup arayüzden ayarlanamamaktaydı.

### 6.3 Uygulanan Çözüm
- `communication/serial_manager.py` içindeki `TILT_OFFSET_ARDUINO` değeri, `.ino`'daki gerçek `HOME` merkeziyle eşleşecek şekilde **45.0 → 90.0** olarak düzeltilmiş, ilgili docstring güncellenmiştir.
- `core/constants.py`'ye `VARSAYILAN_TILT_MENZIL` (30.0), `TILT_MENZIL_MIN` (10) ve `TILT_MENZIL_MAX` (90) sabitleri eklenmiştir.
- `ui/main_window.py`'ye **"TİLT MENZİLİ (Y EKSENİ)"** başlıklı yeni bir slider eklenmiştir; bu slider hem servo pozisyon sınırını hem de PID çıkış kelepçesini (`pid_tilt` clamp) canlı olarak günceller, böylece motorun gerçek fiziksel menzili koddan tekrar derleme yapılmadan, sahada kademeli olarak ayarlanabilir hâle gelmiştir.

Bu düzeltmeyle birlikte varsayılan ±30° menzilde uç noktalar Arduino'ya 60°–120° olarak gönderilmekte; menzil slider'dan büyütüldükçe (örn. ±60°) uç noktalar 30°–150°'ye kadar genişlemektedir. Sahada yapılan testte Y ekseninin artık beklenen aralıkta ve sorunsuz çalıştığı doğrulanmıştır.

### 6.4 Etkilenen Dosyalar
`communication/serial_manager.py`, `core/constants.py`, `ui/main_window.py`

---

## 7. Limit Switch Homing'in Devreye Alınması

### 7.1 Durum
Limit switch'ler donanıma fiziksel olarak takılmıştır. Daha önce `.ino` dosyasının `setup()` fonksiyonunda, limit switch henüz takılı olmadığı için gerçek homing (`autoHome()`) çağrısı yorum satırına alınmış; bunun yerine sistem her açılışta bulunduğu keyfi fiziksel pozisyonu "0" kabul edecek şekilde geçici bir geçici çözüm (`stepperX/Y.setCurrentPosition(0)`) kullanıyordu. Bu durum, açılar arasındaki mutlak/tekrarlanabilir referansın belirsiz kalmasına neden oluyordu.

### 7.2 Uygulanan Çözüm
`ardu/.../X_Y_oriented_step_motor_fully_functional.ino` dosyasının `setup()` fonksiyonunda:
- Geçici "olduğu yeri sıfır kabul et" bloğu kaldırılmıştır.
- Gerçek `autoHome(90.0, 90.0)` çağrısı devreye alınmıştır — sistem artık her açılışta limit switch'leri arayıp sıfırlamakta, ardından X=90°/Y=90° merkeze gitmektedir.
- Kod içindeki artık geçerliliğini yitirmiş "limit switch homing için tasarım değiştirilecek" notu temizlenmiştir.

Bu değişiklikle birlikte sistemin açılar arası mutlak referansı artık her güç veriliminde tekrarlanabilir ve tutarlı hâle gelmiştir.

### 7.3 Etkilenen Dosyalar
`ardu/X_Y_oriented_step_motor_fully_functional/X_Y_oriented_step_motor_fully_functional.ino`

---

## 8. Saha Testi Sonucu

Yukarıdaki tüm düzeltmeler gerçek donanım üzerinde test edilmiş; Y ekseninin doğru yönde, doğru merkez etrafında ve beklenen açı aralığında hareket ettiği, hedef takibinin servo geniş açıyla döndüğünde de kesintisiz sürdüğü ve limit switch homing'in sorunsuz çalıştığı doğrulanmıştır.

---

## 9. Değişen Dosyaların Özeti

| Dosya | Değişiklik Türü |
|---|---|
| `communication/serial_manager.py` | Y ekseni yön dönüşümü düzeltildi (`+tilt_aci` → `-tilt_aci`); merkez ofseti düzeltildi (`TILT_OFFSET_ARDUINO` 45° → 90°); docstring güncellendi |
| `ardu/X_Y_oriented_step_motor_fully_functional/*.ino` | Y ekseni için tanılama (Serial) çıktısı eklendi; geçici "sıfır kabul et" bloğu kaldırılıp gerçek `autoHome(90.0, 90.0)` devreye alındı; güncelliğini yitirmiş yorumlar temizlendi |
| `ui/main_window.py` | Hedef seçimi/ateş/delta hesabında sabit `self.azimut` yerine `durum.servo_pan` kullanımı; Y ekseni tanılama çıktısı; DGÖV slider'ı; Tilt Menzili slider'ı ve PID clamp'inin canlı güncellenmesi; GÖV varsayılan değeri |
| `tracking/tracker.py` | `_px_yukselti()` fonksiyonu ve `guncelle()` metodu dikey görüş açısı parametresi alacak şekilde güncellendi |
| `ui/camera_view.py` | Simülasyon modu çiziminde dikey açı sabiti (`25.0`) kaldırıldı, `dikey_gov`'a bağlandı |
| `core/constants.py` | `VARSAYILAN_DIKEY_GOV`, `DIKEY_GOV_MIN`, `DIKEY_GOV_MAX`, `VARSAYILAN_TILT_MENZIL`, `TILT_MENZIL_MIN`, `TILT_MENZIL_MAX` sabitleri eklendi; `VARSAYILAN_GOV` 90°'ye güncellendi |

---

*Bu rapor, 26 Ağustos 2026 tarihli hata ayıklama oturumunun teknik özetidir.*
