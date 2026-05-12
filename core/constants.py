"""
Sabitler ve konfigürasyon değerleri.
Tüm modüller bu dosyayı import eder.
"""
from PyQt6.QtGui import QColor, QFont

# ── Azimut Sınırları ──
MIN_AZIMUT    = 0.0
MAX_AZIMUT    = 135.0
MERKEZ_AZIMUT = 67.5
VARSAYILAN_GOV = 60.0

# ── Servo / Step Motor Sınırları ──
SERVO_PAN_MIN  = 0.0
SERVO_PAN_MAX  = 135.0
SERVO_TILT_MIN = -30.0
SERVO_TILT_MAX = 30.0

# ── PID Varsayılan Değerler ──
# Giriş normalize edilmiş (±1.0) → çıkış derece/kare (hız kontrolcüsü)
# Kp=18: tam ekran hata → 18°/kare hareket
# Ki=0.4: kalıcı ofseti yavaşça düzelt
# Kd=2.5: hızlı değişimleri sönümle
PID_KP = 18.0
PID_KI = 0.4
PID_KD = 2.5

# ── Ateş Doğrulama ──
ATES_OLU_BOLGE      = 15       # piksel — ölü bölge yarıçapı
ATES_BEKLEME_SURESI = 0.3      # saniye — merkezde kalma süresi
SERVO_SMOOTH_RATIO  = 0.15     # Geriye uyumluluk için tutuldu (artık kullanılmıyor)
SERVO_PIX_DEADZONE  = 12       # piksel — bu eşiğin altındaki hata yoksayılır

# ── Servo Maksimum Adım (Arduino ile eşitlenmeli) ──
# Arduino .ino dosyalarındaki MAX_ADIM_DERECE ile AYNI değer olmalı.
# Python sanal pozisyonu (durum.servo_pan/tilt) bu değeri aşan delta biriktiremez;
# aksi hâlde Python sanal pozisyon fiziksel pozisyonun önüne geçer → drift + overshoot.
SERVO_PAN_MAX_DELTA  = 10.0   # derece — pan_x_axis.ino MAX_ADIM_DERECE = 10.0
SERVO_TILT_MAX_DELTA  = 8.0   # derece — tilt_y_axis.ino MAX_ADIM_DERECE = 8.0
TRAIL_DECAY_RATE    = 0.92
EMA_ALPHA           = 0.5

# ── Diğer ──
KALIBRASYON_DOSYA = "kalibrasyon.json"
FONT_MONO = "Consolas"

# ── Renk Paleti ──
COL_BG         = QColor("#050505")
COL_CYAN       = QColor("#00FFFF")
COL_CYAN_DIM   = QColor(0, 255, 255, 50)
COL_CYAN_MID   = QColor(0, 255, 255, 110)
COL_RED        = QColor("#FF0000")
COL_RED_DIM    = QColor(255, 0, 0, 45)
COL_RED_MID    = QColor(255, 0, 0, 110)
COL_GREEN      = QColor("#00FF66")
COL_AMBER      = QColor("#FFAA00")
COL_GRID       = QColor(0, 255, 255, 16)
COL_GRID_MAJOR = QColor(0, 255, 255, 32)
COL_TEXT       = QColor(0, 255, 255, 200)
COL_PANEL      = QColor(8, 12, 18, 220)
COL_PANEL_EDGE = QColor(0, 255, 255, 40)
COL_BLUE       = QColor("#0088FF")
COL_BLUE_DIM   = QColor(0, 136, 255, 50)
COL_BLUE_MID   = QColor(0, 136, 255, 110)
COL_GREEN_DIM  = QColor(0, 255, 102, 50)
COL_GREEN_MID  = QColor(0, 255, 102, 110)
COL_WHITE      = QColor("#FFFFFF")
COL_WHITE_DIM  = QColor(255, 255, 255, 50)
COL_WHITE_MID  = QColor(255, 255, 255, 110)

# ── Ön-hesaplanmış QFont nesneleri ──
_FONT_MONO_7   = QFont(FONT_MONO, 7)
_FONT_MONO_8   = QFont(FONT_MONO, 8)
_FONT_MONO_9   = QFont(FONT_MONO, 9)
_FONT_MONO_9B  = QFont(FONT_MONO, 9, QFont.Weight.Bold)
_FONT_MONO_10  = QFont(FONT_MONO, 10)
_FONT_MONO_10B = QFont(FONT_MONO, 10, QFont.Weight.Bold)
