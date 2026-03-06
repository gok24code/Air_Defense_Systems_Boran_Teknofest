#!/usr/bin/env python3
"""
BORAN Hava Savunma Sistemi — Ana Başlatıcı
PyQt6 GUI + Flask Dashboard API'yi birlikte başlatır
"""

import sys
import threading
import time
import os
from pathlib import Path

# Mevcut dizini Python path'e ekle
sys.path.insert(0, str(Path(__file__).parent))

# Dashboard API
from dashboard_api import app as dashboard_app

# PyQt6 GUI (import'u gecikmeli yapacağız)


def run_flask():
    """Flask sunucusunu ayrı thread'de çalıştır."""
    try:
        print("[FLASK] Dashboard API başlatılıyor (http://localhost:5000)...")
        print("[FLASK] Dashboard: http://localhost:5000/")
        dashboard_app.run(host='localhost', port=5000, debug=False, use_reloader=False, threaded=True)
    except Exception as e:
        print(f"[FLASK HATA] {e}")
        import traceback
        traceback.print_exc()


def main():
    """Ana başlatıcı."""
    print("=" * 60)
    print("BORAN — Hava Savunma Sistemi Komuta Kontrol")
    print("=" * 60)
    
    # Flask'i arka planda başlat
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()
    
    # Flask başlanması için bekle
    time.sleep(3)
    
    # PyQt6 GUI'yi başlat
    try:
        from PyQt6.QtWidgets import QApplication
        from waybetter_uı_air_defence_teknofest import AnaEkran
        
        print("[GUI] PyQt6 arayüzü başlatılıyor...")
        uygulama = QApplication(sys.argv)
        uygulama.setStyle("Fusion")
        pencere = AnaEkran()
        pencere.showFullScreen()
        
        print("[SİSTEM] BORAN sistemi çalışıyor!")
        print("[DASHBOARD] Dashboard'a erişmek için: http://localhost:5000")
        sys.exit(uygulama.exec())
    except Exception as e:
        print(f"[GUI HATA] {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
