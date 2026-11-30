// 부디버디 게임기 펌웨어 (Arduino Uno)
// 집: Jetson과 USB로 연결, 명령을 받아 표시. 산책: 10초간 Jetson 신호가 없으면 GPS 기록.
#include <DHT.h>
#include <EEPROM.h>
#include <SoftwareSerial.h>
#include "lcd.h"
#include "pins.h"
#include "proto.h"

#define LINK_TIMEOUT 10000UL
#define SENSOR_MS 2000UL
#define SAVE_MS 60000UL
#define PLACES 8
#define PLACE_RADIUS 20.0f
#define WALK_KNOTS 0.8f  // 약 1.5km/h 이상이면 걷는 중
#define MAGIC 0xB0D1

struct Saved {
  uint16_t magic, walkId;
  uint32_t seconds;
  uint8_t mask, placeSet;
  int32_t lat[PLACES], lon[PLACES];
};

DHT dht(PIN_DHT, DHT11);
SoftwareSerial gps(PIN_GPS_RX, -1);
Saved sv;
char rx[64], gl[84];
uint8_t rxN, glN, lastSeq, species, emotion;
bool walking, fixed, dirty, offMode;
uint32_t lastPing, lastSensor, lastSave, lastFix, walkDraw;
volatile bool shaken;

void onShake() { shaken = true; }

// ---- 화면 ----
const uint16_t BODY[3] PROGMEM = {C_NAVY, C_RED, C_GREEN};
enum { NEUTRAL, HAPPY, SAD, ANGRY, SLEEPY, SLEEPING, EAT, REFUSE, CONFUSED };  // Jetson EMOTIONS 순서

void drawFace() {
  uint16_t body = pgm_read_word(&BODY[species % 3]);
  lcdRect(0, 0, 128, 100, C_WHITE);
  lcdRect(24, 16, 80, 76, body);
  lcdRect(34, 28, 60, 48, C_WHITE);
  if (species == 1) { lcdRect(26, 4, 18, 14, body); lcdRect(84, 4, 18, 14, body); }
  if (species == 2) { lcdRect(30, 6, 16, 12, body); lcdRect(82, 6, 16, 12, body); }
  uint8_t eyeH = emotion == SLEEPING ? 2 : emotion == SLEEPY ? 4 : 10;
  lcdRect(46, 48 - eyeH / 2, 7, eyeH, C_BLACK);
  lcdRect(75, 48 - eyeH / 2, 7, emotion == CONFUSED ? 4 : eyeH, C_BLACK);
  if (emotion == ANGRY || emotion == REFUSE) { lcdRect(44, 36, 12, 3, C_BLACK); lcdRect(73, 36, 12, 3, C_BLACK); }
  if (emotion == EAT) lcdRect(56, 58, 16, 12, C_BLACK);
  else lcdRect(56, 64, 16, 3, C_BLACK);
  if (emotion == HAPPY) { lcdRect(53, 60, 3, 4, C_BLACK); lcdRect(72, 60, 3, 4, C_BLACK); }
  if (emotion == SAD) { lcdRect(53, 67, 3, 4, C_BLACK); lcdRect(72, 67, 3, 4, C_BLACK); }
}

void drawRow(uint8_t row, const char *s) {
  if (row > 3) return;
  lcdRect(0, 102 + row * 14, 128, 14, C_WHITE);
  lcdText(4, 104 + row * 14, s, C_NAVY);
}

void led(uint8_t i) {  // off red green blue yellow
  analogWrite(PIN_LED_R, i == 1 || i == 4 ? 200 : 0);
  analogWrite(PIN_LED_G, i == 2 ? 200 : i == 4 ? 100 : 0);
  analogWrite(PIN_LED_B, i == 3 ? 200 : 0);
}

// ---- 소리 (delay 없이 순서대로) ----
const uint16_t TUNE[6][3] PROGMEM = {{0, 0, 0}, {660, 880, 1047}, {440, 349, 262}, {523, 659, 523}, {220, 0, 220}, {392, 330, 262}};
uint8_t tuneId, tuneStep = 3;
uint32_t tuneAt;

void sound(uint8_t id) { if (id < 6) { tuneId = id; tuneStep = 0; tuneAt = millis(); } }

