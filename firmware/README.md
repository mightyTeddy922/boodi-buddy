# 펌웨어 (Arduino Uno)

- Arduino IDE에서 `boodi/boodi.ino`를 열고 Uno를 골라 업로드한다.
- 라이브러리: DHT sensor library, Adafruit Unified Sensor. LCD·GPS는 직접 구현해 더 필요 없다.
- `./build.sh`: 업로드 없이 컴파일과 용량만 확인 (macOS, Arduino IDE 1.x/2.x의 AVR 보드 패키지 필요).
- 산책 기록은 60초마다, 지점을 방문할 때마다 EEPROM에 저장한다. USB를 꽂으면 Uno가 리셋되기 때문이다.
- 조이스틱 길게 누르기는 화면·LED만 끈다. MCU와 GPS는 계속 켜져 있어 배터리가 소모된다.
- 전원을 켠 뒤 10초간 Jetson 신호가 없으면 산책 모드로 들어간다.
