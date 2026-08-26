"""
Arduino seri haberleşme modülü.

KOMUT PROTOKOLÜ (X_Y_oriented_step_motor_fully_functional.ino ile uyumlu):
    Tek Arduino, tek seri port — hem X (pan) hem Y (tilt) motorunu sürer.

    Hareket : "<X_aci>,<Y_aci>\\n"  örn. "045.0,090.0\\n"   (X: 0°–90°, Y: 0°–180°)
    Home    : "HOME\\n"                                     (limit switch ile sıfırlama, merkez X=45/Y=90)
    Ateş    : "F1\\n"                                        (LASER pinini HIGH yapar; sonraki komut LOW'a çeker)

    Not (Y ekseni ofseti ve yönü):
    Arduino'daki Y ekseni 0°–180° mutlak açı olarak tanımlı ve "HOME" komutu
    (.ino içinde autoHome(45.0, 90.0) çağrısı) merkezi Y=90° kabul ediyor —
    ÖNCEDEN burada yanlışlıkla 45° yazıyordu, .ino'daki gerçek HOME hedefiyle
    (90°) uyuşmuyordu; bu tutarsızlık düzeltildi. Uygulama içindeki servo_tilt
    değeri ise -tilt_menzili..+tilt_menzili (0 = merkez, varsayılan ±30°,
    menüden ayarlanabilir) aralığında üretiliyor. Bu yüzden gönderirken
    TILT_OFFSET_ARDUINO (90°) eklenir.
    Ayrıca Y motoru da X gibi fiziksel olarak ters bağlı: servo_tilt arttıkça
    (hedef ekranda aşağı gittikçe) motorun gerçekte hedefin ters yönüne
    dönmesi gerekiyor (donanımda doğrulandı — bkz. Y_arduino = 90 - tilt_aci).
    Ham tilt değeri ofsetsiz gönderilseydi negatif değerler Arduino'nun
    constrain(0, 180) sınırında 0'a kırpılır ve aşağı hareket çalışmazdı.

    Not (X ekseni yönü ve merkez ofseti):
    Motorun fiziksel yönü sağdan-sola, uygulamadaki pan_aci ise soldan-sağa
    artıyor (motor ile yazılımın sıfır noktası/yönü ters). Ayrıca X ekseninin
    GERÇEK fiziksel/güvenli sınırı .ino içinde 0°-90° (MAX_ANGLE_X=90) —
    yazılımın kendi azimut modeli (0°-135°, MERKEZ_AZIMUT=67.5) bundan daha
    geniş. Bu yüzden düz bir ofset yetmiyor: PAN_OLCEK (90/135) ile 135°'lik
    yazılım aralığı 90°'lik fiziksel aralığa sıkıştırılıp PAN_ARDUINO_MERKEZ
    (45°, .ino'daki autoHome(45.0, 90.0) ile eşleşir) etrafına ofsetlenir:

        x_arduino = PAN_ARDUINO_MERKEZ - (pan_aci - PAN_MERKEZ_YAZILIM) * PAN_OLCEK

    Yazılımda pan_aci=67.5 (ekranın ortası) -> Arduino'ya 45° (HOME merkezi);
    yazılımda 0 (tam sol) -> Arduino'ya 90°; yazılımda 135 (tam sağ) ->
    Arduino'ya 0° gönderilir — tüm aralık 0°-90° içinde kalır.

    NOT: 45° merkez, X ekseninin şu anki 0°-90° yazılımsal sınırına göre
    seçilmiş geçici bir değerdir (bkz. README.md sonundaki not) — motorun
    gerçek mekanik menzili netleştikçe değişebilir.
"""

import time
from typing import Optional

import serial
import serial.tools.list_ports


