#include <Arduino.h>

// ── Pinler ──
const int STEP_PIN   = 3;
const int DIR_PIN    = 2;   // D2 — sürücü DIR pinine bağlı

// ── Yön Kalibrasyonu ──
const bool TERS_YON = false;

// ── Kalibrasyon ──
// ADIM_PER_DERECE: sürücü moduna göre ayarla
//   Full step (M0=M1=M2=0): 0.56
//   1/2  step             : 1.11
//   1/4  step             : 2.22   ← en yaygın DRV8825 varsayılanı
//   1/8  step             : 4.44
//   1/16 step             : 8.89
const float ADIM_PER_DERECE = 2.22;

// Tek komutta maksimum fiziksel hareket sınırı (sıçrama önleyici)
const float MAX_ADIM_DERECE = 8.0;

const float TILT_MIN = -30.0;
const float TILT_MAX =  30.0;

// ── Ölü Bölge ──
const float OLU_BOLGE = 0.4;  // derece

// ── Dinamik Hız Eşikleri ──
// Yakınlık tabanlı yavaşlama: hedefe yaklaştıkça motor yavaşlar
const int   HIZ_ESIK_HIZLI   = 15;
const int   HIZ_ESIK_ORTA    = 6;
const unsigned int GECIKME_HIZLI = 380;  // µs/yarı-adım (uzak hedef)
const unsigned int GECIKME_ORTA  = 700;  // µs/yarı-adım
const unsigned int GECIKME_YAVAS = 1100; // µs/yarı-adım (yakın hedef, hassas)

// ── Durum ──
float mevcutAci = 0.0;
String gelen    = "";

void setup() {
  Serial.begin(115200);
  pinMode(STEP_PIN, OUTPUT);
  pinMode(DIR_PIN,  OUTPUT);
  Serial.println("Y-TILT HAZIR");
}

void adimAt(int adimSayisi, bool yukari) {
  if (adimSayisi <= 0) return;
  digitalWrite(DIR_PIN, yukari ? HIGH : LOW);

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
  hedefAci = constrain(hedefAci, TILT_MIN, TILT_MAX);
  float fark = hedefAci - mevcutAci;

  // Ölü bölge: küçük salınımları yoksay
  if (abs(fark) < OLU_BOLGE) return;

  // Tek komutta maksimum hareket sınırı
  if      (fark >  MAX_ADIM_DERECE) fark =  MAX_ADIM_DERECE;
  else if (fark < -MAX_ADIM_DERECE) fark = -MAX_ADIM_DERECE;

  int adim = (int)(abs(fark) * ADIM_PER_DERECE);
  bool yukari = (fark > 0);
  if (TERS_YON) yukari = !yukari;

  adimAt(adim, yukari);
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
      if (gelen.length() > 0) sonKomut = gelen;
      gelen = "";
    } else {
      gelen += c;
    }
  }

  // Yalnızca en güncel komutu çalıştır
  if (sonKomut.length() > 0) {
    if (sonKomut.startsWith("T")) {
      float aci = sonKomut.substring(1).toFloat();
      hedefeGit(aci);
    } else if (sonKomut == "F1") {
      Serial.println("ATES");
    }
  }
}
