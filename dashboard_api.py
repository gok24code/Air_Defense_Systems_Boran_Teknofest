"""
BORAN C2 Dashboard API
Flask tabanlı REST API — PyQt6 uygulamasıyla dashboard'ı bağlar
"""

from flask import Flask, jsonify, request, send_file
from flask_cors import CORS
import threading
import time
import json
import os
from pathlib import Path

app = Flask(__name__)
CORS(app)

# Dashboard HTML dosyasının yolu
DASHBOARD_PATH = Path(__file__).parent / 'dashboard.html'

# Global durum (PyQt6 uygulamasından güncellenir)
SYSTEM_STATE = {
    'system_status': 'HAZIR ✓',
    'camera_name': 'KAM-0',
    'fps': 0,
    'mode': 'manual',
    'servo_pan': 0.0,
    'servo_tilt': 0.0,
    'target_count': 0,
    'destroyed_count': 0,
    'target': None,  # {x, y, w, h, area, conf, red_pct, sat}
}

CALIBRATION_FILE = 'kalibrasyon.json'


def load_calibration():
    """Kalibrasyon dosyasını yükle."""
    if os.path.exists(CALIBRATION_FILE):
        with open(CALIBRATION_FILE, 'r') as f:
            return json.load(f)
    return {
        'servo_pan_min': 0.0,
        'servo_pan_max': 135.0,
        'servo_tilt_min': -30.0,
        'servo_tilt_max': 30.0,
    }


def save_calibration(data):
    """Kalibrasyon dosyasını kaydet."""
    with open(CALIBRATION_FILE, 'w') as f:
        json.dump(data, f, indent=2)


# ── API ENDPOINTS ──

@app.route('/api/status', methods=['GET'])
def get_status():
    """Sistem durumunu döndür."""
    return jsonify(SYSTEM_STATE)


@app.route('/api/fire', methods=['POST'])
def fire():
    """Ateş komutu."""
    print("[API] ATEŞ KOMUTU ALINDI")
    return jsonify({'status': 'ok'})


@app.route('/api/reset', methods=['POST'])
def reset():
    """Sistem sıfırla."""
    SYSTEM_STATE['destroyed_count'] = 0
    SYSTEM_STATE['target'] = None
    print("[API] SİSTEM SIFIRLA")
    return jsonify({'status': 'ok'})


@app.route('/api/calibration/save', methods=['POST'])
def save_cal():
    """Kalibrasyon verilerini kaydet."""
    data = request.get_json()
    save_calibration(data)
    print(f"[API] Kalibrasyon kaydedildi: {data}")
    return jsonify({'status': 'ok'})


@app.route('/api/calibration/load', methods=['GET'])
def load_cal():
    """Kalibrasyon verilerini yükle."""
    cal = load_calibration()
    print(f"[API] Kalibrasyon yüklendi")
    return jsonify(cal)


@app.route('/api/pid/save', methods=['POST'])
def save_pid():
    """PID parametrelerini kaydet."""
    data = request.get_json()
    print(f"[API] PID kaydedildi: Kp={data['kp']}, Ki={data['ki']}, Kd={data['kd']}")
    return jsonify({'status': 'ok'})


@app.route('/api/detection-mode', methods=['POST'])
def set_detection_mode():
    """Algılama modunu değiştir."""
    data = request.get_json()
    mode = data.get('mode', 'hybrid')
    SYSTEM_STATE['mode'] = mode
    print(f"[API] Algılama modu: {mode}")
    return jsonify({'status': 'ok'})


@app.route('/api/serial/connect', methods=['POST'])
def connect_serial():
    """Seri port bağlantısı."""
    print("[API] Seri port bağlantısı deneniyor...")
    return jsonify({'status': 'ok'})


# ── UTILITY FUNCTIONS ──

def update_system_state_from_app(app_state):
    """PyQt6 uygulamasından gelen durum verilerini güncelle."""
    global SYSTEM_STATE
    if isinstance(app_state, dict):
        SYSTEM_STATE.update(app_state)


# ── DASHBOARD ROUTE ──

@app.route('/dashboard.html', methods=['GET'])
def serve_dashboard():
    """Dashboard HTML'ini sun."""
    if DASHBOARD_PATH.exists():
        return send_file(str(DASHBOARD_PATH), mimetype='text/html')
    return jsonify({'error': 'Dashboard bulunamadı'}), 404


@app.route('/', methods=['GET'])
def root():
    """Root path'e yönlendir."""
    if DASHBOARD_PATH.exists():
        return send_file(str(DASHBOARD_PATH), mimetype='text/html')
    return jsonify({
        'message': 'BORAN C2 Dashboard API',
        'dashboard': '/dashboard.html',
        'api': '/api/status'
    })


if __name__ == '__main__':
    print("[FLASK] Dashboard API başlatılıyor...")
    app.run(host='localhost', port=5000, debug=False, threaded=True)