class ArduinoSeriManager:
    """
    Tek Arduino'ya (X-Pan + Y-Tilt birleşik) seri port yönetimi.
    """

    # ── Protokol ayarları ──
    MIN_GONDERIM_ARALIGI = 0.020  # 20 ms → 50 Hz
    VARSAYILAN_BAUD      = 115200

    # Arduino'daki Y ekseni mutlak açı merkezi (autoHome(45.0, 90.0) ile eşleşir)
    TILT_OFFSET_ARDUINO = 90.0

    # Uygulamadaki pan ekseninin üst sınırı (core/constants.py -> SERVO_PAN_MAX
    # ile AYNI OLMALI). Yazılımın 0°-135°'lik azimut modelini Arduino'nun
    # gerçek fiziksel X sınırına (0°-90°) oranlamak için kullanılır — bkz.
    # yukarıdaki modül docstring'i "Not (X ekseni yönü ve merkez ofseti)".
    PAN_EKSEN_MAKS = 135.0

    # Uygulamadaki pan ekseninin kendi merkezi (core/constants.py ->
    # MERKEZ_AZIMUT ile AYNI OLMALI).
    PAN_MERKEZ_YAZILIM = 67.5

    # Arduino'daki X ekseninin GERÇEK fiziksel/güvenli sınırı ve merkezi
    # (.ino MAX_ANGLE_X=90, autoHome(45.0, 90.0) ile eşleşir). GEÇİCİ değer —
    # bkz. README.md sonundaki not.
    PAN_ARDUINO_MAKS = 90.0
    PAN_ARDUINO_MERKEZ = 45.0
    PAN_OLCEK = PAN_ARDUINO_MAKS / PAN_EKSEN_MAKS  # 90/135 ≈ 0.667

    def __init__(self):
        self.port: Optional[serial.Serial] = None
        self.port_adi = ""
        self.baud = self.VARSAYILAN_BAUD
        self._son_gonderim = 0.0

    # ── Port Yönetimi ──

    @staticmethod
    def mevcut_portlar():
        return [p for p, _, _ in serial.tools.list_ports.comports()]

    def baglan(self, port: str, baud: int = VARSAYILAN_BAUD) -> bool:
        """Arduino'ya bağlan. Başarı durumunu döner."""
        self.baud = baud
        if not port:
            return False
        try:
            self.port = serial.Serial(port, baud, timeout=1)
            self.port_adi = port
            print(f"[ARDUINO] {port} @ {baud} baud — bağlandı")
            return True
        except serial.SerialException as e:
            print(f"[HATA] Port {port}: {e}")
            return False

    def baglantiyi_kes(self):
        if self.port and self.port.is_open:
            self.port.close()
            print("[ARDUINO] bağlantı kesildi")
        self.port = None

    @property
    def bagli(self):
        return bool(self.port and self.port.is_open)

    # ── Komut Gönderimi ──

    def gonder(self, pan_aci: float, tilt_aci: float):
        """
        Pan ve Tilt açılarını tek Arduino'ya gönderir.
        Hız sınırı: 50 Hz (20 ms aralık).

        Protokol: "<X>,<Y>\\n"  örn. "045.0,090.0\\n"
            X = PAN_ARDUINO_MERKEZ - (pan_aci - PAN_MERKEZ_YAZILIM) * PAN_OLCEK
                (motorun fiziksel yönü yazılımla ters + 135°'lik yazılım aralığı 90°'lik
                fiziksel aralığa sıkıştırılır — bkz. modül docstring'i)
            Y = TILT_OFFSET_ARDUINO - tilt_aci (motor Y ekseninde de fiziksel olarak ters bağlı — donanımda
                doğrulandı; merkez 90°, tilt_menzili ±30° iken Arduino'nun 0-180 mutlak ekseninde 120..60'a
                karşılık gelir — tilt_menzili menüden büyütülürse bu aralık genişler)
        """
        simdi = time.time()
        if simdi - self._son_gonderim < self.MIN_GONDERIM_ARALIGI:
            return  # Hız limiti aşıldı — atla

        if not (self.port and self.port.is_open):
            return

        try:
            x_arduino = self.PAN_ARDUINO_MERKEZ - (pan_aci - self.PAN_MERKEZ_YAZILIM) * self.PAN_OLCEK
            y_arduino = self.TILT_OFFSET_ARDUINO - tilt_aci
            cmd = f"{x_arduino:06.1f},{y_arduino:06.1f}\n"
            self.port.write(cmd.encode("utf-8"))
            # print(f"[ARDUINO] ← {cmd.strip()}")  # DEBUG: yavaşlatır, gerekince aç

            self._son_gonderim = simdi

        except serial.SerialException as e:
            print(f"[SERİ HATA] Bağlantı koptu: {e}")
            self.baglantiyi_kes()

    def home_komutu_gonder(self):
        """
        Arduino'ya homing komutu gönderir (limit switch ile sıfırlama, ardından X=45/Y=90 merkeze gider).
        Format: "HOME\\n"
        """
        if self.port and self.port.is_open:
            try:
                self.port.write(b"HOME\n")
                print("[ARDUINO] Home komutu: HOME")
            except serial.SerialException as e:
                print(f"[SERİ HATA] Bağlantı koptu: {e}")
                self.baglantiyi_kes()

    def ates_komutu_gonder(self):
        """
        Arduino'ya ateş komutu gönderir (LASER pinini HIGH yapar; bir sonraki
        komutta — hareket veya HOME — Arduino LASER'ı tekrar LOW'a çeker).
        Format: "F1\\n"
        """
        if self.port and self.port.is_open:
            try:
                self.port.write(b"F1\n")
                print("[ARDUINO] Ateş komutu: F1")
            except serial.SerialException as e:
                print(f"[SERİ HATA] Bağlantı koptu: {e}")
                self.baglantiyi_kes()
