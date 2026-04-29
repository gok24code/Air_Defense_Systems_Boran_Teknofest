"""
Veri sınıfları — Hedef ve ilgili yapılar.
"""
from dataclasses import dataclass
from core.constants import MERKEZ_AZIMUT


@dataclass
class Hedef:
    """Algılanan veya simüle edilen tek bir hedef."""
    id: int
    x: int = 0
    y: int = 0
    genislik: int = 30
    yukseklik: int = 30
    alan: float = 900.0
    mesafe_tahmini: float = 10.0
    aci: float = MERKEZ_AZIMUT
    yukselti_aci: float = 0.0
    tehdit: bool = True
    kayip_kare: int = 0
    kilitli: bool = False
    vuruldu: bool = False
    yok_olma_sayaci: int = 0
    # Hibrit Algılama
    sinif: str = ""
    guven: float = 0.0
    renk_sinif: str = ""
    dost: bool = False
    delta_x: float = 0.0
    delta_y: float = 0.0
    kaynak: str = "hibrit"
    # Simülasyon
    sim_mesafe: float = 200.0
    sim_hiz: float = 0.1
    sim_yon: float = 1.0
    sim_boyut: float = 20.0
    # Takip
    hiz_x: float = 0.0
    hiz_y: float = 0.0
    filtered_x: float = 0.0
    filtered_y: float = 0.0
    tahmin_x: float = 0.0
    tahmin_y: float = 0.0
    tahmin_aci: float = 0.0
    tahmin_yuk: float = 0.0
    oncelik_puani: float = 0.0
    kilit_tipi: str = ""
    onleme_x: float = 0.0
    onleme_y: float = 0.0
    onleme_aci: float = 0.0
    onleme_yuk: float = 0.0
    merkez_suresi: float = 0.0
    dogum_zamani: float = 0.0
    son_gorulme: float = 0.0
    # YOLO Kutusu Koordinatları
    yolo_x1: int = 0
    yolo_y1: int = 0
    yolo_x2: int = 0
    yolo_y2: int = 0
    # HSV Hassas Kilitlenme Kutusu (YOLO içindeki kırmızı nesne)
    hsv_box_x: int = 0
    hsv_box_y: int = 0
    hsv_box_w: int = 0
    hsv_box_h: int = 0