void soundTick() {
  if (tuneStep >= 3 || (int32_t)(millis() - tuneAt) < 0) return;
  uint16_t f = pgm_read_word(&TUNE[tuneId][tuneStep]);
  if (f && digitalRead(PIN_MUTE) == HIGH) tone(PIN_BUZZER, f, 120); else noTone(PIN_BUZZER);
  tuneStep++;
  tuneAt = millis() + 140;
}

// ---- 시리얼 ----
void sendLine(char *body) {
  uint8_t x = lineXor(body, strlen(body));
  Serial.print(body); Serial.print('*');
  if (x < 16) Serial.print('0');
  Serial.println(x, HEX);  // Arduino의 HEX 출력은 대문자
}

void sendWalk() {
  char b[40];
  snprintf_P(b, sizeof b, PSTR("W,%u,%lu,%u"), sv.walkId, sv.seconds, sv.mask);
  sendLine(b);
}

void saveAll() { EEPROM.put(0, sv); dirty = false; lastSave = millis(); }

void newWalk(uint16_t id) { sv.walkId = id ? id : 1; sv.seconds = 0; sv.mask = 0; saveAll(); }

bool runCommand(const char *cmd, char *p) {
  char *a = nextField(&p), *b = nextField(&p), *c = nextField(&p);
  if (!strcmp_P(cmd, PSTR("PING"))) return true;
  if (!strcmp_P(cmd, PSTR("FACE")) && a && b) { emotion = atoi(a); species = atoi(b); drawFace(); return true; }
  if (!strcmp_P(cmd, PSTR("LED")) && a) { led(atoi(a)); return true; }
  if (!strcmp_P(cmd, PSTR("SND")) && a) { sound(atoi(a)); return true; }
  if (!strcmp_P(cmd, PSTR("TXT")) && a) { drawRow(atoi(a), b ? b : ""); return true; }
  if (!strcmp_P(cmd, PSTR("PLACE")) && a && b && c) {
    uint8_t i = atoi(a);
    if (i >= PLACES) return false;
    sv.lat[i] = atol(b); sv.lon[i] = atol(c); sv.placeSet |= 1 << i;
    saveAll();
    return true;
  }
  if (!strcmp_P(cmd, PSTR("WALK"))) { sendWalk(); return true; }
  if (!strcmp_P(cmd, PSTR("WCLR")) && a) {
    if ((uint16_t)atol(a) != sv.walkId) return false;
    newWalk(sv.walkId + 1);
    return true;
  }
  return false;
}

void onLine(char *s) {  // C,seq,CMD,...
  if (!checkLine(s)) return;
  char *p = s, *kind = nextField(&p), *seq = nextField(&p), *cmd = nextField(&p);
  if (!seq || !cmd || strcmp_P(kind, PSTR("C"))) return;
  lastPing = millis();
  if (walking) endWalkMode();
  uint8_t n = atoi(seq);
  bool ok = true;
  if (n != lastSeq) {  // 재전송이면 실행 없이 ACK만
    ok = runCommand(cmd, p);
    if (ok) lastSeq = n;
  }
  char b[16];
  snprintf_P(b, sizeof b, ok ? PSTR("A,%u,OK") : PSTR("A,%u,ERR"), n);
  sendLine(b);
}

void readSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') { rx[rxN] = 0; onLine(rx); rxN = 0; }
    else if (rxN < sizeof rx - 1) rx[rxN++] = c;
    else rxN = 0;
  }
}

// ---- 산책 ----
void startWalkMode() {
  walking = true; fixed = false; lastFix = millis();
  gps.begin(9600); gps.listen();
  emotion = HAPPY; drawFace(); led(0);
}

void endWalkMode() {
  walking = false; gps.end();
  if (dirty) saveAll();
}

void onFix(const Fix &f) {
  fixed = true;
  uint32_t now = millis(), sec = (now - lastFix) / 1000;
  lastFix += sec * 1000;
  if (f.knots >= WALK_KNOTS && sec <= 5) { sv.seconds += sec; dirty = true; }  // 수신이 끊긴 시간은 세지 않음
  for (uint8_t i = 0; i < PLACES; i++) {
    uint8_t bit = 1 << i;
    if ((sv.placeSet & bit) && !(sv.mask & bit) && near(f.lat, f.lon, sv.lat[i], sv.lon[i], PLACE_RADIUS)) {
      sv.mask |= bit; saveAll(); sound(1); led(2);
    }
  }
}

