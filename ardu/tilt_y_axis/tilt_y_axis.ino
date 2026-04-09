/*
  ═══════════════════════════════════════════════════
  HAVA SAVUNMA — Y-EKSENİ (TILT) ARDUINO KODU
  ─────────────────────────────────────────────────
  PROTOKOL:
    Tilt : "T+002.3\n"  →  +2.3°
           "T-012.5\n"  → -12.5°
    Ateş : "F1\n"

  SORUN GİDERME — Bağlantı yokken motor dönüyordu:
    SEBEP  : ENABLE pini bağlı değildi (floating)
    ÇÖZÜM  : ENABLE pinini Arduino D9'a bağla

  BAĞLANTI:
    STEP   → D5
    DIR    → D6
    ENABLE → D9   ← YENİ
  ═══════════════════════════════════════════════════
*/

#include <Arduino.h>

// ── Pinler ──
const int STEP_PIN   = 3;
const int DIR_PIN    = 2;   // D2 — sürücü DIR pinine bağlı

// ── Yön Kalibrasyonu ──
// Motor ters yönde dönüyorsa bu sabiti true yap, arduinoyu yeniden yükle
const bool TERS_YON = false;

// ── Kalibrasyon ──
// ADIM_PER_DERECE: sürücü moduna göre ayarla
//   Full step (M0=M1=M2=0): 0.56
//   1/2  step             : 1.11
//   1/4  step             : 2.22   ← en yaygın DRV8825 varsayılanı
//   1/8  step             : 4.44
//   1/16 step             : 8.89
// Not: dişli/kayış varsa bu değeri oranla çarp (örn. 2:1 dişli → 2×)
const float ADIM_PER_DERECE = 2.22;  // başlangıç için 1/4 step dene, +90° sorununu çözerse doğru

// Tek komutta maksimum fiziksel hareket sınırı (sıçrama önleyici)
const float MAX_ADIM_DERECE = 8.0;

const float TILT_MIN = -30.0;
const float TILT_MAX =  30.0;

// ── Durum ──
float mevcutAci = 0.0;
String gelen = "";
unsigned long sonKomutZamani = 0;
const unsigned long MOTOR_KAPANMA_SURESI = 500; // ms

void setup() {
  Serial.begin(9600);
  pinMode(STEP_PIN,   OUTPUT);
  pinMode(DIR_PIN,    OUTPUT);

  Serial.println("Y-TILT HAZIR");
}

void adimAt(int adimSayisi, bool yukari) {
  digitalWrite(DIR_PIN, yukari ? HIGH : LOW);
  for (int i = 0; i < adimSayisi; i++) {
    digitalWrite(STEP_PIN, HIGH);
    delayMicroseconds(800);
    digitalWrite(STEP_PIN, LOW);
    delayMicroseconds(800);
  }
  sonKomutZamani = millis();
}

void hedefeGit(float hedefAci) {
  hedefAci = constrain(hedefAci, TILT_MIN, TILT_MAX);
  float fark = hedefAci - mevcutAci;
  if (abs(fark) < 0.3) return;  // Ölü bölge

  // Tek komutta maksimum hareket sınırı — ani sıçramayı önler
  if (fark >  MAX_ADIM_DERECE) fark =  MAX_ADIM_DERECE;
  if (fark < -MAX_ADIM_DERECE) fark = -MAX_ADIM_DERECE;

  int adim = (int)(abs(fark) * ADIM_PER_DERECE);
  bool yukari = (fark > 0);
  if (TERS_YON) yukari = !yukari;
  adimAt(adim, yukari);
  mevcutAci += fark;  // clamplanmış fark kadar güncelle
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      gelen.trim();
      if (gelen.startsWith("T")) {
        float aci = gelen.substring(1).toFloat();
        hedefeGit(aci);
      }
      else if (gelen == "F1") {
        Serial.println("ATES");
      }
      gelen = "";
    } else {
      gelen += c;
    }
  }

}
