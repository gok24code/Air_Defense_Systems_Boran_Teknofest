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
    VARSAYILAN_DIKEY_GOV, DIKEY_GOV_MIN, DIKEY_GOV_MAX,
    VARSAYILAN_TILT_MENZIL, TILT_MENZIL_MIN, TILT_MENZIL_MAX,
    SERVO_PAN_MIN, SERVO_PAN_MAX,
    SERVO_MAX_DEG_PER_SEC, KILIT_HISTEREZIS_PAYI,
    PID_KP, PID_KI, PID_KD,
    ATES_OLU_BOLGE, ATES_BEKLEME_SURESI,
    SERVO_PIX_DEADZONE, ATES_GUVEN_ESIK,
    HIZ_ONLEME_ESIK_PXPS,
    KAMERA_HEDEF_GENISLIK, KAMERA_HEDEF_YUKSEKLIK, REFERANS_GENISLIK,
    FONT_MONO, MACOS, UI_KAMERA_CIZIM_HZ, UI_PANEL_CIZIM_HZ,
)
from core.models import Hedef
from core.paths import proje_koku
from detection.hsv_detector import HSVAyarlari, RenkDogrulayici
from detection.hybrid_detector import YoloManager, HibritAlgilayici
from tracking.tracker import HedefTakipMotoru, PIDKontrolcu
from communication.serial_manager import ArduinoSeriManager
from utils.helpers import SimulasyonMotoru, PerformansLog
from ui.camera_view import KameraGorunumu
from ui.radar_panel import RadarWidget, DurumPaneli
from ui.hsv_panel import HSVAyarPaneli
from ui.camera_worker import KameraWorker, kamera_ac


