#include <Arduino.h>

// ── Pinler ──
const int STEP_PIN   = 3;
const int DIR_PIN    = 2;   // D2 — sürücü DIR pinine bağlı

// ── Yön Kalibrasyonu ──
const bool TERS_YON = true;

// ── Kalibrasyon ──
const float ADIM_PER_DERECE = 2.22;  // 1/4 step varsayılan

// Tek komutta maksimum fiziksel hareket sınırı (sıçrama önleyici)
const float MAX_ADIM_DERECE = 10.0;

const float PAN_MIN = 0.0;
const float PAN_MAX = 135.0;

// ── Ölü Bölge ──
// Bu açı farkının altındaki hareketler yoksayılır → titreme önlenir
const float OLU_BOLGE = 0.4;  // derece

// ── Dinamik Hız Eşikleri ──
// Adım sayısı büyükse (uzakta) → hızlı; küçükse (yakında) → yavaş
// Yakınlık tabanlı yavaşlama: hedefe yaklaştıkça motor yavaşlar
const int   HIZ_ESIK_HIZLI   = 18;   // bu adımın üstü → hızlı mod
const int   HIZ_ESIK_ORTA    = 7;    // bu adımın üstü → orta mod
const unsigned int GECIKME_HIZLI = 380;  // µs/yarı-adım (uzak hedef)
const unsigned int GECIKME_ORTA  = 700;  // µs/yarı-adım
const unsigned int GECIKME_YAVAS = 1100; // µs/yarı-adım (yakın hedef, hassas)

// ── Durum ──
float mevcutAci = 67.5;
String gelen    = "";

void setup() {
  Serial.begin(115200);
  pinMode(STEP_PIN, OUTPUT);
  pinMode(DIR_PIN,  OUTPUT);
  Serial.println("X-PAN HAZIR");
}

void adimAt(int adimSayisi, bool ileri) {
  if (adimSayisi <= 0) return;
  digitalWrite(DIR_PIN, ileri ? HIGH : LOW);

  // Yakınlık tabanlı hız: az adım = yavaş = hedef yakın
  unsigned int gecikme;
  if      (adimSayisi >= HIZ_ESIK_HIZLI) gecikme = GECIKME_HIZLI;
  else if (adimSayisi >= HIZ_ESIK_ORTA)  gecikme = GECIKME_ORTA;
  else                                    gecikme = GECIKME_YAVAS;

  for (int i = 0; i < adimSayisi; i++) {
    digitalWrite(STEP_PIN, HIGH);
    delayMicroseconds(gecikme);
    digitalWrite(STEP_PIN, LOW);
    delayMicroseconds(gecikme);
  }
}

void hedefeGit(float hedefAci) {
  hedefAci = constrain(hedefAci, PAN_MIN, PAN_MAX);
  float fark = hedefAci - mevcutAci;

  // Ölü bölge: küçük salınımları yoksay
  if (abs(fark) < OLU_BOLGE) return;

  // Tek komutta maksimum hareket sınırı (sıçrama önleyici)
  if      (fark >  MAX_ADIM_DERECE) fark =  MAX_ADIM_DERECE;
  else if (fark < -MAX_ADIM_DERECE) fark = -MAX_ADIM_DERECE;

  int adim = (int)(abs(fark) * ADIM_PER_DERECE);
  bool ileri = (fark > 0);
  if (TERS_YON) ileri = !ileri;

  adimAt(adim, ileri);
  mevcutAci += fark;
}

void loop() {
  // ── Last Command Priority ──
  // Buffer'daki TÜM komutları oku; yalnızca EN SON tam komutu işle.
  // Python 50 Hz gönderim + motor bloklama süresinde biriken eski
  // komutlar otomatik çöpe gider → "PID hunting" ortadan kalkar.
  String sonKomut = "";

  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      gelen.trim();
      if (gelen.length() > 0) sonKomut = gelen;  // her '\n'de güncelle
      gelen = "";
    } else {
      gelen += c;
    }
  }

  // Yalnızca en güncel komutu çalıştır
  if (sonKomut.length() > 0) {
    if (sonKomut.startsWith("P")) {
      float aci = sonKomut.substring(1).toFloat();
      hedefeGit(aci);
    } else if (sonKomut == "F1") {
      Serial.println("ATES");
    }
  }
}
