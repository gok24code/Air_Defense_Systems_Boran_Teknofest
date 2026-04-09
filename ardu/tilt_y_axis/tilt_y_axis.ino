/*
  ═══════════════════════════════════════════════════
  HAVA SAVUNMA — Y-EKSENİ (TILT) ARDUINO KODU
  ─────────────────────────────────────────────────
  PROTOKOL:
    Tilt : "T+002.3\n"  →  +2.3°
           "T-012.5\n"  → -12.5°
    Ateş : "F1\n"

  İşaretli format (+/-) sayesinde negatif açılar
  sorunsuz ayrıştırılır.
  ═══════════════════════════════════════════════════
*/

#include <Arduino.h>

const int STEP_PIN = 5;
const int DIR_PIN  = 6;

const float ADIM_PER_DERECE = 3.2;
const float TILT_MIN = -30.0;
const float TILT_MAX =  30.0;

float mevcutAci = 0.0;
String gelen = "";

void setup() {
  Serial.begin(9600);
  pinMode(STEP_PIN, OUTPUT);
  pinMode(DIR_PIN,  OUTPUT);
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
}

void hedefeGit(float hedefAci) {
  hedefAci = constrain(hedefAci, TILT_MIN, TILT_MAX);
  float fark = hedefAci - mevcutAci;
  if (abs(fark) < 0.2) return;

  int adim = (int)(abs(fark) * ADIM_PER_DERECE);
  bool yukari = (fark > 0);
  adimAt(adim, yukari);
  mevcutAci = hedefAci;
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      gelen.trim();
      if (gelen.startsWith("T")) {
        // "T+002.3" veya "T-012.5" → işaretli float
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
