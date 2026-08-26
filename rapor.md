# BORAN Hava Savunma Sistemi — Hata Ayıklama Raporu

**Tarih:** 26 Ağustos 2026
**Konu:** Y ekseni step motor yön kalibrasyonu, hedef takibinin servo hareketi sırasında donması sorunu ve dikey görüş açısı (DGÖV) parametrikleştirilmesi
**Kapsam:** `communication/`, `tracking/`, `ui/`, `core/`, `ardu/X_Y_oriented_step_motor_fully_functional/`

---

## 1. Özet

Bu oturumda üç ayrı sorun bildirilmiş, kök sebepleri izole edilerek giderilmiştir:

1. **Y ekseni motorunun tepki vermemesi** — hedef dikey eksende hareket ettirildiğinde motorda herhangi bir hareket (adım sesi) gözlemlenmemiştir.
2. **Hedef takibinin servo döndükçe donması** — sistem bir hedefe ilk kilitlendiğinde doğru yöne dönmekte, ancak hedef hareketine devam ettikçe (veya servo merkez konumdan uzaklaştıkça) motor güncellemeyi bırakmakta; hedef kaybolup yeniden algılandığında ise tekrar kilitlenebilmektedir.
3. **Dikey görüş açısının sabit ve ayarlanamaz olması** — görüntünün alt/üst sınırlarına karşılık gelen açı değeri kod içinde sabit tanımlanmış olup arayüzden değiştirilememektedir.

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

Değişiklik sahada test edilmiş, Y ekseni motorunun beklenen yönde ve kesintisiz hareket ettiği doğrulanmıştır. İlgili modül dokümantasyonu (docstring) bu tespiti yansıtacak şekilde güncellenmiştir. Tanılama amacıyla eklenen konsol/Seri Port çıktıları, ileride benzer bir sorun yaşanması ihtimaline karşı kod içinde bırakılmıştır.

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

Sonuç olarak servo, görüş açısının (GÖV) yarısından fazla dönerek 67.5° referansından uzaklaştığında, hedef fiziksel olarak görüş alanının tam ortasında olsa dahi "uygun hedef" listesinden düşmekte, öncelikli hedef `None` olarak değerlendirilmekte ve servo son konumunda sabit kalmaktaydı. Hedefin kaybolup yeniden algılanması yeni bir eşleşme/kilit döngüsü başlattığından, tesadüfen uygun aralığa denk gelindiğinde tekrar kilitlenme izlenimi oluşmaktaydı. Kod içinde bu konuya dair yarım bırakılmış bir önceki düzeltme notu da tespit edilmiştir; yalnızca takip motoruna (`HedefTakipMotoru`) giden açı referansı düzeltilmiş, ancak hedef seçimi ve delta hesaplamasında kullanılan referans gözden kaçırılmıştır.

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
- `ui/main_window.py`'ye, mevcut "GÖRÜŞ AÇISI (GÖV)" slider'ının hemen altına **"DİKEY GÖRÜŞ AÇISI"** başlıklı yeni bir slider eklenmiştir (aralık: 20°–90°, varsayılan: 45°). Slider değeri değiştikçe hem takip motoruna hem de görüntü widget'ına iletilmektedir.
- `ui/camera_view.py`'deki simülasyon modu çiziminde tespit edilen `25.0` tutarsızlığı giderilmiş, hesaplama aynı `dikey_gov` değerine bağlanmıştır.

Bu değişiklikle görüntünün alt/üst sınırlarına karşılık gelen açı, sabit ±22.5° yerine arayüzden 20°–90° (±10°–±45°) aralığında ayarlanabilir hâle getirilmiştir.

### 4.4 Önemli Not
Bu slider, ekran pikselinin karşılık geldiği **hesaplanan** elevasyon açısını (`hedef.yukselti_aci` alanı) ve simülasyon modundaki hedef konum eşlemesini genişletmektedir. Y ekseni step motorunun **fiziksel** hareket aralığı bundan etkilenmemektedir; bu aralık ayrıca `core/constants.py` içindeki `SERVO_TILT_MIN`/`SERVO_TILT_MAX` sabitleri ve Arduino tarafındaki `MAX_ANGLE_Y` soft-limit değeri ile yönetilmektedir. Kamera modunda motor komutu doğrudan piksel farkından hesaplandığından bu slider'dan bağımsız çalışmaktadır.

### 4.5 Etkilenen Dosyalar
`core/constants.py`, `tracking/tracker.py`, `ui/main_window.py`, `ui/camera_view.py`

---

## 5. Yatay Görüş Açısı (GÖV) Varsayılan Değeri

Yatay görüş açısının varsayılan değeri, talep üzerine `60°`'den `90°`'ye çıkarılmıştır (`core/constants.py`, `VARSAYILAN_GOV`). Değer, arayüzdeki mevcut GÖV slider'ının (20°–120°) aralığı içinde kaldığından başka bir düzenleme gerekmemiştir.

---

## 6. Değişen Dosyaların Özeti

| Dosya | Değişiklik Türü |
|---|---|
| `communication/serial_manager.py` | Y ekseni yön dönüşümü düzeltildi (`+tilt_aci` → `-tilt_aci`), docstring güncellendi |
| `ardu/X_Y_oriented_step_motor_fully_functional/*.ino` | Y ekseni için tanılama (Serial) çıktısı eklendi |
| `ui/main_window.py` | Hedef seçimi/ateş/delta hesabında sabit `self.azimut` yerine `durum.servo_pan` kullanımı; Y ekseni tanılama çıktısı; DGÖV slider'ı ve ilgili olay işleyicisi; GÖV varsayılan değeri |
| `tracking/tracker.py` | `_px_yukselti()` fonksiyonu ve `guncelle()` metodu dikey görüş açısı parametresi alacak şekilde güncellendi |
| `ui/camera_view.py` | Simülasyon modu çiziminde dikey açı sabiti (`25.0`) kaldırıldı, `dikey_gov`'a bağlandı |
| `core/constants.py` | `VARSAYILAN_DIKEY_GOV`, `DIKEY_GOV_MIN`, `DIKEY_GOV_MAX` sabitleri eklendi; `VARSAYILAN_GOV` 90°'ye güncellendi |

---

*Bu rapor, 26 Ağustos 2026 tarihli hata ayıklama oturumunun teknik özetidir.*
