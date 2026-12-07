"""
Sabitler ve konfigurasyon degerleri.
"""
import sys

from PyQt6.QtGui import QColor, QFont

from core.paths import kalibrasyon_dosya_yolu

MACOS = sys.platform == "darwin"
WINDOWS = sys.platform == "win32"
LINUX = not MACOS and not WINDOWS

# ── macOS isi/enerji ayarlari ──
# Kontrol dongusu (_guncelle: hedef secimi + PID + seri gonderim) her platformda
# 60 Hz kalir — takip davranisi degismez. macOS'ta yalnizca ekran cizimi ve
# kamera kare hizi seyreltilir: kamera 30 FPS'te ~30 Hz'den sik cizim yeni bilgi
# tasimaz, Retina ekranda her cizim tum pencereyi yeniden rasterize eder.
KAMERA_HEDEF_FPS = 30 if MACOS else 60
UI_KAMERA_CIZIM_HZ = 30 if MACOS else 60
UI_PANEL_CIZIM_HZ = 15 if MACOS else 60

# ── Platforma gore kamera cozunurlugu ve YOLO giris boyutu ──
# Windows (NVIDIA CUDA): 1920x1080 kamera + imgsz=1280 -> tam 1.5x kucultme
# (2x alti oldugu icin bilinear aliasing olusmaz; HSV ROI tam 1080p'den kesilir).
# macOS / Linux: 1280x720 + imgsz=640 -> tam 2.0x kucultme (isi/enerji dengesi).
KAMERA_HEDEF_GENISLIK = 1920 if WINDOWS else 1280
KAMERA_HEDEF_YUKSEKLIK = 1080 if WINDOWS else 720
YOLO_IMGSZ = 1280 if WINDOWS else 640
# Piksel tabanli sabitlerin (ATES_OLU_BOLGE, SERVO_PIX_DEADZONE, esleme_mesafe,
# mesafe_k vb.) kalibre edildigi referans kare genisligi; farkli cozunurluklerde
# olcek = frame_w / REFERANS_GENISLIK ile acisal tutarlilik korunur.
REFERANS_GENISLIK = 1280.0
# Animasyonlar (radar taramasi, nisangah donusu) cizim sayisina degil gercek
# zamana baglidir; bu deger "saniyedeki animasyon adimi"dir (eski 60 Hz hizi).
ANIMASYON_ADIM_HZ = 60.0

# Azimut sinirlari
MIN_AZIMUT = 0.0
MAX_AZIMUT = 135.0
MERKEZ_AZIMUT = 67.5
VARSAYILAN_GOV = 90.0

# Dikey gorus acisi (toplam derece) - onceden tracker.py icinde sabit 22.5*2=45.0
# olarak gomuluydu, artik menuden ayarlanabilir. Ust kenar = +DIKEY_GOV/2,
# alt kenar = -DIKEY_GOV/2.
VARSAYILAN_DIKEY_GOV = 45.0
DIKEY_GOV_MIN = 20
DIKEY_GOV_MAX = 90

# Servo / step motor sinirlari
SERVO_PAN_MIN = 0.0
SERVO_PAN_MAX = 135.0
SERVO_TILT_MIN = -30.0
SERVO_TILT_MAX = 30.0

# Tilt menzili (yarim aralik, derece) - artik menuden canli ayarlanabiliyor.
# SERVO_TILT_MIN/MAX yukarida sadece varsayilan/gosterge amacli birakildi.
# Arduino tarafinda merkez 90 derece kabul edildigi icin (bkz. serial_manager.py
# TILT_OFFSET_ARDUINO ve autoHome(90.0, 90.0)), TILT_MENZIL_MAX=90 secilirse
# Arduino'ya giden acinin 0-180 sinirinin tam ucuna kadar cikilabilir.
VARSAYILAN_TILT_MENZIL = 30.0
TILT_MENZIL_MIN = 10
TILT_MENZIL_MAX = 90

# PID varsayilan degerler
PID_KP = 18.0
PID_KI = 0.4
PID_KD = 2.5

# Ates dogrulama
ATES_OLU_BOLGE = 15
ATES_BEKLEME_SURESI = 0.3
ATES_GUVEN_ESIK = 0.55
SERVO_SMOOTH_RATIO = 0.15
SERVO_PIX_DEADZONE = 12

# Hiz-tahmini onleme (lead) esigi: hedefin ham piksel hizi (px/s) bu esigin
# altindaysa "hareket ediyor" sayilmaz, onleme uygulanmaz. hiz_x/hiz_y HAM
# (filtresiz) piksel konumlarindan turetiliyor; sabit/yavas duran bir hedefte
# bu ham hiz sadece algilama gurultusudur (kutu titremesi) ve onleme_x/y'ye
# eklenince hedef sabit dursa bile nisangahi sag-sola sallar. Esigin
# uzerindeyse (gercekten hareket eden hedef) onleme normal calisir.
HIZ_ONLEME_ESIK_PXPS = 40.0

