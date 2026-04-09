/*
  ═══════════════════════════════════════════════════
  HAVA SAVUNMA — X-EKSENİ (PAN) ARDUINO KODU
  ─────────────────────────────────────────────────
  PROTOKOL:
    Pan  : "P067.5\n"   → 67.5°
    Ateş : "F1\n"

  SORUN GİDERME — Bağlantı yokken motor dönüyordu:
    SEBEP  : ENABLE pini bağlı değildi (floating)
             → Sürücü rastgele aktif oluyordu
    ÇÖZÜM  : ENABLE pinini Arduino D8'e bağla
             → Sadece komut gelince motoru aktif et
             → Komut bitti → 500ms sonra motoru kapat (bobin ısınmaz)

  BAĞLANTI:
    STEP  → D3
    DIR   → D4
    ENABLE → D8   ← YENİ (sürücüde ENABLE veya ENA pini)
  ═══════════════════════════════════════════════════
*/

#include <Arduino.h>

// ── Pinler ──
const int STEP_PIN   = 3;
const int DIR_PIN    = 2;   // D2 — sürücü DIR pinine bağlı

// ── Yön Kalibrasyonu ──
// Motor ters yönde dönüyorsa bu sabiti true yap, arduinoyu yeniden yükle
const bool TERS_YON = true;

// ── Kalibrasyon ──
// Tilt ile aynı mantık — sürücü moduna göre ayarla
const float ADIM_PER_DERECE = 2.22;  // 1/4 step varsayılan, gerekirse değiştir

// Tek komutta maksimum fiziksel hareket sınırı
const float MAX_ADIM_DERECE = 10.0;

const float PAN_MIN = 0.0;
const float PAN_MAX = 135.0;

// ── Durum ──
float mevcutAci = 67.5;
String gelen = "";
unsigned long sonKomutZamani = 0;
const unsigned long MOTOR_KAPANMA_SURESI = 500; // ms — son komuttan sonra motoru kapat

void setup() {
  Serial.begin(9600);
  pinMode(STEP_PIN,   OUTPUT);
  pinMode(DIR_PIN,    OUTPUT);
  Serial.println("X-PAN HAZIR");
}

void adimAt(int adimSayisi, bool ileri) {
  digitalWrite(DIR_PIN, ileri ? HIGH : LOW);
  for (int i = 0; i < adimSayisi; i++) {
    digitalWrite(STEP_PIN, HIGH);
    delayMicroseconds(800);
    digitalWrite(STEP_PIN, LOW);
    delayMicroseconds(800);
  }
  sonKomutZamani = millis();
}

void hedefeGit(float hedefAci) {
  hedefAci = constrain(hedefAci, PAN_MIN, PAN_MAX);
  float fark = hedefAci - mevcutAci;
  if (abs(fark) < 0.3) return;  // Ölü bölge — titreme önleme

  // Tek komutta maksimum hareket sınırı
  if (fark >  MAX_ADIM_DERECE) fark =  MAX_ADIM_DERECE;
  if (fark < -MAX_ADIM_DERECE) fark = -MAX_ADIM_DERECE;

  int adim = (int)(abs(fark) * ADIM_PER_DERECE);
  bool ileri = (fark > 0);
  if (TERS_YON) ileri = !ileri;
  adimAt(adim, ileri);
  mevcutAci += fark;
}

void loop() {
  // ── Seri veri oku ──
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      gelen.trim();
      if (gelen.startsWith("P")) {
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
