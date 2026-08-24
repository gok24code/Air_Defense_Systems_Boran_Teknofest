"""
Arduino seri haberleşme modülü.

KOMUT PROTOKOLÜ (X_Y_oriented_step_motor_fully_functional.ino ile uyumlu):
    Tek Arduino, tek seri port — hem X (pan) hem Y (tilt) motorunu sürer.

    Hareket : "<X_aci>,<Y_aci>\\n"  örn. "067.5,045.0\\n"   (X: 0°–180°, Y: 0°–180°)
    Home    : "HOME\\n"                                     (limit switch ile sıfırlama, merkez X=90/Y=45)
    Ateş    : "F1\\n"                                        (LASER pinini HIGH yapar; sonraki komut LOW'a çeker)

    Not (Y ekseni ofseti):
    Arduino'daki Y ekseni 0°–180° mutlak açı olarak tanımlı ve "HOME" komutu
    merkezi Y=45° kabul ediyor. Uygulama içindeki servo_tilt değeri ise
    -30°..+30° (0 = merkez) aralığında üretiliyor. Bu yüzden gönderirken
    TILT_OFFSET_ARDUINO (45°) eklenir: Y_arduino = 45 + tilt_aci.
    Ham tilt değeri ofsetsiz gönderilseydi negatif değerler Arduino'nun
    constrain(0, 180) sınırında 0'a kırpılır ve aşağı hareket çalışmazdı.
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

    # Arduino'daki Y ekseni mutlak açı merkezi (autoHome(90.0, 45.0) ile eşleşir)
    TILT_OFFSET_ARDUINO = 45.0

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

        Protokol: "<X>,<Y>\\n"  örn. "067.5,045.0\\n"
            X = pan_aci (0°–180°, uygulamada 0°–135° kullanılıyor)
            Y = TILT_OFFSET_ARDUINO + tilt_aci (uygulamadaki -30..+30 aralığı Arduino'nun 0-180 mutlak ekseninde 15..75'e karşılık gelir)
        """
        simdi = time.time()
        if simdi - self._son_gonderim < self.MIN_GONDERIM_ARALIGI:
            return  # Hız limiti aşıldı — atla

        if not (self.port and self.port.is_open):
            return

        try:
            y_arduino = self.TILT_OFFSET_ARDUINO + tilt_aci
            cmd = f"{pan_aci:06.1f},{y_arduino:06.1f}\n"
            self.port.write(cmd.encode("utf-8"))
            # print(f"[ARDUINO] ← {cmd.strip()}")  # DEBUG: yavaşlatır, gerekince aç

            self._son_gonderim = simdi

        except serial.SerialException as e:
            print(f"[SERİ HATA] Bağlantı koptu: {e}")
            self.baglantiyi_kes()

    def home_komutu_gonder(self):
        """
        Arduino'ya homing komutu gönderir (limit switch ile sıfırlama, ardından X=90/Y=45 merkeze gider).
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