class AnaEkran(QMainWindow):
    """Teknofest Hava Savunma Sistemi — ana pencere."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("TEKNOFEST HAVA SAVUNMA SİSTEMİ — KOMUTA KONTROL")

        screen = QApplication.primaryScreen().geometry()
        self.resize(int(screen.width()*0.95), int(screen.height()*0.95))

        ikon = proje_koku() / "logo.png"
        if ikon.is_file():
            self.setWindowIcon(QIcon(str(ikon)))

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
        self.dikey_gov   = VARSAYILAN_DIKEY_GOV
        self.tilt_menzil = VARSAYILAN_TILT_MENZIL
        self.kamera_modu = False
        # BUG FIX: mirror (aynala) sabit-monteli hedefleme kamerasi icin
        # varsayilan olarak KAPALI olmali. Acikken sol/sag ters gosteriyordu
        # (kamera goruntusu VE tum piksel-tabanli hedefleme/aci hesaplari
        # aynalanmis koordinatlar uzerinden calisiyordu — "hedef solda ama
        # radar sagda gosteriyor" bunun sonucuydu). "Selfie" tarzi kendine-
        # bakan kameralarda mantikli olan bu ayar, sabit/donen bir turret
        # kamerasinda gercek dunya ile ekrani ters dusuruyor.
        self.aynala      = False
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

        # ── Çizim seyreltme (bkz. core/constants.py UI_*_CIZIM_HZ) ──
        self._yeni_kare_var      = False
        self._son_kamera_cizim   = 0.0
        self._son_panel_cizim    = 0.0
        self._debug_cikti        = bool(os.environ.get("BORAN_DEBUG"))

        # ── PID ──
        # Buradaki clamp SADECE integral windup'a karşı bir güvenlik sınırıdır
        # (PID çıkışının mantıksız büyümesini önler). Motorun GERÇEKTEN
        # yetişebileceği fiziksel hız sınırı ayrı olarak _guncelle() içinde,
        # her karede SERVO_MAX_DEG_PER_SEC * gerçek_dt ile uygulanır — bkz. aşağıda.
        self.pid_pan  = PIDKontrolcu(kp=PID_KP, ki=PID_KI, kd=PID_KD,
                                     clamp=(-45.0, 45.0))
        self.pid_tilt = PIDKontrolcu(kp=PID_KP, ki=PID_KI, kd=PID_KD,
                                     clamp=(-self.tilt_menzil, self.tilt_menzil))
        self._onceki_kilitli_id: Optional[int] = None

        # ── Ateş Doğrulama ──
        self._ates_hazir = False
        self._merkez_giris_zamani: Optional[float] = None

        # ── Performans Log (5 dk periyotlu tek JSON + R2 sync) ──
        self.perf_log = PerformansLog(aktif=True, cihaz_bilgisi=self.yolo_algilayici.cihaz)

        # ── Zamanlayıcı ~60 FPS ──
        self._zamanlayici = QTimer(self)
        self._zamanlayici.timeout.connect(self._guncelle)
        self._zamanlayici.start(16)

        # YOLO yükleme asenkron bitiyor olabilir; 2s sonra durum labelını yenile
        QTimer.singleShot(2000, self._yolo_durum_guncelle)

    # ══════════════════ KAMERA ══════════════════

    @staticmethod
    def _detect_available_cameras(max_cameras=5):
        found = []
        for idx in range(max_cameras):
            try:
                cap = kamera_ac(idx)
                if cap.isOpened():
                    ret, frame = cap.read()
                    cap.release()
                    # Linux'ta V4L2 buffer'ın serbest kalması için bekle
                    # Yoksa hemen ardından açılan Worker "Bad file descriptor" alır
                    if sys.platform not in ("win32", "darwin"):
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
            if sys.platform not in ("win32", "darwin"):
                time.sleep(0.4)

        if idx >= len(self._available_cameras):
            self.kamera_modu = False; return
        real_idx = self._available_cameras[idx]
        self.kamera_worker = KameraWorker(real_idx, self.algilayici, self.aynala, self.takip)
        self.kamera_worker.yeni_kare_hazir.connect(self._on_yeni_kare)
        self.kamera_worker.start()
        self.kamera_modu = True

    def _on_yeni_kare(self, qimg: QImage, tespitler: list, w: int, h: int):
        # Worker, GUI bu kareyi bitirene kadar yeni kare işlemez (bkz.
        # KameraWorker.gui_mesgul) — erken return dahil her yolda serbest bırak.
        worker = self.sender()
        try:
            self._kare_isle(qimg, tespitler, w, h)
        finally:
            if isinstance(worker, KameraWorker):
                worker.kare_tuketildi()

    def _kare_isle(self, qimg: QImage, tespitler: list, w: int, h: int):
        if not self.kamera_modu: return
        self._yeni_kare_var = True
        # BUG FIX: self.azimut sabit (67.5°, hiç güncellenmiyor) — hedef.aci bu
        # sabite göre hesaplanınca kamera gerçekte nereye dönmüş olursa olsun
        # merkezdeki bir hedef her zaman ~67.5° gösteriliyordu. Radar'ın GÖV
        # konisi ise gerçek servo_pan'e göre çiziliyor (bkz. self.radar.azimut
        # aşağıda) — iki farklı referans, hedef noktası koninin dışına
        # kayıyormuş gibi görünüyordu. Artık ikisi de aynı gerçek referansı
        # (durum.servo_pan) kullanıyor.
        self.takip.guncelle(tespitler, self.durum.servo_pan, self.gov, w, h, self.dikey_gov)
        self.goruntu.kare_ayarla(qimg)
        panel_ac = self.hsv_dock.isVisible()
        self.algilayici.debug_aktif = panel_ac
        if panel_ac:
            self.hsv_panel.maske_widget.guncelle(self.algilayici.son_maske)
            self.hsv_panel.kenar_widget.guncelle(self.algilayici.son_edges)
            self.hsv_panel.kontur_widget.guncelle(self.algilayici.son_konturlar)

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

        # Dikey GÖV
        lb3b = QLabel("◆ DİKEY GÖRÜŞ AÇISI"); lb3b.setObjectName("bolumBaslik")
        sag.addWidget(lb3b)
        self.dikey_gov_slider = QSlider(Qt.Orientation.Horizontal)
        self.dikey_gov_slider.setRange(DIKEY_GOV_MIN, DIKEY_GOV_MAX)
        self.dikey_gov_slider.setValue(int(self.dikey_gov))
        self.dikey_gov_slider.valueChanged.connect(self._dikey_gov_degisti)
        sag.addWidget(self.dikey_gov_slider)
        self.dikey_gov_oku = QLabel(f"DGÖV {self.dikey_gov:.0f}° (±{self.dikey_gov/2:.0f}°)")
        self.dikey_gov_oku.setObjectName("gosterge")
        sag.addWidget(self.dikey_gov_oku, alignment=Qt.AlignmentFlag.AlignHCenter)

        # Tilt Menzili (Y ekseni fiziksel hareket menzili — motor testiyle canli ayarlanir)
        lb3c = QLabel("◆ TİLT MENZİLİ (Y EKSENİ)"); lb3c.setObjectName("bolumBaslik")
        sag.addWidget(lb3c)
        self.tilt_menzil_slider = QSlider(Qt.Orientation.Horizontal)
        self.tilt_menzil_slider.setRange(TILT_MENZIL_MIN, TILT_MENZIL_MAX)
        self.tilt_menzil_slider.setValue(int(self.tilt_menzil))
        self.tilt_menzil_slider.valueChanged.connect(self._tilt_menzil_degisti)
        sag.addWidget(self.tilt_menzil_slider)
        self.tilt_menzil_oku = QLabel(f"TİLT ±{self.tilt_menzil:.0f}°")
        self.tilt_menzil_oku.setObjectName("gosterge")
        sag.addWidget(self.tilt_menzil_oku, alignment=Qt.AlignmentFlag.AlignHCenter)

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
        self.chk_aynala = QCheckBox("Kamera Aynala"); self.chk_aynala.setChecked(False)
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

        # Algılama modlarını ayrı ayrı test edebilmek için 3'lü seçim
        alg_yer = QHBoxLayout(); alg_yer.addWidget(QLabel("Algılama Modu:"))
        self.algilama_modu_combo = QComboBox()
        self.algilama_modu_combo.addItems([
            "HİBRİT (YOLO+HSV)", "SADECE YOLO", "SADECE HSV (Kırmızı)",
        ])
        self.algilama_modu_combo.currentIndexChanged.connect(self._algilama_modu_degisti)
        alg_yer.addWidget(self.algilama_modu_combo); sag.addLayout(alg_yer)

        # PID Ayarları
        gb_pid = QGroupBox("◆ PID KATSAYI MANUEL AYARLAMA MENÜSÜ")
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
        sag.addWidget(gb_pid)

        # Ateş doğrulama etiketi
        self.ates_durum_lbl = QLabel("🎯 ATEŞ: HAZIR DEĞİL")
        self.ates_durum_lbl.setStyleSheet(
            "color:#FF6666;font-weight:bold;font-size:12px;"
            "padding:4px;border:1px solid rgba(255,0,0,0.3);border-radius:3px;")
        sag.addWidget(self.ates_durum_lbl)

        # Servo sınır bilgisi (Tilt menzili slider'ıyla canlı güncellenir)
        self.servo_sinir_lbl = QLabel(
            f"Servo: Pan {SERVO_PAN_MIN:.0f}°–{SERVO_PAN_MAX:.0f}° | "
            f"Tilt ±{self.tilt_menzil:.0f}°")
        sag.addWidget(self.servo_sinir_lbl)

        # Ekran görüntüsü & HSV panel
        btn_ss = QPushButton("📸 EKRAN GÖRÜNTÜSÜ (F5)"); btn_ss.setObjectName("kontrolBtn")
        btn_ss.pressed.connect(self._ekran_goruntusu); sag.addWidget(btn_ss)
        self.btn_hsv = QPushButton("🎨 HSV AYARLARI AÇ/KAPAT"); self.btn_hsv.setObjectName("kontrolBtn")
        self.btn_hsv.pressed.connect(self._hsv_toggle); sag.addWidget(self.btn_hsv)

        # ── Seri Port Kontrolü (Tek Arduino — X & Y birleşik) ──
        gb_serial = QGroupBox("◆ SERİ PORT KONTROL (Arduino X+Y)")
        gb_serial.setObjectName("bolumBaslik")
        vb = QVBoxLayout(gb_serial)

        portlar = self.seri.mevcut_portlar()

        plav = QHBoxLayout(); plav.addWidget(QLabel("Port:"))
        self.serial_combo = QComboBox(); self.serial_combo.addItems(portlar)
        plav.addWidget(self.serial_combo); vb.addLayout(plav)

        blay = QHBoxLayout(); blay.addWidget(QLabel("Baud Rate:"))
        self.baud_spin = QSpinBox(); self.baud_spin.setRange(9600, 115200)
        self.baud_spin.setValue(115200); blay.addWidget(self.baud_spin); vb.addLayout(blay)

        btnlay = QHBoxLayout()
        self.btn_baglan = QPushButton("🔌 BAĞLAN"); self.btn_baglan.setObjectName("kontrolBtn")
        self.btn_baglan.pressed.connect(self._seri_baglan); btnlay.addWidget(self.btn_baglan)
        self.btn_kes = QPushButton("🚫 KES"); self.btn_kes.setObjectName("kontrolBtn")
        self.btn_kes.pressed.connect(self._seri_kes); self.btn_kes.setEnabled(False)
        btnlay.addWidget(self.btn_kes); vb.addLayout(btnlay)

        self.btn_home = QPushButton("🏠 HOME"); self.btn_home.setObjectName("kontrolBtn")
        self.btn_home.pressed.connect(self.seri.home_komutu_gonder)
        vb.addWidget(self.btn_home)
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

    def _dikey_gov_degisti(self, v):
        self.dikey_gov = float(v)
        self.dikey_gov_oku.setText(f"DGÖV {self.dikey_gov:.0f}° (±{self.dikey_gov/2:.0f}°)")

    def _tilt_menzil_degisti(self, v):
        self.tilt_menzil = float(v)
        self.tilt_menzil_oku.setText(f"TİLT ±{self.tilt_menzil:.0f}°")
        self.servo_sinir_lbl.setText(
            f"Servo: Pan {SERVO_PAN_MIN:.0f}°–{SERVO_PAN_MAX:.0f}° | "
            f"Tilt ±{self.tilt_menzil:.0f}°")
        self.pid_tilt.clamp_min, self.pid_tilt.clamp_max = -self.tilt_menzil, self.tilt_menzil
        # Menzil daraltıldıysa mevcut servo_tilt yeni sınırın dışında kalmasın
        self.durum.servo_tilt = max(-self.tilt_menzil, min(self.tilt_menzil, self.durum.servo_tilt))

    def _aynala_degisti(self, v):
        self.aynala = (v == Qt.CheckState.Checked.value)
        if self.kamera_worker: self.kamera_worker.aynala = self.aynala

    def _kamera_secildi(self, idx):
        self._kamera_idx = idx; self._kamera_ac(idx)

    def _yolo_guven_degisti(self, v):
        self.yolo_guven_lbl.setText(f"{v}%")
        if self.yolo_algilayici: self.yolo_algilayici.guven_esik = v/100.0

    def _yolo_durum_guncelle(self):
        """YOLO yükleme tamamlandıktan sonra UI labelını gerçek duruma göre güncelle."""
        if not hasattr(self, "yolo_durum_lbl"):
            return
        if self.yolo_algilayici.hazir:
            self.yolo_durum_lbl.setText(f"YOLOv11: {self.yolo_algilayici.model_yolu.name} AKTIF")
            self.yolo_durum_lbl.setStyleSheet("color:#00FF66;font-weight:bold;")
        else:
            self.yolo_durum_lbl.setText("YOLOv11 MODELI (best.pt) BULUNAMADI!")
            self.yolo_durum_lbl.setStyleSheet(
                "color:#FF0000;font-weight:bold;border:1px solid #FF0000;"
                "padding:4px;border-radius:3px;background:rgba(255,0,0,0.1);")

    def _algilama_modu_degisti(self, idx):
        self.algilayici.algilama_modu = ("HIBRIT", "YOLO", "HSV")[idx]

    def _pid_kp_degisti(self, v):
        kp = v/100.0; self.pid_kp_lbl.setText(f"{kp:.2f}")
        self.pid_pan.kp = kp; self.pid_tilt.kp = kp

    def _pid_ki_degisti(self, v):
        ki = v/1000.0; self.pid_ki_lbl.setText(f"{ki:.3f}")
        self.pid_pan.ki = ki; self.pid_tilt.ki = ki

    def _pid_kd_degisti(self, v):
        kd = v/100.0; self.pid_kd_lbl.setText(f"{kd:.2f}")
        self.pid_pan.kd = kd; self.pid_tilt.kd = kd

    def _hsv_toggle(self):
        self.hsv_dock.setVisible(not self.hsv_dock.isVisible())

    def _ekran_goruntusu(self):
        ts = time.strftime("%Y%m%d_%H%M%S")
        dosya = os.path.join(os.path.dirname(__file__), f"../ekran_{ts}.png")
        self.grab().save(dosya, "PNG")

    def _ates_et(self):
        self.goruntu.ates_efekti()
        hedefler = self.takip.hedefler if self.kamera_modu else self.simulasyon.hedefler
        adaylar  = [h for h in hedefler
                    if h.tehdit and not h.vuruldu and abs(h.aci - self.durum.servo_pan) <= self.gov/2]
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
        p = self.serial_combo.currentText()
        baud = self.baud_spin.value()
        if self.seri.baglan(p, baud):
            self.btn_baglan.setEnabled(False); self.btn_kes.setEnabled(True)
            self.serial_combo.setEnabled(False)
            self.baud_spin.setEnabled(False)

    def _seri_kes(self):
        self.seri.baglantiyi_kes()
        self.btn_baglan.setEnabled(True); self.btn_kes.setEnabled(False)
        self.serial_combo.setEnabled(True)
        self.baud_spin.setEnabled(True)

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

        hedefler: List[Hedef] = []
        if self.kamera_modu:
            hedefler = self.takip.hedefler
        else:
            self.simulasyon.guncelle(dt)
            hedefler = self.simulasyon.hedefler

        for h in hedefler:
            if h.vuruldu and h.yok_olma_sayaci > 0:
                h.yok_olma_sayaci -= 1

        # ── Hedef Seçimi (histerezisli) ──
        # Kilit her karede en yüksek puanlıya kaymaz: birden fazla tehdit
        # aday olduğunda puanlar kare-kare küçük farklarla yer değiştirebilir
        # (mesafe/güven jitter'ı). Ham max() kilidin her karede farklı bir
        # hedefe sıçramasına — ekranda "rastgele noktalara yönelme" hissine —
        # yol açıyordu. Artık mevcut kilit, rakip en az KILIT_HISTEREZIS_PAYI
        # kadar daha yüksek puan almadıkça korunur.
        oncelikli_hedef = None
        uygun = [t for t in hedefler
                 if t.tehdit and not t.vuruldu
                 and abs(t.aci - self.durum.servo_pan) <= self.gov/2]
        if uygun:
            en_iyi = max(uygun, key=lambda t: t.oncelik_puani)
            mevcut = next((t for t in uygun if t.id == self._onceki_kilitli_id), None) \
                if self._onceki_kilitli_id is not None else None
            if mevcut is not None and en_iyi.id != mevcut.id and \
                    en_iyi.oncelik_puani < mevcut.oncelik_puani + KILIT_HISTEREZIS_PAYI:
                oncelikli_hedef = mevcut
            else:
                oncelikli_hedef = en_iyi

        kilitli_id = oncelikli_hedef.id if oncelikli_hedef else None
        self.goruntu._kilitli_id = kilitli_id
        if kilitli_id != self._onceki_kilitli_id:
            self.pid_pan.sifirla(); self.pid_tilt.sifirla()
            self._merkez_giris_zamani = None; self._ates_hazir = False
            self._onceki_kilitli_id = kilitli_id
            self.ates_durum_lbl.setText("🎯 ATEŞ: HAZIR DEĞİL")

        # ── Delta (Piksel Hatası) ──
        delta_x = delta_y = 0.0
        frame_edge_risk   = 0.0
        frame_w = self.goruntu._kare.width()  if (self.kamera_modu and self.goruntu._kare) else KAMERA_HEDEF_GENISLIK
        frame_h = self.goruntu._kare.height() if (self.kamera_modu and self.goruntu._kare) else KAMERA_HEDEF_YUKSEKLIK
        # 720p (1280px) referansina gore dinamik piksel olcegi (1080p'de 1.5x):
        # tum piksel esikleri farkli cozunurluklerde ayni acisal karsiligi korur.
        px_olcek = max(frame_w, 1) / REFERANS_GENISLIK
        onleme_x, onleme_y = frame_w/2.0, frame_h/2.0

        if oncelikli_hedef:
            if self.kamera_modu:
                # Onleme (lead) sadece gercekten hareket eden hedeflerde
                # uygulanir. hiz_x/hiz_y ham (filtresiz) piksel konumlarindan
                # turedigi icin sabit duran bir hedefte bile kucuk kutu
                # titremesinden kaynaklanan "sahte hiz" gosterebilir; bu sahte
                # hiz onleme_x/y'ye eklenirse nisangah hedef tam ortadayken bile
                # sag-sola sallanir. (BUG FIX)
                gecikme = 0.15
                hiz_buyukluk = math.hypot(oncelikli_hedef.hiz_x, oncelikli_hedef.hiz_y)
                if hiz_buyukluk >= HIZ_ONLEME_ESIK_PXPS * px_olcek:
                    onleme_x = oncelikli_hedef.x + oncelikli_hedef.hiz_x * gecikme
                    onleme_y = oncelikli_hedef.y + oncelikli_hedef.hiz_y * gecikme
                else:
                    onleme_x = oncelikli_hedef.x
                    onleme_y = oncelikli_hedef.y
                delta_x  = onleme_x - frame_w/2.0
                delta_y  = onleme_y - frame_h/2.0
                oncelikli_hedef.delta_x = delta_x
                oncelikli_hedef.delta_y = delta_y
                et = frame_w * 0.15
                if abs(delta_x) > et or abs(delta_y) > frame_h*0.15:
                    hn = math.hypot(oncelikli_hedef.hiz_x, oncelikli_hedef.hiz_y)
                    if hn > 60.0 * px_olcek:
                        frame_edge_risk = min(1.0, (abs(delta_x)/et)**1.5)
            else:
                delta_x = (oncelikli_hedef.aci - self.durum.servo_pan) * (frame_w / self.gov)
                delta_y = (oncelikli_hedef.yukselti_aci - 0.0)  * (frame_h / (self.dikey_gov / 2.0))
                onleme_x = frame_w/2.0 + delta_x
                onleme_y = frame_h/2.0 - delta_y

        # ── PID Kontrol: Deadzone + Normalize + Yakınlık Tabanlı Yavaşlama ──
        if oncelikli_hedef:
            lock_str = self.takip._lock_ozellikleri.get(oncelikli_hedef.id, 0.0)

            # Piksel uzayında ölü bölge: deadzone içindeyse hareketi sıfırla
            # Küçük salınımları PID'e sokmadan önce yoksay → hunting önlenir
            servo_deadzone = SERVO_PIX_DEADZONE * px_olcek
            eff_dx = 0.0 if abs(delta_x) < servo_deadzone else delta_x
            eff_dy = 0.0 if abs(delta_y) < servo_deadzone else delta_y

            # Normalize et: ±1.0 (ekran boyutundan bağımsız, tüm kamera çözünürlüklerinde aynı davranış)
            # Yakınlık tabanlı yavaşlama bu normalizasyon sayesinde otomatik çalışır:
            # küçük norm_x → küçük PID çıkışı → yavaş hareket (merkeze yakınken)
            norm_x = eff_dx / max(frame_w / 2.0, 1.0)
            norm_y = eff_dy / max(frame_h / 2.0, 1.0)

            # Güçlü kilit varsa integral sızdır (anti-windup)
            if lock_str > 0.6:
                self.pid_pan._integral  *= 0.95
                self.pid_tilt._integral *= 0.95

            # PID: normalize hata (±1) → bu karede hareket edilecek derece (istenen)
            delta_pan  = self.pid_pan.hesapla(norm_x)
            delta_tilt = self.pid_tilt.hesapla(norm_y)

            # ── Fiziksel Sınır Senkronizasyonu (KRİTİK) ──
            # AccelStepper (Arduino) tek komutta sabit bir dereceyle sınırlı değil;
            # kendi hız/ivme profiliyle SERVO_MAX_DEG_PER_SEC derece/saniyeyi
            # aşamaz. Python'daki "sanal" pozisyon (durum.servo_pan) bu gerçek
            # fiziksel hızdan daha hızlı büyürse, motor hiç yetişemeden Python
            # hedefe ulaşıldığını sanır ve bir sonraki karede yeni, tutarsız bir
            # açı gönderir → gerçek pozisyon gittikçe sapar ("rastgele nokta").
            # Çözüm: bu karede izin verilen azami hareketi GERÇEK geçen süreye
            # (dt) göre hesapla, sabit bir sayı değil.
            dt_guvenli   = min(max(dt, 1e-3), 0.1)
            max_delta    = SERVO_MAX_DEG_PER_SEC * dt_guvenli
            delta_pan    = max(-max_delta, min(max_delta, delta_pan))
            delta_tilt   = max(-max_delta, min(max_delta, delta_tilt))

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

        target_pan  = max(SERVO_PAN_MIN,       min(SERVO_PAN_MAX,      target_pan))
        target_tilt = max(-self.tilt_menzil,   min(self.tilt_menzil,  target_tilt))

        # Servo pozisyonunu kaydet (lerp yok — PID hız kontrolcüsü olarak çalışır)
        self.durum.servo_pan  = target_pan
        self.durum.servo_tilt = target_tilt

        # ── Ateş Doğrulama ──
        if oncelikli_hedef and self.kamera_modu:
            ls = self.takip._lock_ozellikleri.get(oncelikli_hedef.id, 0.0)
            adap_bekle = ATES_BEKLEME_SURESI * (1.0 - ls*0.4)
            ates_olu_bolge = ATES_OLU_BOLGE * px_olcek
            merkezde   = (abs(delta_x) <= ates_olu_bolge and
                          abs(delta_y) <= ates_olu_bolge)
            if merkezde:
                if self._merkez_giris_zamani is None:
                    self._merkez_giris_zamani = simdi
                # Güven skoru kontrolü: YOLO tespitinde eşiğin altındaysa ates engellenir
                guven_yeterli = (oncelikli_hedef.guven == 0.0 or
                                 oncelikli_hedef.guven >= ATES_GUVEN_ESIK)
                if simdi - self._merkez_giris_zamani >= adap_bekle and guven_yeterli:
                    self._ates_hazir = True
                else:
                    self._ates_hazir = False
            else:
                self._merkez_giris_zamani = None; self._ates_hazir = False
        else:
            self._ates_hazir = False

        # Ateş UI güncelle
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
            # Tanılama çıktısı 60 Hz'de terminale basılınca CPU harcıyor;
            # gerektiğinde BORAN_DEBUG=1 ile açılır.
            if tilt_degisti and self._debug_cikti:
                y_arduino = self.seri.TILT_OFFSET_ARDUINO - self.durum.servo_tilt
                print(f"[Y-DEBUG] delta_y={delta_y:+.1f}px  servo_tilt={self.durum.servo_tilt:+.2f}  -> y_arduino={y_arduino:.1f}")
            self.seri.gonder(self.durum.servo_pan, self.durum.servo_tilt)
            self._son_gonderilen_pan  = self.durum.servo_pan
            self._son_gonderilen_tilt = self.durum.servo_tilt

        # ── Performans Log ──
        self.perf_log.kaydet(
            fps=fps, hedef_sayisi=len(hedefler),
            tehdit_sayisi=sum(1 for h in hedefler if h.tehdit),
            kilitli_id=kilitli_id, delta_x=delta_x, delta_y=delta_y,
            servo_pan=target_pan, servo_tilt=target_tilt,
            algilama_modu="Hibrit", ates_hazir=self._ates_hazir,
            oncelik_puani=oncelikli_hedef.oncelik_puani if oncelikli_hedef else 0.0)

        # ── Widget Güncelle ──
        self.goruntu.azimut      = self.durum.servo_pan
        self.goruntu.gov         = self.gov
        self.goruntu.dikey_gov   = self.dikey_gov
        self.goruntu.kamera_modu = self.kamera_modu
        self.goruntu._fps_gercek = fps
        self.goruntu._ates_hazir = self._ates_hazir
        self.goruntu.hedefleri_ayarla(hedefler)
        self.radar.azimut = self.durum.servo_pan
        self.radar.gov    = self.gov
        self.radar.hedefleri_ayarla(hedefler)
        self.durum.azimut      = self.azimut
        self.durum.gov         = self.gov
        self.durum.kamera_modu = self.kamera_modu
        self.durum._ates_hazir = self._ates_hazir
        self.durum.hedefleri_ayarla(hedefler)
        self._ciz(simdi)

    def _ciz(self, simdi: float):
        """
        Widget'ları yeniden çizer. Windows/Linux'ta her tick (eski davranış).
        macOS'ta kamera görünümü yeni kare geldikçe (en fazla UI_KAMERA_CIZIM_HZ),
        radar/durum paneli UI_PANEL_CIZIM_HZ ile çizilir; kontrol döngüsü
        etkilenmez. Kamera takılırsa HUD donmasın diye 0.25 s'de bir yine çizilir.
        """
        if not MACOS:
            self.goruntu.update(); self.radar.update(); self.durum.update()
            return

        gecen = simdi - self._son_kamera_cizim
        kamera_ciz = gecen >= 0.9 / UI_KAMERA_CIZIM_HZ and (
            not self.kamera_modu or self._yeni_kare_var
            or self.goruntu._atis_efekti > 0 or gecen >= 0.25)
        if kamera_ciz:
            self._yeni_kare_var = False
            self._son_kamera_cizim = simdi
            self.goruntu.update()
        if simdi - self._son_panel_cizim >= 0.9 / UI_PANEL_CIZIM_HZ:
            self._son_panel_cizim = simdi
            self.radar.update(); self.durum.update()

    def closeEvent(self, event):
        if hasattr(self, 'perf_log'): self.perf_log.kapat()
        if self.kamera_worker:        self.kamera_worker.stop()
        super().closeEvent(event)

    # ══════════════════ STİL ══════════════════

    def _stil_uygula(self):
        self.setStyleSheet(("""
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
        """).replace("Consolas", FONT_MONO))
