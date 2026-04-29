#include <Arduino.h>

const int STEP_PIN = 3;
const int DIR_PIN  = 2;

const bool TERS_YON = true;
const bool USE_ENCODER = false; // Encoder eklenince okuEncoderAci() icini donanima gore doldur.

const float ADIM_PER_DERECE = 2.22;
const float PAN_MIN = 0.0;
const float PAN_MAX = 135.0;
const float OLU_BOLGE = 0.20;
const float DEFAULT_MAX_SPEED_DPS = 120.0;

float mevcutAci = 67.5;
float hedefAci = 67.5;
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
  if (!komut.startsWith("P")) return;

  int c1 = komut.indexOf(',');
  int c2 = komut.indexOf(',', c1 + 1);
  if (c1 > 1 && c2 > c1) {
    sonSeq = komut.substring(1, c1).toInt();
    hedefAci = constrain(komut.substring(c1 + 1, c2).toFloat(), PAN_MIN, PAN_MAX);
    hizLimitiDps = max(5.0, komut.substring(c2 + 1).toFloat());
  } else {
    // Eski protokol yedegi: P067.5
    hedefAci = constrain(komut.substring(1).toFloat(), PAN_MIN, PAN_MAX);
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

  bool ileri = hata > 0;
  if (TERS_YON) ileri = !ileri;
  digitalWrite(DIR_PIN, ileri ? HIGH : LOW);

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
  mevcutAci = constrain(mevcutAci, PAN_MIN, PAN_MAX);
}

void telemetriGonder() {
  unsigned long simdi = millis();
  if (simdi - sonTelemetriMs < 20) return;
  sonTelemetriMs = simdi;

  float aci = USE_ENCODER ? okuEncoderAci() : mevcutAci;
  float hata = hedefAci - aci;
  int moving = abs(hata) >= OLU_BOLGE ? 1 : 0;
  Serial.print("X,");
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
  Serial.println("X-PAN HAZIR");
}

void loop() {
  seriOku();
  stepGuncelle();
  telemetriGonder();
}
