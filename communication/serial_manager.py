"""
Arduino seri haberleşme modülü.

KOMUT PROTOKOLÜ (Arduino .ino ile uyumlu):
    Pan  : "P<açı_0.1f>\\n"   örn. "P067.5\\n"   (0°–135°)
    Tilt : "T<açı_+0.1f>\\n"  örn. "T+02.3\\n"   (-30°–+30°)
    Ateş : "F1\\n"

NEDEN ESKİ FORMAT ÇALIŞMIYORDU?
    Eski: "x-67.5\\n"  →  eksi işareti hem ayraç hem negatif → çakışma
    Eski: "y--12.5\\n" →  negatif tilt'te çift tire oluşuyor → parse hatası
"""

import time
from enum import Enum
from typing import Optional

import serial
import serial.tools.list_ports


class SeriModu(Enum):
    ACI = "Açı (Pan/Tilt)"


class ArduinoSeriManager:
    """
    İki ayrı Arduino'ya (X-Pan ve Y-Tilt) seri port yönetimi.
    """

    # ── Protokol ayarları ──
    # 115200 baud: 8-bayt komut = 0.7 ms (9600'de 8.3 ms idi)
    # 20 ms aralık (50 Hz): Arduino son komutu buffer'dan çeker, eskiler çöpe gider
    MIN_GONDERIM_ARALIGI = 0.020  # 20 ms → 50 Hz
    VARSAYILAN_BAUD      = 115200

    def __init__(self):
        self.port_x: Optional[serial.Serial] = None   # Pan  (yatay)
        self.port_y: Optional[serial.Serial] = None   # Tilt (dikey)
        self.port_adi_x = ""
        self.port_adi_y = ""
        self.baud = self.VARSAYILAN_BAUD
        self._son_gonderim = 0.0

    # ── Port Yönetimi ──

    @staticmethod
    def mevcut_portlar():
        return [p for p, _, _ in serial.tools.list_ports.comports()]

    def baglan(self, port_x: str, port_y: str, baud: int = VARSAYILAN_BAUD):
        """Her iki Arduino'ya bağlan. Başarı durumunu döner."""
        self.baud = baud
        basarili = False
        if port_x:
            try:
                self.port_x = serial.Serial(port_x, baud, timeout=1)
                self.port_adi_x = port_x
                print(f"[X-PAN ] {port_x} @ {baud} baud — bağlandı")
                basarili = True
            except serial.SerialException as e:
                print(f"[HATA] X-Port {port_x}: {e}")
        if port_y:
            try:
                self.port_y = serial.Serial(port_y, baud, timeout=1)
                self.port_adi_y = port_y
                print(f"[Y-TILT] {port_y} @ {baud} baud — bağlandı")
                basarili = True
            except serial.SerialException as e:
                print(f"[HATA] Y-Port {port_y}: {e}")
        return basarili

    def baglantiyi_kes(self):
        for port, ad in [(self.port_x, "X"), (self.port_y, "Y")]:
            if port and port.is_open:
                port.close()
                print(f"[{ad}] bağlantı kesildi")
        self.port_x = self.port_y = None

    @property
    def bagli(self):
        return bool(
            (self.port_x and self.port_x.is_open) or
            (self.port_y and self.port_y.is_open)
        )

    # ── Komut Gönderimi ──

    def gonder(self, pan_aci: float, tilt_aci: float):
        """
        Pan ve Tilt açılarını ayrı Arduino'lara gönderir.
        Hız sınırı: 20 Hz (50 ms aralık).

        Protokol:
            X-port: "P{pan:06.1f}\\n"   örn. "P067.5\\n"
            Y-port: "T{tilt:+06.1f}\\n" örn. "T+02.3\\n" veya "T-12.5\\n"
        """
        simdi = time.time()
        if simdi - self._son_gonderim < self.MIN_GONDERIM_ARALIGI:
            return  # Hız limiti aşıldı — atla

        try:
            if self.port_x and self.port_x.is_open:
                # "P" ön eki + 6 karakter sabit genişlik (06.1f → 6 char, leading-zero padded)
                # Örn: pan=67.5  → "P0067.5\n"  (7 bytes + \n = 8 bytes)
                #      pan=135.0 → "P0135.0\n"
                #      pan=0.0   → "P0000.0\n"
                cmd = f"P{pan_aci:06.1f}\n"
                self.port_x.write(cmd.encode("utf-8"))
                # print(f"[X-PAN ] ← {cmd.strip()}")  # DEBUG: yavaşlatır, gerekince aç

            if self.port_y and self.port_y.is_open:
                # "T" ön eki + işaretli 7 karakter (+07.1f → 7 char dahil işaret)
                # Örn: tilt=+2.3  → "T+0002.3\n"  (8 bytes + \n = 9 bytes)
                #      tilt=-12.5 → "T-0012.5\n"
                #      tilt=0.0   → "T+0000.0\n"
                cmd = f"T{tilt_aci:+07.1f}\n"
                self.port_y.write(cmd.encode("utf-8"))
                # print(f"[Y-TILT] ← {cmd.strip()}")  # DEBUG

            self._son_gonderim = simdi

        except serial.SerialException as e:
            print(f"[SERİ HATA] Bağlantı koptu: {e}")
            self.baglantiyi_kes()

    def ates_komutu_gonder(self):
        """
        Her iki Arduino'ya ateş komutu gönderir.
        Format: "F1\\n"
        """
        cmd = b"F1\n"
        for port, ad in [(self.port_x, "X"), (self.port_y, "Y")]:
            if port and port.is_open:
                try:
                    port.write(cmd)
                    print(f"[{ad}] Ateş komutu: F1")
                except serial.SerialException:
                    pass
