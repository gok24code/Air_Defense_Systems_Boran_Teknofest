"""
AnaEkran — QMainWindow, tüm modülleri bir araya getirir.
"""
import math
import os
import sys
import time
from collections import deque
from typing import List, Optional

import cv2
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QIcon, QImage
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QSlider, QLabel, QPushButton, QDockWidget, QGroupBox, QGridLayout,
    QComboBox, QCheckBox, QSpinBox, QScrollArea, QFrame,
)

from core.constants import (
    MERKEZ_AZIMUT, VARSAYILAN_GOV,
    SERVO_PAN_MIN, SERVO_PAN_MAX, SERVO_TILT_MIN, SERVO_TILT_MAX,
    SERVO_PAN_MAX_DELTA, SERVO_TILT_MAX_DELTA,
    PID_KP, PID_KI, PID_KD,
    ATES_OLU_BOLGE, ATES_BEKLEME_SURESI,
    SERVO_PIX_DEADZONE,
)
from core.models import Hedef
from detection.hsv_detector import HSVAyarlari, RenkDogrulayici
from detection.hybrid_detector import YoloManager, HibritAlgilayici
from tracking.tracker import HedefTakipMotoru, PIDKontrolcu
from tracking.target_controller import ControllerSettings, TargetController
from communication.serial_manager import ArduinoSeriManager
from utils.helpers import SimulasyonMotoru, PerformansLog
from ui.camera_view import KameraGorunumu
from ui.radar_panel import RadarWidget, DurumPaneli
from ui.hsv_panel import HSVAyarPaneli
from ui.camera_worker import KameraWorker


