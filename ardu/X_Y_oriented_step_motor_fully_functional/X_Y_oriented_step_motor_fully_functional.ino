#include <AccelStepper.h>

// 1. Motor (X Ekseni)
#define X_IN1 8
#define X_IN2 9
#define X_IN3 10
#define X_IN4 11

// 2. Motor (Y Ekseni)
#define Y_IN1 4
#define Y_IN2 5
#define Y_IN3 6
#define Y_IN4 7

//not limit switch homing için design değiştirilecek
// Limit Switch Pinleri (GND'ye basınca LOW olur)
#define LIMIT_PIN_X 2 
#define LIMIT_PIN_Y 3

#define LASER 13

// ================= YAZILIMSAL LIMITLER (SOFT LIMITS) =================
const float MIN_ANGLE_X = 0.0;
const float MAX_ANGLE_X = 90.0;

const float MIN_ANGLE_Y = 0.0;
const float MAX_ANGLE_Y = 180.0;  // Dikey eksen için güvenli aralık
// ====================================================================

AccelStepper stepperX(AccelStepper::HALF4WIRE, X_IN1, X_IN3, X_IN2, X_IN4);
AccelStepper stepperY(AccelStepper::HALF4WIRE, Y_IN1, Y_IN3, Y_IN2, Y_IN4);

// HALF4WIRE modunda 28BYJ-48 tam tur = 4096 adım
const float STEPS_PER_DEGREE = 4096.0 / 360.0;

const float MAX_SPEED_NORMAL = 4000.0;
const float ACCEL_NORMAL     = 2000.0;

long degToSteps(float deg) {
  return round(deg * STEPS_PER_DEGREE);
}


// Timeout korumalı ve GERÇEKTEN DÖNEN Homing Fonksiyonu
void autoHome(float targetAngleX = 90.0, float targetAngleY = 90.0) {
  Serial.println("[HOME] Baslatiliyor: Switch aranıyor...");

  // Homing için uygun hız ve ivme ayarla
  stepperX.setMaxSpeed(800.0);
  stepperX.setAcceleration(2000.0);
  stepperY.setMaxSpeed(800.0);
  stepperY.setAcceleration(2000.0);

  // Motorlara switch yönünde çok uzak bir hedef ver (Örn: -10000 adım)
  // Not: Eğer motorlar switch'in tersi yönüne dönüyorsa işaretleri pozitif (+10000) yapabilirsin.
  stepperX.moveTo(-10000);
  stepperY.moveTo(-10000);

  bool xHomed = false;
  bool yHomed = false;

  unsigned long startTime = millis();
  const unsigned long HOMING_TIMEOUT = 10000; // 10 saniye timeout

  // Switch basılana veya süre bitene kadar motorları fiziksel olarak döndür
  while ((!xHomed || !yHomed) && (millis() - startTime < HOMING_TIMEOUT)) {
    
    // X motoru henüz switch bulmadıysa
    if (!xHomed) {
      if (digitalRead(LIMIT_PIN_X) == LOW) { // Switch'e basıldıysa
        stepperX.setCurrentPosition(0);       // O anki yeri 0 yap
        stepperX.moveTo(0);                  // Hedefi sıfırla (dur)
        xHomed = true;
        Serial.println("[HOME] X switch bulundu -> 0 yapildi.");
      } else {
        stepperX.run(); // Fiziksel adımı at
      }
    }

    // Y motoru henüz switch bulmadıysa
    if (!yHomed) {
      if (digitalRead(LIMIT_PIN_Y) == LOW) { // Switch'e basıldıysa
        stepperY.setCurrentPosition(0);       // O anki yeri 0 yap
        stepperY.moveTo(0);                  // Hedefi sıfırla (dur)
        yHomed = true;
        Serial.println("[HOME] Y switch bulundu -> 0 yapildi.");
      } else {
        stepperY.run(); // Fiziksel adımı at
      }
    }
  }

  // Switch bulunamadıysa (henüz takılmadıysa veya timeout olduysa) durdur ve mevcut yeri 0 say
  if (!xHomed) {
    stepperX.setCurrentPosition(0);
    stepperX.moveTo(0);
  }
  if (!yHomed) {
    stepperY.setCurrentPosition(0);
    stepperY.moveTo(0);
  }

  // Normal çalışma için tepe hızları geri yükle
  stepperX.setMaxSpeed(MAX_SPEED_NORMAL);
  stepperX.setAcceleration(ACCEL_NORMAL);
  stepperY.setMaxSpeed(MAX_SPEED_NORMAL);
  stepperY.setAcceleration(ACCEL_NORMAL);

  // Belirlenen merkez açıya git (Örn: 90, 90)
  targetAngleX = constrain(targetAngleX, MIN_ANGLE_X, MAX_ANGLE_X);
  targetAngleY = constrain(targetAngleY, MIN_ANGLE_Y, MAX_ANGLE_Y);

  Serial.print("[HOME] Merkeze gidiliyor: ");
  Serial.print(targetAngleX);
  Serial.print(", ");
  Serial.println(targetAngleY);

  stepperX.moveTo(degToSteps(targetAngleX));
  stepperY.moveTo(degToSteps(targetAngleY));

  while (stepperX.distanceToGo() != 0 || stepperY.distanceToGo() != 0) {
    stepperX.run();
    stepperY.run();
  }

  Serial.println("[HOME] Sistem tamamlandi ve calismaya hazir!");
}

