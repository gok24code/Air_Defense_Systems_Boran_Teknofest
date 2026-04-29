#include <Arduino.h>

const int STEP_PIN = 3;
const int DIR_PIN  = 2;

const bool TERS_YON = false;
const bool USE_ENCODER = false; // Encoder eklenince okuEncoderAci() icini donanima gore doldur.

const float ADIM_PER_DERECE = 2.22;
const float TILT_MIN = -30.0;
const float TILT_MAX = 30.0;
const float OLU_BOLGE = 0.20;
const float DEFAULT_MAX_SPEED_DPS = 100.0;

float mevcutAci = 0.0;
float hedefAci = 0.0;
float hizLimitiDps = DEFAULT_MAX_SPEED_DPS;
int sonSeq = 0;

String gelen = "";
unsigned long sonStepUs = 0;
unsigned long sonTelemetriMs = 0;

float okuEncoderAci() {
  // Kapali cevrim icin encoder acisini derece olarak dondur.
  // Simdilik acik cevrim yedek: attigimiz step hesabina guvenir.
  return mevcutAci;
}

void yeniKomut(String komut) {
  komut.trim();
  if (komut == "F1") {
    Serial.println("ATES");
    return;
  }
  if (!komut.startsWith("T")) return;

  int c1 = komut.indexOf(',');
  int c2 = komut.indexOf(',', c1 + 1);
  if (c1 > 1 && c2 > c1) {
    sonSeq = komut.substring(1, c1).toInt();
    hedefAci = constrain(komut.substring(c1 + 1, c2).toFloat(), TILT_MIN, TILT_MAX);
    hizLimitiDps = max(5.0, komut.substring(c2 + 1).toFloat());
  } else {
    // Eski protokol yedegi: T-012.5
    hedefAci = constrain(komut.substring(1).toFloat(), TILT_MIN, TILT_MAX);
    hizLimitiDps = DEFAULT_MAX_SPEED_DPS;
  }
}

void seriOku() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      if (gelen.length() > 0) yeniKomut(gelen);
      gelen = "";
    } else {
      gelen += c;
    }
  }
}

void stepGuncelle() {
  if (USE_ENCODER) mevcutAci = okuEncoderAci();

  float hata = hedefAci - mevcutAci;
  if (abs(hata) < OLU_BOLGE) return;

  bool yukari = hata > 0;
  if (TERS_YON) yukari = !yukari;
  digitalWrite(DIR_PIN, yukari ? HIGH : LOW);

  float adimPerSaniye = max(1.0, hizLimitiDps * ADIM_PER_DERECE);
  unsigned long aralikUs = (unsigned long)(1000000.0 / adimPerSaniye);
  unsigned long simdi = micros();
  if (simdi - sonStepUs < aralikUs) return;
  sonStepUs = simdi;

  digitalWrite(STEP_PIN, HIGH);
  delayMicroseconds(3);
  digitalWrite(STEP_PIN, LOW);

  float delta = 1.0 / ADIM_PER_DERECE;
  mevcutAci += (hata > 0) ? delta : -delta;
  mevcutAci = constrain(mevcutAci, TILT_MIN, TILT_MAX);
}

void telemetriGonder() {
  unsigned long simdi = millis();
  if (simdi - sonTelemetriMs < 20) return;
  sonTelemetriMs = simdi;

  float aci = USE_ENCODER ? okuEncoderAci() : mevcutAci;
  float hata = hedefAci - aci;
  int moving = abs(hata) >= OLU_BOLGE ? 1 : 0;
  Serial.print("Y,");
  Serial.print(sonSeq);
  Serial.print(",");
  Serial.print(aci, 2);
  Serial.print(",");
  Serial.print(hata, 2);
  Serial.print(",");
  Serial.println(moving);
}

void setup() {
  Serial.begin(115200);
  pinMode(STEP_PIN, OUTPUT);
  pinMode(DIR_PIN, OUTPUT);
  Serial.println("Y-TILT HAZIR");
}

void loop() {
  seriOku();
  stepGuncelle();
  telemetriGonder();
}