class AnaEkran(QMainWindow):
    """Teknofest Hava Savunma Sistemi — ana pencere."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("TEKNOFEST HAVA SAVUNMA SİSTEMİ — KOMUTA KONTROL")

        screen = QApplication.primaryScreen().geometry()
        self.resize(int(screen.width()*0.95), int(screen.height()*0.95))

        ikon = os.path.join(os.path.dirname(__file__), "..", "logo.png")
        if os.path.exists(ikon):
            self.setWindowIcon(QIcon(ikon))

        # ── Algılama & Takip ──
        self.hsv_ayar          = HSVAyarlari()
        self.renk_dogrulayici  = RenkDogrulayici(self.hsv_ayar)
        self.yolo_algilayici   = YoloManager("weights", guven_esik=0.5)
        self.algilayici        = HibritAlgilayici(
            self.hsv_ayar, self.yolo_algilayici, self.renk_dogrulayici)
        self.takip             = HedefTakipMotoru(self.hsv_ayar)
        self.simulasyon        = SimulasyonMotoru(adet=14)

        # ── Durum ──
        self.azimut      = MERKEZ_AZIMUT
        self.gov         = VARSAYILAN_GOV
        self.kamera_modu = False
        self.aynala      = True
        self._kamera_idx = 0
        self._available_cameras = self._detect_available_cameras()
        print(f"[SİSTEM] Kameralar: {self._available_cameras}")

        # ── Kamera Worker ──
        self.kamera_worker: Optional[KameraWorker] = None
        if self._available_cameras:
            self._kamera_ac(0)
        else:
            print("[UYARI] Kamera bulunamadı — simülasyon modu")

        # ── Arduino Seri Manager (YENİ — düzeltilmiş protokol) ──
        self.seri = ArduinoSeriManager()

        # ── Widget'lar ──
        self.goruntu = KameraGorunumu()
        self.radar   = RadarWidget()
        self.durum   = DurumPaneli()

        self._arayuz_olustur()
        self._hsv_dock_olustur()
        self._stil_uygula()

        # ── FPS ──
        self._fps_kareler: deque = deque(maxlen=120)
        self._son_zaman   = time.time()
        self._kare_sayaci = 0

        # ── PID ──
        # Clamp, Arduino MAX_ADIM_DERECE ile eşleştirilmeli (SERVO_PAN/TILT_MAX_DELTA).
        # Eğer inik clamp ≠ fiziksel delta sınırı, PID integral dış saturasyonu görmez
        # ve birikerek hedef merkeze geldiğinde overshoot yapar (integral windup bug).
        self.pid_pan  = PIDKontrolcu(kp=PID_KP, ki=PID_KI, kd=PID_KD,
                                     clamp=(-SERVO_PAN_MAX_DELTA,  SERVO_PAN_MAX_DELTA))
        self.pid_tilt = PIDKontrolcu(kp=PID_KP, ki=PID_KI, kd=PID_KD,
                                     clamp=(-SERVO_TILT_MAX_DELTA, SERVO_TILT_MAX_DELTA))
        self.kontrol = TargetController(ControllerSettings(kp=PID_KP, kd=PID_KD))
        self._son_kontrol_sonucu = None
        self._onceki_kilitli_id: Optional[int] = None

        # ── Ateş Doğrulama ──
        self._ates_hazir = False
        self._merkez_giris_zamani: Optional[float] = None

        # ── Performans Log ──
        self.perf_log = PerformansLog(aktif=True)

        # ── Zamanlayıcı ~60 FPS ──
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._guncelle)
        self._zamanlayici.start(16)

    # ══════════════════ KAMERA ══════════════════

    @staticmethod
    def _detect_available_cameras(max_cameras=5):
        found = []
        for idx in range(max_cameras):
            try:
                # Platforma göre backend seç
                if sys.platform == "win32":
                    cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
                else:
                    cap = cv2.VideoCapture(idx, cv2.CAP_V4L2)

                if not cap.isOpened():
                    cap = cv2.VideoCapture(idx)

                if cap.isOpened():
                    ret, frame = cap.read()
                    cap.release()
                    # Linux'ta V4L2 buffer'ın serbest kalması için bekle
                    # Yoksa hemen ardından açılan Worker "Bad file descriptor" alır
                    if sys.platform != "win32":
                        time.sleep(0.3)
                    if ret:
                        found.append(idx)
                        print(f"[KAMERA] {idx} tespit edildi — {frame.shape}")
                else:
                    cap.release()
            except OSError as e:
                print(f"[KAMERA {idx}] {e}")
        return found

    def _kamera_ac(self, idx: int):
        if self.kamera_worker is not None:
            self.kamera_worker.stop()
            self.kamera_worker = None
            # Worker kapandıktan sonra V4L2 buffer serbest bırakılsın
            if sys.platform != "win32":
                time.sleep(0.4)

        if idx >= len(self._available_cameras):
            self.kamera_modu = False; return
        real_idx = self._available_cameras[idx]
        self.kamera_worker = KameraWorker(real_idx, self.algilayici, self.aynala, self.takip)
        self.kamera_worker.yeni_kare_hazir.connect(self._on_yeni_kare)
        self.kamera_worker.start()
        self.kamera_modu = True

    def _on_yeni_kare(self, qimg: QImage, tespitler: list, w: int, h: int):
        if not self.kamera_modu: return
        ref_pan = self._gercek_pan() if hasattr(self, "durum") else self.azimut
        self.takip.guncelle(tespitler, ref_pan, self.gov, w, h)
        self.goruntu.kare_ayarla(qimg)
        panel_ac = self.hsv_dock.isVisible()
        self.algilayici.debug_aktif = panel_ac
        if panel_ac:
            self.hsv_panel.maske_widget.image_guncelle(self.algilayici.son_maske)
            self.hsv_panel.kenar_widget.image_guncelle(self.algilayici.son_edges)
            self.hsv_panel.kontur_widget.image_guncelle(self.algilayici.son_konturlar)

    # ══════════════════ ARAYÜZ ══════════════════

    def _arayuz_olustur(self):
        merkez = QWidget(); self.setCentralWidget(merkez)
        ana = QHBoxLayout(merkez)
        ana.setContentsMargins(6, 6, 6, 6); ana.setSpacing(6)
        ana.addWidget(self.goruntu, stretch=3)

        scroll_sag = QScrollArea()
        scroll_sag.setWidgetResizable(True); scroll_sag.setFixedWidth(320)
        scroll_sag.setFrameShape(QFrame.Shape.NoFrame)
        scroll_sag.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_sag.setStyleSheet("background-color:transparent;")
        sag_w = QWidget()
        sag   = QVBoxLayout(sag_w)
        sag.setContentsMargins(0, 0, 10, 0); sag.setSpacing(5)

        # Radar
        lb = QLabel("◆ RADAR GÖRÜNÜMÜ"); lb.setObjectName("bolumBaslik")
        sag.addWidget(lb, alignment=Qt.AlignmentFlag.AlignHCenter)
        sag.addWidget(self.radar, alignment=Qt.AlignmentFlag.AlignHCenter)
        sag.addWidget(self.durum)

        # GÖV
        lb3 = QLabel("◆ GÖRÜŞ AÇISI (GÖV)"); lb3.setObjectName("bolumBaslik")
        sag.addWidget(lb3)
        self.gov_slider = QSlider(Qt.Orientation.Horizontal)
        self.gov_slider.setRange(20, 120); self.gov_slider.setValue(int(self.gov))
        self.gov_slider.valueChanged.connect(self._gov_degisti)
        sag.addWidget(self.gov_slider)
        self.gov_oku = QLabel(f"GÖV {self.gov:.0f}°"); self.gov_oku.setObjectName("gosterge")
        sag.addWidget(self.gov_oku, alignment=Qt.AlignmentFlag.AlignHCenter)

        # Ateş kontrol
        lb4 = QLabel("◆ ATEŞ KONTROL"); lb4.setObjectName("bolumBaslik")
        sag.addWidget(lb4)
        ay = QHBoxLayout()
        self.btn_ates = QPushButton("🔥  ATEŞ ET"); self.btn_ates.setObjectName("atesBtn")
        self.btn_ates.pressed.connect(self._ates_et); ay.addWidget(self.btn_ates)
        bs = QPushButton("↺  SIFIRLA"); bs.setObjectName("kontrolBtn")
        bs.pressed.connect(self._sifirla); ay.addWidget(bs)
        sag.addLayout(ay)

        self.btn_baslat = QPushButton("▶ YARIŞMA BAŞLAT"); self.btn_baslat.setObjectName("kontrolBtn")
        self.btn_baslat.pressed.connect(self._yarisma_toggle)
        sag.addWidget(self.btn_baslat)

        # Sistem Kontrol
        lb5 = QLabel("◆ SİSTEM KONTROL"); lb5.setObjectName("bolumBaslik")
        sag.addWidget(lb5)
        self.chk_aynala = QCheckBox("Kamera Aynala"); self.chk_aynala.setChecked(True)
        self.chk_aynala.stateChanged.connect(self._aynala_degisti)
        sag.addWidget(self.chk_aynala)

        # Kamera seçimi
        kam_yer = QHBoxLayout(); kam_yer.addWidget(QLabel("Kamera:"))
        self.kamera_combo = QComboBox()
        labels = [f"Kamera {i}" for i in self._available_cameras] + ["Simülasyon"]
        self.kamera_combo.addItems(labels)
        self.kamera_combo.currentIndexChanged.connect(self._kamera_secildi)
        kam_yer.addWidget(self.kamera_combo); sag.addLayout(kam_yer)

        # Algılama Ayarları
        lb_alg = QLabel("◆ ALGILAMA AYARLARI"); lb_alg.setObjectName("bolumBaslik")
        sag.addWidget(lb_alg)
        yolo_yer = QHBoxLayout(); yolo_yer.addWidget(QLabel("YOLO Güven:"))
        self.yolo_guven_slider = QSlider(Qt.Orientation.Horizontal)
        self.yolo_guven_slider.setRange(10, 95); self.yolo_guven_slider.setValue(50)
        self.yolo_guven_slider.valueChanged.connect(self._yolo_guven_degisti)
        yolo_yer.addWidget(self.yolo_guven_slider)
        self.yolo_guven_lbl = QLabel("50%"); self.yolo_guven_lbl.setFixedWidth(35)
        yolo_yer.addWidget(self.yolo_guven_lbl); sag.addLayout(yolo_yer)

        if not self.yolo_algilayici.hazir:
            yl = QLabel("⚠ YOLOv11 MODELİ (best.pt) BULUNAMADI!")
            yl.setStyleSheet("color:#FF0000;font-weight:bold;border:1px solid #FF0000;"
                             "padding:4px;border-radius:3px;background:rgba(255,0,0,0.1);")
        else:
            yl = QLabel(f"YOLOv11: {self.yolo_algilayici.model_yolu.name} AKTİF ✓")
            yl.setStyleSheet("color:#00FF66;font-weight:bold;")
        self.yolo_durum_lbl = yl; sag.addWidget(yl)

        self.chk_hsv_sadece = QCheckBox("HSV Sadece Mod (Kırmızı)")
        self.chk_hsv_sadece.setChecked(False)
        self.chk_hsv_sadece.stateChanged.connect(self._hsv_sadece_degisti)
        sag.addWidget(self.chk_hsv_sadece)

        # PID Ayarları
        gb_pid = QGroupBox("◆ PID SERVO KONTROL")
        gb_pid.setStyleSheet("QGroupBox{color:#FFAA00;font-weight:bold;font-size:10px;}")
        pid_yer = QGridLayout(gb_pid); pid_yer.setSpacing(3)
        self.pid_kp_slider = QSlider(Qt.Orientation.Horizontal)
        # Kp aralığı: 0.01–50.0 (normalize giriş için, eski 0–2 aralığı yetersizdi)
        self.pid_kp_slider.setRange(1, 5000); self.pid_kp_slider.setValue(int(PID_KP*100))
        self.pid_kp_lbl = QLabel(f"{PID_KP:.2f}"); self.pid_kp_lbl.setFixedWidth(40)
        self.pid_kp_slider.valueChanged.connect(self._pid_kp_degisti)
        pid_yer.addWidget(QLabel("Kp"),0,0); pid_yer.addWidget(self.pid_kp_slider,0,1); pid_yer.addWidget(self.pid_kp_lbl,0,2)
        self.pid_ki_slider = QSlider(Qt.Orientation.Horizontal)
        # Ki aralığı: 0–2.0
        self.pid_ki_slider.setRange(0, 2000); self.pid_ki_slider.setValue(int(PID_KI*1000))
        self.pid_ki_lbl = QLabel(f"{PID_KI:.3f}"); self.pid_ki_lbl.setFixedWidth(40)
        self.pid_ki_slider.valueChanged.connect(self._pid_ki_degisti)
        pid_yer.addWidget(QLabel("Ki"),1,0); pid_yer.addWidget(self.pid_ki_slider,1,1); pid_yer.addWidget(self.pid_ki_lbl,1,2)
        self.pid_kd_slider = QSlider(Qt.Orientation.Horizontal)
        # Kd aralığı: 0–10.0
        self.pid_kd_slider.setRange(0, 1000); self.pid_kd_slider.setValue(int(PID_KD*100))
        self.pid_kd_lbl = QLabel(f"{PID_KD:.2f}"); self.pid_kd_lbl.setFixedWidth(40)
        self.pid_kd_slider.valueChanged.connect(self._pid_kd_degisti)
        pid_yer.addWidget(QLabel("Kd"),2,0); pid_yer.addWidget(self.pid_kd_slider,2,1); pid_yer.addWidget(self.pid_kd_lbl,2,2)
        self.ff_slider = QSlider(Qt.Orientation.Horizontal)
        self.ff_slider.setRange(0, 100); self.ff_slider.setValue(18)
        self.ff_lbl = QLabel("0.18"); self.ff_lbl.setFixedWidth(40)
        self.ff_slider.valueChanged.connect(self._ff_degisti)
        pid_yer.addWidget(QLabel("FF"),3,0); pid_yer.addWidget(self.ff_slider,3,1); pid_yer.addWidget(self.ff_lbl,3,2)
        self.deadzone_slider = QSlider(Qt.Orientation.Horizontal)
        self.deadzone_slider.setRange(0, 40); self.deadzone_slider.setValue(SERVO_PIX_DEADZONE)
        self.deadzone_lbl = QLabel(str(SERVO_PIX_DEADZONE)); self.deadzone_lbl.setFixedWidth(40)
        self.deadzone_slider.valueChanged.connect(self._deadzone_degisti)
        pid_yer.addWidget(QLabel("DZ px"),4,0); pid_yer.addWidget(self.deadzone_slider,4,1); pid_yer.addWidget(self.deadzone_lbl,4,2)
        self.speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.speed_slider.setRange(20, 240); self.speed_slider.setValue(120)
        self.speed_lbl = QLabel("120"); self.speed_lbl.setFixedWidth(40)
        self.speed_slider.valueChanged.connect(self._speed_degisti)
        pid_yer.addWidget(QLabel("Hiz"),5,0); pid_yer.addWidget(self.speed_slider,5,1); pid_yer.addWidget(self.speed_lbl,5,2)
        self.accel_slider = QSlider(Qt.Orientation.Horizontal)
        self.accel_slider.setRange(60, 720); self.accel_slider.setValue(360)
        self.accel_lbl = QLabel("360"); self.accel_lbl.setFixedWidth(40)
        self.accel_slider.valueChanged.connect(self._accel_degisti)
        pid_yer.addWidget(QLabel("Ivme"),6,0); pid_yer.addWidget(self.accel_slider,6,1); pid_yer.addWidget(self.accel_lbl,6,2)
        self.fire_slider = QSlider(Qt.Orientation.Horizontal)
        self.fire_slider.setRange(5, 40); self.fire_slider.setValue(ATES_OLU_BOLGE)
        self.fire_lbl = QLabel(str(ATES_OLU_BOLGE)); self.fire_lbl.setFixedWidth(40)
        self.fire_slider.valueChanged.connect(self._fire_degisti)
        pid_yer.addWidget(QLabel("Ates px"),7,0); pid_yer.addWidget(self.fire_slider,7,1); pid_yer.addWidget(self.fire_lbl,7,2)
        self.yolo_search_slider = QSlider(Qt.Orientation.Horizontal)
        self.yolo_search_slider.setRange(1, 10); self.yolo_search_slider.setValue(2)
        self.yolo_search_lbl = QLabel("2"); self.yolo_search_lbl.setFixedWidth(40)
        self.yolo_search_slider.valueChanged.connect(self._yolo_search_degisti)
        pid_yer.addWidget(QLabel("YOLO ara"),8,0); pid_yer.addWidget(self.yolo_search_slider,8,1); pid_yer.addWidget(self.yolo_search_lbl,8,2)
        self.yolo_lock_slider = QSlider(Qt.Orientation.Horizontal)
        self.yolo_lock_slider.setRange(1, 20); self.yolo_lock_slider.setValue(6)
        self.yolo_lock_lbl = QLabel("6"); self.yolo_lock_lbl.setFixedWidth(40)
        self.yolo_lock_slider.valueChanged.connect(self._yolo_lock_degisti)
        pid_yer.addWidget(QLabel("YOLO kilit"),9,0); pid_yer.addWidget(self.yolo_lock_slider,9,1); pid_yer.addWidget(self.yolo_lock_lbl,9,2)
        sag.addWidget(gb_pid)

        # Ateş doğrulama etiketi
        self.ates_durum_lbl = QLabel("🎯 ATEŞ: HAZIR DEĞİL")
        self.ates_durum_lbl.setStyleSheet(
            "color:#FF6666;font-weight:bold;font-size:12px;"
            "padding:4px;border:1px solid rgba(255,0,0,0.3);border-radius:3px;")
        sag.addWidget(self.ates_durum_lbl)

        # Servo sınır bilgisi
        sag.addWidget(QLabel(
            f"Servo: Pan {SERVO_PAN_MIN:.0f}°–{SERVO_PAN_MAX:.0f}° | "
            f"Tilt {SERVO_TILT_MIN:.0f}°–{SERVO_TILT_MAX:.0f}°"))

        # Ekran görüntüsü & HSV panel
        btn_ss = QPushButton("📸 EKRAN GÖRÜNTÜSÜ (F5)"); btn_ss.setObjectName("kontrolBtn")
        btn_ss.pressed.connect(self._ekran_goruntusu); sag.addWidget(btn_ss)
        self.btn_hsv = QPushButton("🎨 HSV AYARLARI AÇ/KAPAT"); self.btn_hsv.setObjectName("kontrolBtn")
        self.btn_hsv.pressed.connect(self._hsv_toggle); sag.addWidget(self.btn_hsv)

        # ── Seri Port Kontrolü (YENİ ArduinoSeriManager ile) ──
        gb_serial = QGroupBox("◆ SERİ PORT KONTROL (X & Y)")
        gb_serial.setObjectName("bolumBaslik")
        vb = QVBoxLayout(gb_serial)

        portlar = self.seri.mevcut_portlar()

        xlay = QHBoxLayout(); xlay.addWidget(QLabel("X-Port (Pan):"))
        self.serial_combo_x = QComboBox(); self.serial_combo_x.addItems(portlar)
        xlay.addWidget(self.serial_combo_x); vb.addLayout(xlay)

        ylay = QHBoxLayout(); ylay.addWidget(QLabel("Y-Port (Tilt):"))
        self.serial_combo_y = QComboBox(); self.serial_combo_y.addItems(portlar)
        ylay.addWidget(self.serial_combo_y); vb.addLayout(ylay)

        blay = QHBoxLayout(); blay.addWidget(QLabel("Baud Rate:"))
        self.baud_spin = QSpinBox(); self.baud_spin.setRange(9600, 115200)
        self.baud_spin.setValue(115200); blay.addWidget(self.baud_spin); vb.addLayout(blay)

        btnlay = QHBoxLayout()
        self.btn_baglan = QPushButton("🔌 BAĞLAN"); self.btn_baglan.setObjectName("kontrolBtn")
        self.btn_baglan.pressed.connect(self._seri_baglan); btnlay.addWidget(self.btn_baglan)
        self.btn_kes = QPushButton("🚫 KES"); self.btn_kes.setObjectName("kontrolBtn")
        self.btn_kes.pressed.connect(self._seri_kes); self.btn_kes.setEnabled(False)
        btnlay.addWidget(self.btn_kes); vb.addLayout(btnlay)
        sag.addWidget(gb_serial)

        sag.addStretch()
        scroll_sag.setWidget(sag_w)
        ana.addWidget(scroll_sag, stretch=1)

    def _hsv_dock_olustur(self):
        self.hsv_panel = HSVAyarPaneli(self.hsv_ayar)
        scroll = QScrollArea(); scroll.setWidget(self.hsv_panel)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(320); scroll.setMinimumHeight(600)
        self.hsv_dock = QDockWidget("HSV RENK AYARLARI", self)
        self.hsv_dock.setWidget(scroll)
        self.hsv_dock.setFloating(True)
        self.hsv_dock.setWindowFlags(
            Qt.WindowType.Window |
            Qt.WindowType.CustomizeWindowHint |
            Qt.WindowType.WindowTitleHint |
            Qt.WindowType.WindowCloseButtonHint)
        self.hsv_dock.hide()

    # ══════════════════ OLAYLAR ══════════════════

    def _gov_degisti(self, v):
        self.gov = float(v); self.gov_oku.setText(f"GÖV {self.gov:.0f}°")

    def _aynala_degisti(self, v):
        self.aynala = (v == Qt.CheckState.Checked.value)
        if self.kamera_worker: self.kamera_worker.aynala = self.aynala

    def _kamera_secildi(self, idx):
        self._kamera_idx = idx; self._kamera_ac(idx)

    def _yolo_guven_degisti(self, v):
        self.yolo_guven_lbl.setText(f"{v}%")
        if self.yolo_algilayici: self.yolo_algilayici.guven_esik = v/100.0

    def _hsv_sadece_degisti(self, v):
        self.algilayici.hsv_sadece_mod = (v == Qt.CheckState.Checked.value)

    def _pid_kp_degisti(self, v):
        kp = v/100.0; self.pid_kp_lbl.setText(f"{kp:.2f}")
        self.pid_pan.kp = kp; self.pid_tilt.kp = kp
        if hasattr(self, "kontrol"): self.kontrol.settings.kp = kp

    def _pid_ki_degisti(self, v):
        ki = v/1000.0; self.pid_ki_lbl.setText(f"{ki:.3f}")
        self.pid_pan.ki = ki; self.pid_tilt.ki = ki

    def _pid_kd_degisti(self, v):
        kd = v/100.0; self.pid_kd_lbl.setText(f"{kd:.2f}")
        self.pid_pan.kd = kd; self.pid_tilt.kd = kd
        if hasattr(self, "kontrol"): self.kontrol.settings.kd = kd

    def _ff_degisti(self, v):
        val = v/100.0; self.ff_lbl.setText(f"{val:.2f}")
        if hasattr(self, "kontrol"): self.kontrol.settings.feed_forward = val

    def _deadzone_degisti(self, v):
        self.deadzone_lbl.setText(str(v))
        if hasattr(self, "kontrol"): self.kontrol.settings.deadzone_px = float(v)

    def _speed_degisti(self, v):
        self.speed_lbl.setText(str(v))
        if hasattr(self, "kontrol"): self.kontrol.settings.max_speed_dps = float(v)

    def _accel_degisti(self, v):
        self.accel_lbl.setText(str(v))
        if hasattr(self, "kontrol"): self.kontrol.settings.max_accel_dps2 = float(v)

    def _fire_degisti(self, v):
        self.fire_lbl.setText(str(v))
        if hasattr(self, "kontrol"): self.kontrol.settings.fire_error_px = float(v)

    def _yolo_search_degisti(self, v):
        self.yolo_search_lbl.setText(str(v))
        self.algilayici.yolo_aralik_arama = int(v)

    def _yolo_lock_degisti(self, v):
        self.yolo_lock_lbl.setText(str(v))
        self.algilayici.yolo_aralik_kilit = int(v)

    def _hsv_toggle(self):
        self.hsv_dock.setVisible(not self.hsv_dock.isVisible())

    def _ekran_goruntusu(self):
        ts = time.strftime("%Y%m%d_%H%M%S")
        dosya = os.path.join(os.path.dirname(__file__), f"../ekran_{ts}.png")
        self.grab().save(dosya, "PNG")

    def _ates_et(self):
        self.goruntu.ates_efekti()
        hedefler = self.takip.hedefler if self.kamera_modu else self.simulasyon.hedefler
        pan_ref = self._gercek_pan()
        adaylar  = [h for h in hedefler
                    if h.tehdit and not h.vuruldu and abs(h.aci - pan_ref) <= self.gov/2]
        if adaylar:
            en_yakin = min(adaylar, key=lambda h: h.mesafe_tahmini)
            en_yakin.vuruldu = True; en_yakin.yok_olma_sayaci = 45
            self.durum.imha_sayisi += 1
        self.seri.ates_komutu_gonder()

    def _sifirla(self):
        self.durum.imha_sayisi = 0; self.durum.yarisma_basladi = False
        self.btn_baslat.setText("▶ YARIŞMA BAŞLAT")

    def _yarisma_toggle(self):
        if not self.durum.yarisma_basladi:
            self.durum.yarisma_basladi = True
            self.durum._baslangic = time.time()
            self.btn_baslat.setText("⏸ DURDUR")
        else:
            self.durum.yarisma_basladi = False
            self.btn_baslat.setText("▶ YARIŞMA BAŞLAT")

    def _seri_baglan(self):
        px = self.serial_combo_x.currentText()
        py = self.serial_combo_y.currentText()
        baud = self.baud_spin.value()
        if self.seri.baglan(px, py, baud):
            self.btn_baglan.setEnabled(False); self.btn_kes.setEnabled(True)
            self.serial_combo_x.setEnabled(False); self.serial_combo_y.setEnabled(False)
            self.baud_spin.setEnabled(False)

    def _seri_kes(self):
        self.seri.baglantiyi_kes()
        self.btn_baglan.setEnabled(True); self.btn_kes.setEnabled(False)
        self.serial_combo_x.setEnabled(True); self.serial_combo_y.setEnabled(True)
        self.baud_spin.setEnabled(True)

    def _gercek_pan(self):
        return self.seri.encoder_pan if self.seri.encoder_pan is not None else self.durum.servo_pan

    def _gercek_tilt(self):
        return self.seri.encoder_tilt if self.seri.encoder_tilt is not None else self.durum.servo_tilt

    def keyPressEvent(self, event):
        k = event.key()
        if   k == Qt.Key.Key_Space: self._ates_et()
        elif k == Qt.Key.Key_R:     self._sifirla()
        elif k == Qt.Key.Key_F5:    self._ekran_goruntusu()
        elif k == Qt.Key.Key_F11:
            if self.isFullScreen():
                self.showNormal()
            else:
                self.showFullScreen()
        elif k == Qt.Key.Key_H:     self._hsv_toggle()
        elif k == Qt.Key.Key_Q:     self.close()
        else: super().keyPressEvent(event)

    # ══════════════════ ANA DÖNGÜ ══════════════════

    def _guncelle(self):
        simdi = time.time()
        dt    = simdi - self._son_zaman
        self._son_zaman = simdi
        self._kare_sayaci += 1
        self._fps_kareler.append(simdi)
        while self._fps_kareler and simdi - self._fps_kareler[0] > 1.0:
            self._fps_kareler.popleft()
        fps = len(self._fps_kareler)
        self.seri.telemetri_oku()
        pan_ref = self._gercek_pan()
        tilt_ref = self._gercek_tilt()

        hedefler: List[Hedef] = []
        if self.kamera_modu:
            hedefler = self.takip.hedefler
        else:
            self.simulasyon.guncelle(dt)
            hedefler = self.simulasyon.hedefler

        for h in hedefler:
            if h.vuruldu and h.yok_olma_sayaci > 0:
                h.yok_olma_sayaci -= 1

        # ── Hedef Seçimi ──
        oncelikli_hedef = None
        uygun = [t for t in hedefler
                 if t.tehdit and not t.vuruldu
                 and abs(t.aci - pan_ref) <= self.gov/2]
        if uygun:
            oncelikli_hedef = max(uygun, key=lambda t: t.oncelik_puani)

        kilitli_id = oncelikli_hedef.id if oncelikli_hedef else None
        self.algilayici.kilit_aktif = kilitli_id is not None
        self.goruntu._kilitli_id = kilitli_id
        if kilitli_id != self._onceki_kilitli_id:
            self.pid_pan.sifirla(); self.pid_tilt.sifirla()
            self.kontrol.reset()
            self._merkez_giris_zamani = None; self._ates_hazir = False
            self._onceki_kilitli_id = kilitli_id
            self.ates_durum_lbl.setText("🎯 ATEŞ: HAZIR DEĞİL")

        # ── Delta (Piksel Hatası) ──
        delta_x = delta_y = 0.0
        frame_edge_risk   = 0.0
        frame_w = self.goruntu._kare.width()  if (self.kamera_modu and self.goruntu._kare) else 1280
        frame_h = self.goruntu._kare.height() if (self.kamera_modu and self.goruntu._kare) else 720
        onleme_x, onleme_y = frame_w/2.0, frame_h/2.0

        if oncelikli_hedef:
            if self.kamera_modu:
                gecikme  = 0.15
                onleme_x = oncelikli_hedef.x + oncelikli_hedef.hiz_x * gecikme
                onleme_y = oncelikli_hedef.y + oncelikli_hedef.hiz_y * gecikme
                delta_x  = onleme_x - frame_w/2.0
                delta_y  = onleme_y - frame_h/2.0
                oncelikli_hedef.delta_x = delta_x
                oncelikli_hedef.delta_y = delta_y
                et = frame_w * 0.15
                if abs(delta_x) > et or abs(delta_y) > frame_h*0.15:
                    hn = math.hypot(oncelikli_hedef.hiz_x, oncelikli_hedef.hiz_y)
                    if hn > 60:
                        frame_edge_risk = min(1.0, (abs(delta_x)/et)**1.5)
            else:
                delta_x = (oncelikli_hedef.aci - pan_ref) * (frame_w / self.gov)
                delta_y = (oncelikli_hedef.yukselti_aci - 0.0)  * (frame_h / 22.5)
                onleme_x = frame_w/2.0 + delta_x
                onleme_y = frame_h/2.0 - delta_y

        # ── PID Kontrol: Deadzone + Normalize + Yakınlık Tabanlı Yavaşlama ──
        if oncelikli_hedef:
            lock_str = self.takip._lock_ozellikleri.get(oncelikli_hedef.id, 0.0)

            # Piksel uzayında ölü bölge: deadzone içindeyse hareketi sıfırla
            # Küçük salınımları PID'e sokmadan önce yoksay → hunting önlenir
            eff_dx = 0.0 if abs(delta_x) < SERVO_PIX_DEADZONE else delta_x
            eff_dy = 0.0 if abs(delta_y) < SERVO_PIX_DEADZONE else delta_y

            # Normalize et: ±1.0 (ekran boyutundan bağımsız, tüm kamera çözünürlüklerinde aynı davranış)
            # Yakınlık tabanlı yavaşlama bu normalizasyon sayesinde otomatik çalışır:
            # küçük norm_x → küçük PID çıkışı → yavaş hareket (merkeze yakınken)
            norm_x = eff_dx / max(frame_w / 2.0, 1.0)
            norm_y = eff_dy / max(frame_h / 2.0, 1.0)

            # Güçlü kilit varsa integral sızdır (anti-windup)
            if lock_str > 0.6:
                self.pid_pan._integral  *= 0.95
                self.pid_tilt._integral *= 0.95

            # PID: normalize hata (±1) → bu karede hareket edilecek derece
            # Kp=18: tam ekran hata → 18°/kare; 12px hata (norm≈0.02) → 0.36°/kare
            delta_pan  = self.pid_pan.hesapla(norm_x)
            delta_tilt = self.pid_tilt.hesapla(norm_y)

            # ── Fiziksel Sınır Senkronizasyonu (KRİTİK) ──
            # Arduino hedefeGit() tek komut başına MAX_ADIM_DERECE'den fazla harekeт edemez.
            # Python sanal pozisyonu (durum.servo_pan) bu sınırı aşarsa fiziksel pozisyon
            # geride kalır: sanal konum birikir → hedef merkezde bile servo durmaz (overshoot).
            # Çözüm: Python delta'sını da Arduino ile aynı üst sınıra kısıtla.
            delta_pan  = max(-SERVO_PAN_MAX_DELTA,  min(SERVO_PAN_MAX_DELTA,  delta_pan))
            delta_tilt = max(-SERVO_TILT_MAX_DELTA, min(SERVO_TILT_MAX_DELTA, delta_tilt))

            # Servo pozisyonunu artımlı güncelle (PID hız kontrolcüsü olarak çalışır)
            target_pan  = self.durum.servo_pan  + delta_pan
            target_tilt = self.durum.servo_tilt + delta_tilt

            # Kenara yakın hızlı hedef: geometrik hedefle ağırlıklı karıştır
            if frame_edge_risk > 0.5:
                # Referans olarak self.azimut (67.5° sabit) değil, servo'nun
                # GERÇEK mevcut pozisyonu kullanılmalı. Kamera servo ile hareket
                # ettiğinden görüntü merkezi = servo_pan'dir, azimut değil. (BUG FIX)
                geo_pan  = self.takip._px_aci(onleme_x, self.durum.servo_pan, self.gov, frame_w)
                geo_tilt = self.takip._px_yukselti(onleme_y, frame_h)
                w = frame_edge_risk * 0.5
                target_pan  = target_pan  * (1.0 - w) + geo_pan  * w
                target_tilt = target_tilt * (1.0 - w) + geo_tilt * w
        else:
            # Hedef yok — mevcut pozisyonu koru, motor olduğu yerde sabit kalsın
            target_pan  = self.durum.servo_pan
            target_tilt = self.durum.servo_tilt

        kontrol_sonucu = None
        if oncelikli_hedef:
            hedef_yasi = max(0.0, simdi - oncelikli_hedef.dogum_zamani) if oncelikli_hedef.dogum_zamani else 0.0
            tespit_yasi = max(0.0, simdi - oncelikli_hedef.son_gorulme) if oncelikli_hedef.son_gorulme else 0.0
            kontrol_sonucu = self.kontrol.update(
                delta_x=delta_x,
                delta_y=delta_y,
                target_vx=oncelikli_hedef.hiz_x,
                target_vy=oncelikli_hedef.hiz_y,
                frame_w=frame_w,
                frame_h=frame_h,
                current_pan=self._gercek_pan(),
                current_tilt=self._gercek_tilt(),
                target_age_s=hedef_yasi,
                detection_age_s=tespit_yasi,
                now=simdi,
            )
            target_pan = kontrol_sonucu.pan
            target_tilt = kontrol_sonucu.tilt
        else:
            self.kontrol.reset()
            target_pan = self._gercek_pan()
            target_tilt = self._gercek_tilt()

        target_pan  = max(SERVO_PAN_MIN,  min(SERVO_PAN_MAX,  target_pan))
        target_tilt = max(SERVO_TILT_MIN, min(SERVO_TILT_MAX, target_tilt))

        # Servo pozisyonunu kaydet (lerp yok — PID hız kontrolcüsü olarak çalışır)
        self.durum.servo_pan  = target_pan
        self.durum.servo_tilt = target_tilt

        # ── Ateş Doğrulama ──
        if oncelikli_hedef and self.kamera_modu:
            ls = self.takip._lock_ozellikleri.get(oncelikli_hedef.id, 0.0)
            adap_bekle = ATES_BEKLEME_SURESI * (1.0 - ls*0.4)
            merkezde   = (abs(delta_x) <= ATES_OLU_BOLGE and
                          abs(delta_y) <= ATES_OLU_BOLGE)
            if merkezde:
                if self._merkez_giris_zamani is None:
                    self._merkez_giris_zamani = simdi
                if simdi - self._merkez_giris_zamani >= adap_bekle:
                    self._ates_hazir = True
                else:
                    self._ates_hazir = False
            else:
                self._merkez_giris_zamani = None; self._ates_hazir = False
        else:
            self._ates_hazir = False

        # Ateş UI güncelle
        ates_neden = "hedef_yok"
        if kontrol_sonucu is not None:
            encoder_stabil = not (self.seri.pan_hareketli or self.seri.tilt_hareketli)
            self._ates_hazir = kontrol_sonucu.fire_ready and encoder_stabil
            ates_neden = kontrol_sonucu.fire_reason if encoder_stabil else "encoder_moving"
        elif oncelikli_hedef:
            self._ates_hazir = False
            ates_neden = "no_control"

        if self._ates_hazir:
            self.ates_durum_lbl.setText("🎯 ATEŞ: HAZIR ✓✓✓")
            self.ates_durum_lbl.setStyleSheet(
                "color:#00FF66;font-weight:bold;font-size:12px;"
                "padding:4px;border:2px solid rgba(0,255,0,0.6);"
                "border-radius:3px;background:rgba(0,255,0,0.1);")
        elif oncelikli_hedef:
            self.ates_durum_lbl.setText("🎯 ATEŞ: HEDEFLENİYOR...")
            self.ates_durum_lbl.setStyleSheet(
                "color:#FFAA00;font-weight:bold;font-size:12px;"
                "padding:4px;border:1px solid rgba(255,170,0,0.4);border-radius:3px;")
        else:
            self.ates_durum_lbl.setText("🎯 ATEŞ: HEDEF YOK")
            self.ates_durum_lbl.setStyleSheet(
                "color:#FF6666;font-weight:bold;font-size:12px;"
                "padding:4px;border:1px solid rgba(255,0,0,0.3);border-radius:3px;")

        # ── Seri Port Gönderimi — Sadece değer değiştiyse gönder ──
        # Ölü bant: 0.3° altındaki değişimleri yoksay → motor titremesi önlenir
        _OLUBANT = 0.3
        _son_pan  = getattr(self, '_son_gonderilen_pan',  None)
        _son_tilt = getattr(self, '_son_gonderilen_tilt', None)
        pan_degisti  = _son_pan  is None or abs(self.durum.servo_pan  - _son_pan)  > _OLUBANT
        tilt_degisti = _son_tilt is None or abs(self.durum.servo_tilt - _son_tilt) > _OLUBANT

        if pan_degisti or tilt_degisti:
            self.seri.gonder(
                self.durum.servo_pan,
                self.durum.servo_tilt,
                self.kontrol.settings.max_speed_dps,
            )
            self._son_gonderilen_pan  = self.durum.servo_pan
            self._son_gonderilen_tilt = self.durum.servo_tilt

        # ── Performans Log ──
        self.perf_log.kaydet(
            fps=fps, hedef_sayisi=len(hedefler),
            tehdit_sayisi=sum(1 for h in hedefler if h.tehdit),
            kilitli_id=kilitli_id, delta_x=delta_x, delta_y=delta_y,
            servo_pan=target_pan, servo_tilt=target_tilt,
            algilama_modu=self.algilayici.son_mod, ates_hazir=self._ates_hazir,
            oncelik_puani=oncelikli_hedef.oncelik_puani if oncelikli_hedef else 0.0,
            ates_neden=ates_neden,
            yolo_ms=self.algilayici.son_yolo_ms,
            hsv_ms=self.algilayici.son_hsv_ms,
            algilama_ms=self.algilayici.son_algilama_ms,
            hedef_yasi_s=(simdi - oncelikli_hedef.dogum_zamani) if (oncelikli_hedef and oncelikli_hedef.dogum_zamani) else 0.0,
            tespit_yasi_s=(simdi - oncelikli_hedef.son_gorulme) if (oncelikli_hedef and oncelikli_hedef.son_gorulme) else 0.0,
            pan_hiz_dps=kontrol_sonucu.pan_speed if kontrol_sonucu else 0.0,
            tilt_hiz_dps=kontrol_sonucu.tilt_speed if kontrol_sonucu else 0.0,
            encoder_pan="" if self.seri.encoder_pan is None else f"{self.seri.encoder_pan:.2f}",
            encoder_tilt="" if self.seri.encoder_tilt is None else f"{self.seri.encoder_tilt:.2f}")

        # ── Widget Güncelle ──
        self.goruntu.azimut      = self.durum.servo_pan
        self.goruntu.gov         = self.gov
        self.goruntu.kamera_modu = self.kamera_modu
        self.goruntu._fps_gercek = fps
        self.goruntu._ates_hazir = self._ates_hazir
        self.goruntu.hedefleri_ayarla(hedefler)
        self.radar.azimut = self.durum.servo_pan
        self.radar.gov    = self.gov
        self.radar.hedefleri_ayarla(hedefler)
        self.durum.azimut      = pan_ref
        self.durum.gov         = self.gov
        self.durum.kamera_modu = self.kamera_modu
        self.durum._ates_hazir = self._ates_hazir
        self.durum.hedefleri_ayarla(hedefler)
        self.goruntu.update(); self.radar.update(); self.durum.update()

    def closeEvent(self, event):
        if hasattr(self, 'perf_log'): self.perf_log.kapat()
        if self.kamera_worker:        self.kamera_worker.stop()
        super().closeEvent(event)

    # ══════════════════ STİL ══════════════════

    def _stil_uygula(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background-color:#020508; color:#a0d8e8; }
            QLabel { color:#a0d8e8; font-family:Consolas,monospace; font-size:10px; }
            QLabel#bolumBaslik { font-size:9px;font-weight:bold;letter-spacing:3px;
                color:#3a6070;padding:2px 0;border-bottom:1px solid rgba(0,150,180,0.3); }
            QLabel#gosterge { font-size:16px;font-weight:bold;letter-spacing:2px;color:#00d4ff; }
            QSlider::groove:horizontal { height:4px;background:#0d3040;
                border:1px solid rgba(0,212,255,0.2);border-radius:2px; }
            QSlider::handle:horizontal { background:#00d4ff;width:12px;height:12px;
                margin:-4px 0;border-radius:6px;border:2px solid #005a7a; }
            QSlider::sub-page:horizontal { background:rgba(0,212,255,0.2);border-radius:2px; }
            QPushButton#kontrolBtn { background:#061218;color:#00d4ff;border:1px solid #0a7a9a;
                border-radius:3px;padding:6px 10px;font-family:Consolas,monospace;
                font-size:9px;font-weight:bold;letter-spacing:1px; }
            QPushButton#kontrolBtn:hover { background:#0a2a3a;border-color:#00d4ff; }
            QPushButton#kontrolBtn:pressed { background:#00d4ff;color:#020508; }
            QPushButton#atesBtn { background:#1a0505;color:#ff2244;border:2px solid #ff2244;
                border-radius:3px;padding:10px 14px;font-family:Consolas,monospace;
                font-size:13px;font-weight:900;letter-spacing:4px; }
            QPushButton#atesBtn:hover { background:#2a0a0a; }
            QPushButton#atesBtn:pressed { background:#ff2244;color:#020508; }
            QCheckBox { color:#00d4ff;font-family:Consolas,monospace;font-size:9px;spacing:5px; }
            QCheckBox::indicator { width:14px;height:14px;border:1px solid #0a7a9a;
                border-radius:2px;background:#020508; }
            QCheckBox::indicator:checked { background:#00d4ff;border:1px solid #00d4ff; }
            QComboBox { background:#061218;color:#00d4ff;border:1px solid #0a7a9a;
                border-radius:3px;padding:4px 8px;font-family:Consolas,monospace;font-size:9px; }
            QComboBox QAbstractItemView { background:#061218;color:#00d4ff;
                border:1px solid #0a7a9a;selection-background-color:#0a2a3a; }
            QGroupBox { border:1px solid #0d3040;border-radius:4px;margin-top:10px;
                padding:12px 8px 8px 8px;color:#00d4ff;font-weight:bold;font-size:9px; }
            QGroupBox::title { subcontrol-origin:margin;left:8px;padding:0 4px;color:#00d4ff; }
            QDockWidget { color:#00d4ff;font-family:Consolas,monospace;font-weight:bold;
                background:#020508;border:1px solid #0a7a9a; }
            QScrollArea { border:none;background:#020508; }
            QScrollBar:vertical { background:#020508;width:10px;border:none; }
            QScrollBar::handle:vertical { background:#0a7a9a;border-radius:5px;min-height:20px; }
            QSpinBox { background:#061218;color:#00d4ff;border:1px solid #0a7a9a;
                border-radius:3px;padding:3px;font-family:Consolas,monospace; }
        """)
