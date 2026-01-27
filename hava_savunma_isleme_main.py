import cv2
import numpy as np

def nothing(x):
    pass

# Kamera Başlat
cap = cv2.VideoCapture(0)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

# Ayar Penceresi Oluştur (Trackbars)
cv2.namedWindow("Ayarlar")
# Başlangıç değerlerini Kırmızı Balon için tahmini ayarladım
# Işık durumuna göre bunları elle değiştireceksin
cv2.createTrackbar("H-Alt", "Ayarlar", 0, 179, nothing)   # Hue (Renk Özü)
cv2.createTrackbar("H-Ust", "Ayarlar", 10, 179, nothing)
cv2.createTrackbar("S-Alt", "Ayarlar", 120, 255, nothing) # Saturation (Doygunluk)
cv2.createTrackbar("S-Ust", "Ayarlar", 255, 255, nothing)
cv2.createTrackbar("V-Alt", "Ayarlar", 70, 255, nothing)  # Value (Parlaklık)
cv2.createTrackbar("V-Ust", "Ayarlar", 255, 255, nothing)

print("Program basladi. 'Ayarlar' penceresinden balonu izole et!")

while True:
    ret, frame = cap.read()
    if not ret: break

    # 1. Görüntüyü HSV formatına çevir
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    # 2. Trackbar değerlerini anlık oku
    h_min = cv2.getTrackbarPos("H-Alt", "Ayarlar")
    h_max = cv2.getTrackbarPos("H-Ust", "Ayarlar")
    s_min = cv2.getTrackbarPos("S-Alt", "Ayarlar")
    s_max = cv2.getTrackbarPos("S-Ust", "Ayarlar")
    v_min = cv2.getTrackbarPos("V-Alt", "Ayarlar")
    v_max = cv2.getTrackbarPos("V-Ust", "Ayarlar")

    # 3. Maskeleme (Belirlenen renk aralığı dışındakileri sil)
    lower_color = np.array([h_min, s_min, v_min])
    upper_color = np.array([h_max, s_max, v_max])
    mask = cv2.inRange(hsv, lower_color, upper_color)

    # 4. Gürültü Temizleme (Morphological Operations)
    # Küçük beyaz noktaları siler, balonu daha bütün hale getirir
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.erode(mask, kernel, iterations=1)
    mask = cv2.dilate(mask, kernel, iterations=2)

    # 5. Kontur (Sınır) Bulma
    contours, _ = cv2.findContours(mask, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)

    # Eğer en az bir şekil bulduysa...
    if len(contours) > 0:
        # Ekrandaki en büyük alanı kaplayan şekli bul (Balon odur)
        c = max(contours, key=cv2.contourArea)
        
        # Alan çok küçükse (gürültü ise) dikkate alma
        if cv2.contourArea(c) > 500:
            # Sınırlayıcı kutu çiz
            x, y, w, h = cv2.boundingRect(c)
            cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 2)
            
            # Merkeze nişangah koy (Crosshair)
            center_x = int(x + w / 2)
            center_y = int(y + h / 2)
            cv2.circle(frame, (center_x, center_y), 5, (0, 0, 255), -1)
            
            # Koordinatları ekrana yaz (Drone'a gönderilecek veriler bunlar!)
            text = f"Hedef: {center_x}, {center_y}"
            cv2.putText(frame, text, (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

            # --- MÜHENDİSLİK KISMI: DRONE KİLİTLENME MANTIĞI ---
            # Ekranın tam ortası (320, 240) kabul edilir.
            # Eğer center_x > 340 ise -> Drone Sağa Dönmeli
            # Eğer center_x < 300 ise -> Drone Sola Dönmeli
            # Eğer center_y < 220 ise -> Drone Yükselmeli

    # Sonuçları göster
    # Maske penceresi: Sadece siyah beyaz görürsün (Ayarı buna göre yap)
    cv2.imshow("Maske (Siyah Beyaz)", mask) 
    cv2.imshow("Takip Ekrani", frame)

    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()