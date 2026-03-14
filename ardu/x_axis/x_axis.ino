const int stepPin = 3;
const int dirPin = 2;

// Motorun o an bulunduğu adımı (0'a göre konumunu) tutar
long suankiAdim = 0; 

// Sen belirttin: 180 derece 100 step ise, 360 derece 200 step'tir.
const int tamTurAdim = 200; 

char searchKey[] = "x-";

void setup() {
  pinMode(stepPin, OUTPUT);
  pinMode(dirPin, OUTPUT);
  Serial.begin(9600);
}

void loop() {
  if (Serial.available() > 0) {
    // "x-" verisini bulana kadar bekle
    if (Serial.find(searchKey)) {
      
      // Gelen yeni dereceyi oku (Örn: p-180 veya p-90)
      float hedefDerece = Serial.parseFloat();
      
      // Dereceyi adım karşılığına çeviriyoruz
      // 180 derece gelirse: (180 / 360) * 200 = 100 step olur.
      long hedefAdim = (hedefDerece / 360.0) * tamTurAdim;
      
      // Mutlak farkı hesapla (Neredeyim? - Nereye gideceğim?)
      long fark = hedefAdim - suankiAdim;
       
      if (fark != 0) {
        // Fark pozitifse ileri, negatifse geri yöne ayarla
        if (fark > 0) {
          digitalWrite(dirPin, HIGH); 
        } else {
          digitalWrite(dirPin, LOW);
          fark = abs(fark); // Adım sayısı her zaman pozitif olmalı
        }

        // Sadece aradaki fark (mutlak mesafe) kadar step at
        for (long i = 0; i < fark; i++) {
          digitalWrite(stepPin, HIGH);
          delayMicroseconds(2000); // Hızı buradan ayarlayabilirsin
          digitalWrite(stepPin, LOW);
          delayMicroseconds(2000);
        }

        // Hedefe ulaşıldı, yeni konumu hafızaya al
        suankiAdim = hedefAdim;
        
        Serial.print("Su anki konum (derece): ");
        Serial.println(hedefDerece);
      }
    }
  }
}
