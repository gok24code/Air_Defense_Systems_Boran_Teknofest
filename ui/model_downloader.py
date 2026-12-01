"""
BORAN — Ilk acilista tek YOLO modelini (best.pt) Cloudflare R2'den indiren
hafif PyQt6 ilerleme penceresi.
"""
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout,
)

from core.config import R2Ayarlari, r2_ayarlarini_yukle
from core.paths import model_dosya_yolu, yerel_verileri_goc_et
from utils.r2_sync import model_indir_otomatik


class _ModelIndirmeThread(QThread):
    ilerleme = pyqtSignal(int, int)
    bitti = pyqtSignal(bool, str)

    def __init__(self, hedef_yol: Path, ayarlar: R2Ayarlari):
        super().__init__()
        self._hedef = hedef_yol
        self._ayarlar = ayarlar
        self._iptal = False

    def iptal_et(self) -> None:
        self._iptal = True

    def run(self) -> None:
        ok, mesaj = model_indir_otomatik(
            hedef_yol=self._hedef,
            ayarlar=self._ayarlar,
            ilerleme_cb=lambda indirilen, toplam: self.ilerleme.emit(indirilen, toplam),
            iptal_kontrol=lambda: self._iptal,
        )
        self.bitti.emit(ok, mesaj)


class ModelIndirmeDialog(QDialog):
    """BORAN koyu temali model indirme penceresi."""

    def __init__(self, hedef_yol: Path, ayarlar: R2Ayarlari, parent=None):
        super().__init__(parent)
        self.setWindowTitle("BORAN — Model Hazirlaniyor")
        self.setFixedSize(460, 170)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.basarili = False

        self.setStyleSheet("""
            QDialog { background-color: #050a10; color: #a0d8e8; }
            QLabel { color: #a0d8e8; font-size: 12px; }
            QLabel#baslik { color: #00ffff; font-size: 14px; font-weight: bold; }
            QProgressBar {
                background: #0a1824; border: 1px solid #0a7a9a;
                border-radius: 4px; text-align: center; color: #ffffff; height: 22px;
            }
            QProgressBar::chunk { background: #00b8d4; border-radius: 3px; }
            QPushButton {
                background: #0b2233; color: #00ffff; border: 1px solid #0a7a9a;
                border-radius: 4px; padding: 6px 14px;
            }
            QPushButton:hover { background: #10364f; }
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        baslik = QLabel("YOLOv11 Modeli (best.pt) Indiriliyor...")
        baslik.setObjectName("baslik")
        layout.addWidget(baslik)

        self._durum = QLabel(f"Hedef: {hedef_yol}")
        self._durum.setWordWrap(True)
        layout.addWidget(self._durum)

        self._bar = QProgressBar()
        self._bar.setRange(0, 0)  # Boyut gelene kadar belirsiz animasyon
        layout.addWidget(self._bar)

        alt = QHBoxLayout()
        alt.addStretch()
        self._atla_btn = QPushButton("Atla (HSV Modu)")
        self._atla_btn.clicked.connect(self._iptal_tiklandi)
        alt.addWidget(self._atla_btn)
        layout.addLayout(alt)

        self._thread = _ModelIndirmeThread(hedef_yol, ayarlar)
        self._thread.ilerleme.connect(self._ilerleme_guncelle)
        self._thread.bitti.connect(self._tamamlandi)
        self._thread.start()

    def _ilerleme_guncelle(self, indirilen: int, toplam: int) -> None:
        mb_in = indirilen / (1024 * 1024)
        if toplam > 0:
            if self._bar.maximum() != 100:
                self._bar.setRange(0, 100)
            yuzde = min(100, int((indirilen / toplam) * 100))
            self._bar.setValue(yuzde)
            mb_top = toplam / (1024 * 1024)
            self._durum.setText(f"Indiriliyor: {mb_in:.1f} MB / {mb_top:.1f} MB (%{yuzde})")
        else:
            self._durum.setText(f"Indiriliyor: {mb_in:.1f} MB...")

    def _iptal_tiklandi(self) -> None:
        self._atla_btn.setEnabled(False)
        self._durum.setText("Iptal ediliyor...")
        self._thread.iptal_et()

    def _tamamlandi(self, ok: bool, mesaj: str) -> None:
        self.basarili = ok
        print(f"[MODEL-R2] {mesaj}", flush=True)
        self.accept()

    def closeEvent(self, event) -> None:
        if self._thread.isRunning():
            self._thread.iptal_et()
            self._thread.wait(1500)
        super().closeEvent(event)


def model_hazirla_gui(parent: Optional[object] = None) -> bool:
    """
    1. Repo icindeki mevcut model/kalibrasyon varsa Documents/BORAN altina kopyalar.
    2. Documents/BORAN/weights/best.pt zaten varsa hemen True doner.
    3. Yoksa ve R2 model URL tanimliysa ilerleme penceresiyle indirir.
    """
    yerel_verileri_goc_et()
    hedef = model_dosya_yolu()
    if hedef.is_file() and hedef.stat().st_size > 0:
        return True

    ayarlar = r2_ayarlarini_yukle()
    if not ayarlar.model_kaynagi_hazir:
        print(
            f"[MODEL-R2] {hedef} bulunamadi ve R2 API / model_url tanimli degil. "
            "~/Documents/BORAN/config/r2_config.json icine R2 API bilgilerini ekleyin.",
            flush=True,
        )
        return False

    dlg = ModelIndirmeDialog(hedef, ayarlar, parent=parent)
    dlg.exec()
    return dlg.basarili