# ── Step Motor Fiziksel Hiz Siniri ──
# ardu/X_Y_oriented_step_motor_fully_functional.ino icindeki MAX_SPEED_NORMAL
# ile AYNI OLMALI. Degistirirsen ikisini BIRLIKTE guncelle — aksi halde yazilim
# motorun fiziksel olarak yetisemeyecegi bir hiz varsayar ve "sanal" servo
# pozisyonu gercek pozisyondan kopar (overshoot / rastgele noktalara sapma).
#
# 600 pps ihtiyatli/guvenli bir baslangic degeridir (28BYJ-48 dislidir, pan/tilt
# yukunu tasirken 1200-1500 pps gibi degerlerde adim kaybedip gercek pozisyondan
# sapabilir — "yazilim motora gore hala cok hizli" hissi tam olarak budur).
# Motorun GERCEKTE kaybetmeden dondugu en yuksek hizi bulmak icin:
#   1) Bu degeri (ve .ino'dakini) kucuk artislarla (ornegin +100) yukselt,
#   2) Her seferinde HOME komutuyla sifirla, birkac tam-menzil hareket yaptir,
#   3) Motor "hirlamaya"/senkron kaybetmeye basladigi ilk deger - %20 pay =
#      guvenli ust sinirin.
STEPPER_STEPS_PER_DEGREE = 4096.0 / 360.0                              # 28BYJ-48 HALF4WIRE: ~11.38 adim/derece
STEPPER_MAX_SPEED_PPS    = 600.0                                       # adim/saniye — Arduino ile senkron (asagiya bak)
SERVO_MAX_DEG_PER_SEC    = STEPPER_MAX_SPEED_PPS / STEPPER_STEPS_PER_DEGREE  # ~131.8 derece/saniye

# Hedef kilidi histerezisi: kilitli hedef sadece bu kadar (puan) daha yuksek
# oncelikli baska bir hedef cikarsa degistirilir. Yoksa iki hedefin puanlari
# karede-karede kucuk farklarla yer degistirdiginde kilit sicrar (rastgele
# noktalara yonelme hissi verir).
KILIT_HISTEREZIS_PAYI = 15.0

TRAIL_DECAY_RATE = 0.92
EMA_ALPHA = 0.5

# Diger
KALIBRASYON_DOSYA = str(kalibrasyon_dosya_yolu())
# Consolas macOS/Linux'ta yok; eksik aile Qt'de yavas font-alias taramasina yol acar.
FONT_MONO = "Menlo" if MACOS else ("Consolas" if WINDOWS else "DejaVu Sans Mono")

# Renk paleti
COL_BG = QColor("#050505")
COL_CYAN = QColor("#00FFFF")
COL_CYAN_DIM = QColor(0, 255, 255, 50)
COL_CYAN_MID = QColor(0, 255, 255, 110)
COL_RED = QColor("#FF0000")
COL_RED_DIM = QColor(255, 0, 0, 45)
COL_RED_MID = QColor(255, 0, 0, 110)
COL_GREEN = QColor("#00FF66")
COL_AMBER = QColor("#FFAA00")
COL_GRID = QColor(0, 255, 255, 16)
COL_GRID_MAJOR = QColor(0, 255, 255, 32)
COL_TEXT = QColor(0, 255, 255, 200)
COL_PANEL = QColor(8, 12, 18, 220)
COL_PANEL_EDGE = QColor(0, 255, 255, 40)
COL_BLUE = QColor("#0088FF")
COL_BLUE_DIM = QColor(0, 136, 255, 50)
COL_BLUE_MID = QColor(0, 136, 255, 110)
COL_GREEN_DIM = QColor(0, 255, 102, 50)
COL_GREEN_MID = QColor(0, 255, 102, 110)
COL_WHITE = QColor("#FFFFFF")
COL_WHITE_DIM = QColor(255, 255, 255, 80)
COL_WHITE_MID = QColor(255, 255, 255, 160)

# On-hesaplanmis fontlar
_FONT_MONO_7 = QFont(FONT_MONO, 7)
_FONT_MONO_8 = QFont(FONT_MONO, 8)
_FONT_MONO_9 = QFont(FONT_MONO, 9)
_FONT_MONO_9B = QFont(FONT_MONO, 9, QFont.Weight.Bold)
_FONT_MONO_10 = QFont(FONT_MONO, 10)
_FONT_MONO_10B = QFont(FONT_MONO, 10, QFont.Weight.Bold)