void setup() {
  Serial.begin(115200);
  // Varsayılan 1000ms yerine kısa timeout: bozuk/yarım paket gelirse
  // readStringUntil() motor döngüsünü uzun süre kilitlemesin.
  Serial.setTimeout(50);

  pinMode(LASER, OUTPUT);
  digitalWrite(LASER, LOW);

  pinMode(LIMIT_PIN_X, INPUT_PULLUP);
  pinMode(LIMIT_PIN_Y, INPUT_PULLUP);

  // Başlangıç açısı olarak X=90, Y=45 hedefle
  //autoHome(90.0, 90.0);

//Limit Switch Eklendiğinde Silinecek -- olduğu posizyonu sıfır kabul ediyor
  stepperX.setCurrentPosition(0);
  stepperX.moveTo(0);
  stepperY.setCurrentPosition(0);
  stepperY.moveTo(0);
  // Normal çalışma için tepe hızları geri yükle
  stepperX.setMaxSpeed(MAX_SPEED_NORMAL);
  stepperX.setAcceleration(ACCEL_NORMAL);
  stepperY.setMaxSpeed(MAX_SPEED_NORMAL);
  stepperY.setAcceleration(ACCEL_NORMAL);

  Serial.println("--- 2-Eksen Kontrolcu Devrede ---");
}

void loop() {
  if (Serial.available() > 0) {
    String input = Serial.readStringUntil('\n');
    input.trim();

    if (input.equalsIgnoreCase("F1")) {
      digitalWrite(LASER, HIGH);
      return;
    }
    digitalWrite(LASER, LOW);

    if (input.equalsIgnoreCase("HOME")) {
      autoHome(90.0, 90.0);
      return;
    }

    int commaIndex = input.indexOf(',');
    if (commaIndex > 0) {
      float rawX = input.substring(0, commaIndex).toFloat();
      float rawY = input.substring(commaIndex + 1).toFloat();

      // SOFT LIMIT UYGULAMASI (Açıları izin verilen aralığa kırp)
      float safeX = constrain(rawX, MIN_ANGLE_X, MAX_ANGLE_X);
      float safeY = constrain(rawY, MIN_ANGLE_Y, MAX_ANGLE_Y);

      if (rawX != safeX || rawY != safeY) {
        Serial.print("[LIMIT ASIMI] Istenen: ");
        Serial.print(rawX); Serial.print(","); Serial.print(rawY);
        Serial.print(" -> Sinirlanan: ");
        Serial.print(safeX); Serial.print(","); Serial.println(safeY);
      }

      stepperX.moveTo(degToSteps(safeX));
      stepperY.moveTo(degToSteps(safeY));

      // DEBUG: Y ekseni takip icin - hangi hedefe gidildigini ve mevcut
      // step pozisyonunu goster (gerekince silinebilir)
      Serial.print("[Y-ARDUINO] hedefAci=");
      Serial.print(safeY);
      Serial.print(" hedefAdim=");
      Serial.print(degToSteps(safeY));
      Serial.print(" suankiAdim=");
      Serial.println(stepperY.currentPosition());
    }
  }

  stepperX.run();
  stepperY.run();
}