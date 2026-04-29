"""
Arduino serial communication.

Command protocol:
    Pan  : P<seq>,<angle_deg>,<speed_dps>\n
    Tilt : T<seq>,<angle_deg>,<speed_dps>\n
    Fire : F1\n

Telemetry protocol from firmware:
    X,<seq>,<angle_deg>,<remaining_error_deg>,<moving_0_or_1>
    Y,<seq>,<angle_deg>,<remaining_error_deg>,<moving_0_or_1>
"""
import time
from enum import Enum
from typing import Optional

import serial
import serial.tools.list_ports


class SeriModu(Enum):
    ACI = "Aci (Pan/Tilt)"


class ArduinoSeriManager:
    """Two-port Arduino manager for pan and tilt axes."""

    MIN_GONDERIM_ARALIGI = 0.020
    VARSAYILAN_BAUD = 115200

    def __init__(self):
        self.port_x: Optional[serial.Serial] = None
        self.port_y: Optional[serial.Serial] = None
        self.port_adi_x = ""
        self.port_adi_y = ""
        self.baud = self.VARSAYILAN_BAUD
        self._son_gonderim = 0.0
        self._seq = 0

        self.encoder_pan: Optional[float] = None
        self.encoder_tilt: Optional[float] = None
        self.pan_hata: Optional[float] = None
        self.tilt_hata: Optional[float] = None
        self.pan_hareketli = False
        self.tilt_hareketli = False
        self.son_telemetri_zamani = 0.0

    @staticmethod
    def mevcut_portlar():
        return [p for p, _, _ in serial.tools.list_ports.comports()]

    def baglan(self, port_x: str, port_y: str, baud: int = VARSAYILAN_BAUD):
        self.baud = baud
        basarili = False
        if port_x:
            try:
                self.port_x = serial.Serial(port_x, baud, timeout=0)
                self.port_adi_x = port_x
                print(f"[X-PAN ] {port_x} @ {baud} baud - baglandi")
                basarili = True
            except serial.SerialException as e:
                print(f"[HATA] X-Port {port_x}: {e}")
        if port_y:
            try:
                self.port_y = serial.Serial(port_y, baud, timeout=0)
                self.port_adi_y = port_y
                print(f"[Y-TILT] {port_y} @ {baud} baud - baglandi")
                basarili = True
            except serial.SerialException as e:
                print(f"[HATA] Y-Port {port_y}: {e}")
        return basarili

    def baglantiyi_kes(self):
        for port, ad in [(self.port_x, "X"), (self.port_y, "Y")]:
            if port and port.is_open:
                port.close()
                print(f"[{ad}] baglanti kesildi")
        self.port_x = self.port_y = None

    @property
    def bagli(self):
        return bool(
            (self.port_x and self.port_x.is_open) or
            (self.port_y and self.port_y.is_open)
        )

    def gonder(self, pan_aci: float, tilt_aci: float, hiz_limiti: float = 120.0):
        self.telemetri_oku()
        simdi = time.time()
        if simdi - self._son_gonderim < self.MIN_GONDERIM_ARALIGI:
            return

        try:
            self._seq = (self._seq + 1) % 10000
            if self.port_x and self.port_x.is_open:
                self.port_x.write(f"P{self._seq},{pan_aci:.2f},{hiz_limiti:.1f}\n".encode("utf-8"))
            if self.port_y and self.port_y.is_open:
                self.port_y.write(f"T{self._seq},{tilt_aci:.2f},{hiz_limiti:.1f}\n".encode("utf-8"))
            self._son_gonderim = simdi
        except serial.SerialException as e:
            print(f"[SERI HATA] Baglanti koptu: {e}")
            self.baglantiyi_kes()

    def telemetri_oku(self):
        for port, eksen in [(self.port_x, "X"), (self.port_y, "Y")]:
            if not (port and port.is_open):
                continue
            try:
                while port.in_waiting:
                    line = port.readline().decode("utf-8", errors="ignore").strip()
                    if line:
                        self._telemetri_isle(line, eksen)
            except serial.SerialException as e:
                print(f"[SERI HATA] Telemetri okunamadi: {e}")
                self.baglantiyi_kes()

    def _telemetri_isle(self, line: str, eksen: str):
        parts = line.split(",")
        if len(parts) != 5 or parts[0] not in ("X", "Y"):
            return
        try:
            aci = float(parts[2])
            hata = float(parts[3])
            hareketli = parts[4] == "1"
        except ValueError:
            return

        self.son_telemetri_zamani = time.time()
        if parts[0] == "X" or eksen == "X":
            self.encoder_pan = aci
            self.pan_hata = hata
            self.pan_hareketli = hareketli
        else:
            self.encoder_tilt = aci
            self.tilt_hata = hata
            self.tilt_hareketli = hareketli

    def ates_komutu_gonder(self):
        cmd = b"F1\n"
        for port, ad in [(self.port_x, "X"), (self.port_y, "Y")]:
            if port and port.is_open:
                try:
                    port.write(cmd)
                    print(f"[{ad}] Ates komutu: F1")
                except serial.SerialException:
                    pass
