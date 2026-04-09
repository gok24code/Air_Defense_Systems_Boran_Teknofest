/*
  ═══════════════════════════════════════════════════
  HAVA SAVUNMA — X-EKSENİ (PAN) ARDUINO KODU
  ─────────────────────────────────────────────────
  PROTOKOL (Python tarafından gönderilen format):
    Pan  : "P067.5\n"   → 67.5°
    Ateş : "F1\n"

  NEDEN ESKİ KOD ÇALIŞMIYORDU?
    Eski Python: "x-67.5\n"
    Sorun 1: 'x' harfi ile '-' arasında ayrım yok
             → negatif tilt'te "y--12.5" oluyordu (çift tire!)
    Sorun 2: atof("x-67.5") → 0 döner (geçersiz format)
    Çözüm  : "P<değer>" formatı — 'P' sabit, sonrası atof ile direkt parse

  BAĞLANTI:
    Step Motor → STEP pini = 3, DIR pini = 4
  ═══════════════════════════════════════════════════
*/

#include <Arduino.h>

// ── Adım Motor Pinleri ──
const int STEP_PIN = 3;
const int DIR_PIN  = 4;

// ── Mekanik Kalibrasyon ──
const float ADIM_PER_DERECE = 3.2;  // Sisteme göre ayarlayın: (200 adım/tur × mikro-adım) / (dişli oranı × 360°)
const float PAN_MIN = 0.0;
const float PAN_MAX = 135.0;

float mevcutAci = 67.5;  // Başlangıç: merkez

String gelen = "";

void setup() {
  Serial.begin(9600);
  pinMode(STEP_PIN, OUTPUT);
  pinMode(DIR_PIN,  OUTPUT);
  Serial.println("X-PAN HAZIR");
}

void adimAt(int adimSayisi, bool ileri) {
  digitalWrite(DIR_PIN, ileri ? HIGH : LOW);
  for (int i = 0; i < adimSayisi; i++) {
    digitalWrite(STEP_PIN, HIGH);
    delayMicroseconds(800);  // Hız ayarı: küçük = hızlı (min ~200µs)
    digitalWrite(STEP_PIN, LOW);
    delayMicroseconds(800);
  }
}

void hedefeGit(float hedefAci) {
  hedefAci = constrain(hedefAci, PAN_MIN, PAN_MAX);
  float fark = hedefAci - mevcutAci;
  if (abs(fark) < 0.2) return;  // Ölü bölge — çok ufak hareketi atla

  int adim = (int)(abs(fark) * ADIM_PER_DERECE);
  bool ileri = (fark > 0);
  adimAt(adim, ileri);
  mevcutAci = hedefAci;
}

void loop() {
  // Seri veri oku
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      gelen.trim();
      if (gelen.startsWith("P")) {
        // "P067.5" → 67.5
        float aci = gelen.substring(1).toFloat();
        hedefeGit(aci);
      }
      else if (gelen == "F1") {
        // Ateş komutu — sisteme göre buraya ateş tetikleyici ekleyin
        Serial.println("ATES");
      }
      gelen = "";
    } else {
      gelen += c;
    }
  }
}