void walkTick() {
  while (gps.available()) {
    char c = gps.read();
    if (c == '\n') {
      gl[glN] = 0; glN = 0;
      char *cr = strchr(gl, '\r');
      if (cr) *cr = 0;
      Fix f;
      if (parseRmc(gl, f)) onFix(f);
    } else if (glN < sizeof gl - 1) gl[glN++] = c;
    else glN = 0;
  }
  uint32_t now = millis();
  if (now - lastFix > 5000) fixed = false;
  if (dirty && now - lastSave > SAVE_MS) saveAll();
  if (now - walkDraw > 5000) {
    walkDraw = now;
    char b[17];
    drawRow(0, fixed ? "WALK GPS OK" : "WALK NO GPS");
    snprintf_P(b, sizeof b, PSTR("MIN %lu"), sv.seconds / 60); drawRow(1, b);
    uint8_t n = 0;
    for (uint8_t m = sv.mask; m; m >>= 1) n += m & 1;
    snprintf_P(b, sizeof b, PSTR("PLACE %u"), n); drawRow(2, b);
    drawRow(3, "");
  }
}

// ---- 입력 ----
void key(const char *k) {
  if (walking) return;
  char b[8];
  snprintf_P(b, sizeof b, PSTR("K,%s"), k);
  sendLine(b);
}

void inputTick() {
  static uint32_t at, swAt;
  static char held;
  static bool longDone;
  uint32_t now = millis();
  if (now - at < 30) return;  // 디바운싱
  at = now;
  int x = analogRead(PIN_JOY_X), y = analogRead(PIN_JOY_Y);
  char k = y < 250 ? 'U' : y > 770 ? 'D' : x < 250 ? 'L' : x > 770 ? 'R' : digitalRead(PIN_OK) == LOW ? 'O' : 0;
  static char prev;
  if (k == prev && k != held) {  // 두 번 연속 같은 값일 때만 인정
    held = k;
    if (k && !offMode) { char s[2] = {k, 0}; key(k == 'O' ? "OK" : s); }
  }
  prev = k;
  if (digitalRead(PIN_JOY_SW) == LOW) {
    if (!swAt) swAt = now;
    if (!longDone && now - swAt > 2000) {  // 길게 누르면 화면·LED 끄기/켜기
      longDone = true; offMode = !offMode;
      if (offMode) { if (dirty) saveAll(); led(0); noTone(PIN_BUZZER); tuneStep = 3; }
      digitalWrite(PIN_TFT_CS, LOW); lcdCmd(offMode ? 0x28 : 0x29); digitalWrite(PIN_TFT_CS, HIGH);
    }
  } else { swAt = 0; longDone = false; }
}

void sensorTick() {
  if (millis() - lastSensor < SENSOR_MS) return;
  lastSensor = millis();
  float t = dht.readTemperature(), h = dht.readHumidity();
  noInterrupts(); bool s = shaken; shaken = false; interrupts();
  char b[32];
  snprintf_P(b, sizeof b, PSTR("S,%d,%d,%d,%d"), isnan(t) ? -999 : (int)(t * 10), isnan(h) ? -999 : (int)(h * 10),
             analogRead(PIN_LIGHT), s ? 1 : 0);
  sendLine(b);
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_LED_R, OUTPUT); pinMode(PIN_LED_G, OUTPUT); pinMode(PIN_LED_B, OUTPUT);
  pinMode(PIN_BUZZER, OUTPUT);
  pinMode(PIN_JOY_SW, INPUT_PULLUP); pinMode(PIN_MUTE, INPUT_PULLUP); pinMode(PIN_VIB, INPUT);
  attachInterrupt(digitalPinToInterrupt(PIN_VIB), onShake, CHANGE);
  dht.begin();
  lcdBegin();
  lcdRect(0, 0, 128, 160, C_WHITE);
  EEPROM.get(0, sv);
  if (sv.magic != MAGIC) {
    memset(&sv, 0, sizeof sv);
    sv.magic = MAGIC;
    newWalk((uint16_t)(analogRead(PIN_LIGHT) * 61u ^ analogRead(PIN_JOY_X) * 257u));
  }
  drawFace();
  lastPing = millis();
}

void loop() {
  readSerial();
  inputTick();
  soundTick();
  if (!walking && millis() - lastPing > LINK_TIMEOUT) startWalkMode();
  if (walking) walkTick(); else sensorTick();
}
