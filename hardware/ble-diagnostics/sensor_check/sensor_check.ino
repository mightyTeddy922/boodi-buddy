// Boodi Buddy, Nano 33 BLE. Jetson over BLE only. Serial1 is reserved for GPS TX -> D0.
#include <ArduinoBLE.h>
#include <mbed.h>
#include "outputs.h"
#define UUID_TAIL "-92bc-45d8-a923-045ddf66a91a"
BLEService service("f3d23000" UUID_TAIL);
BLECharacteristic diagnosticEvents("f3d23001" UUID_TAIL, BLENotify, 20, false);
BLECharacteristic commands("f3d23002" UUID_TAIL, BLEWrite, 4);
bool bleOK;
uint8_t seq;
#ifndef IMU_REV
#define IMU_REV 2
#endif
#if IMU_REV == 2
#include <Arduino_BMI270_BMM150.h>
#else
#include <Arduino_LSM9DS1.h>
#endif

bool imuOK, fresh, pressed, candidate;
float ax, ay, az, peak;
unsigned long changed, presses, reportAt, dhtAt, gpsAt, byteAt;
unsigned long bytesIn, valid, bad;
bool fix;
char sentence[100];
size_t used;
const char *dhtStatus = "WAIT";
float temp, humidity;

// Keep the start pulse outside the timing-sensitive part of the transaction.
uint8_t sampleToggle;
bool waitEnd(mbed::DigitalInOut &pin, int level, uint32_t frameStart) {
  uint32_t start = micros();
  while (pin.read() == level) {
    uint32_t now = micros();
    if (now-start > 120 || now-frameStart > 6000) return false;
  }
  return true;
}

const char *captureDHT(mbed::DigitalInOut &pin, uint8_t *data) {
  // RAII restores interrupts on all returns. No delay, allocation or I/O logging here.
  mbed::CriticalSectionLock lock;
  uint32_t frameStart = micros();
  pin.input();
  pin.mode(PullUp);
  if (!waitEnd(pin,HIGH,frameStart) || !waitEnd(pin,LOW,frameStart) ||
      !waitEnd(pin,HIGH,frameStart)) return "NO_RESPONSE";
  for (int i=0; i<40; ++i) {
    if (!waitEnd(pin,LOW,frameStart)) return "TIMEOUT";
    uint32_t start = micros();
    if (!waitEnd(pin,HIGH,frameStart)) return "TIMEOUT";
    data[i/8] = (data[i/8] << 1) | (micros()-start > 48);
  }
  return nullptr;
}

const char *readDHT() {
  static mbed::DigitalInOut pin(digitalPinToPinName(2), PIN_INPUT, PullUp, 0);
  uint8_t data[5] = {};
  pin.write(0);
  pin.output();
  delay(20);
  const char *error = captureDHT(pin, data);
  if (error) return error;
  if (uint8_t(data[0]+data[1]+data[2]+data[3]) != data[4]) return "CHECKSUM";
  humidity = data[0] + data[1]*0.1f;
  temp = data[2] + (data[3]&15)*0.1f;
  if (data[3]&128) temp -= 1;
  if (humidity <= 0 || humidity > 100 || temp < 0 || temp > 50) return "RANGE";
  return "OK";
}

// Forward checksum-verified sentences only on a short, explicit GPS request.
// GPS frames: sentence id, 0xD4, chunk number (bit 7 = last), up to 17 bytes.
unsigned long gpsRequest;
bool gpsStreaming;
void forwardGPS() {
  if (!gpsStreaming || millis()-gpsRequest >= 35000) {
    gpsStreaming = false;
    return;
  }
  if (used<7 || (strncmp(sentence+3,"GSV,",4) && strncmp(sentence+3,"GGA,",4)
      && strncmp(sentence+3,"RMC,",4))) return;
  if (!bleOK || !diagnosticEvents.subscribed()) { gpsStreaming=false; return; }
  static uint8_t id;
  uint8_t buf[20] = {++id,0xD4,0};
  for (size_t i=0; i<used; i+=17) {
    size_t n = used-i > 17 ? 17 : used-i;
    buf[2] = (i/17) | (i+n==used ? 0x80 : 0);
    memcpy(buf+3, sentence+i, n);
    diagnosticEvents.writeValue(buf, n+3);
  }
}

void parseGPS() {
  char *star = strchr(sentence, '*');
  if (!star || strlen(star+1)!=2 || !isxdigit(star[1]) || !isxdigit(star[2])) {
    bad++;
    return;
  }
  uint8_t sum = 0;
  for (char *p=sentence+1; p<star; p++) sum ^= *p;
  if (sum != strtol(star+1, nullptr, 16)) { bad++; return; }
  valid++;
  forwardGPS();
  int field = !strncmp(sentence+3,"GGA,",4) ? 6 :
              !strncmp(sentence+3,"RMC,",4) ? 2 : 0;
  if (!field) return;
  char *p = sentence;
  for (int i=0; i<field; i++) {
    p = strchr(p, ',');
    if (!p) return;
    p++;
  }
  if (p[1]!=',') return;
  if (field==2 && *p!='A' && *p!='V') return;
  if (field==6 && !isdigit(*p)) return;
  fix = field==2 ? *p=='A' : (*p>='1' && *p<='5');
  gpsAt = millis();
}

void pollGPS() {
  while (Serial1.available()) {
    char c = Serial1.read();
    bytesIn++;
    byteAt = millis();
    if (c=='$') used=0;
    else if (!used || c=='\r') continue;
    if (c=='\n') {
      sentence[used]=0;
      parseGPS();
      used=0;
    } else if (used<sizeof(sentence)-1) sentence[used++]=c;
    else { used=0; bad++; }
  }
}

// Keep the BLE link and GPS receiver serviced during the output sequence.
void outputWait(unsigned long ms) {
  unsigned long start = millis();
  while (millis()-start < ms) {
    if (bleOK) BLE.poll();
    pollGPS();
    delay(1);
  }
}

// Diagnostic event 0xD3, little endian, exactly 20 bytes.
void sendDiagnostic(unsigned long now) {
  uint8_t gps = !bytesIn || now-byteAt>3000 ? 0 :
    !gpsAt || now-gpsAt>3000 ? 1 : fix ? 3 : 2;
  uint8_t dht = !strcmp(dhtStatus,"OK") ? 1 : !strcmp(dhtStatus,"WAIT") ? 0 :
    !strcmp(dhtStatus,"NO_RESPONSE") ? 2 : !strcmp(dhtStatus,"TIMEOUT") ? 3 :
    !strcmp(dhtStatus,"CHECKSUM") ? 4 : 5;
  uint8_t flags = 0x60 | gps | pressed<<2 | imuOK<<3 | fresh<<4;
  int16_t words[] = {int16_t(temp*10), int16_t(humidity*10),
    int16_t(ax*1000), int16_t(ay*1000), int16_t(az*1000),
    int16_t(analogRead(A0)), int16_t(analogRead(A1)), int16_t(peak*1000)};
  uint8_t packet[20] = {seq++, 0xD3, flags, dht};
  memcpy(packet+4, words, sizeof(words));
  // Bit 3 toggles on each new DHT read, including failed reads.
  packet[3] |= sampleToggle | ((presses & 15)<<4);
  if (bleOK && diagnosticEvents.subscribed()) diagnosticEvents.writeValue(packet, sizeof(packet));
}

void setup() {
  Serial1.begin(9600);

  pinMode(5, INPUT_PULLUP);  // D5 -- normally open switch -- GND
  analogReadResolution(10);
  imuOK = IMU.begin();
  bleOK = BLE.begin();
  if (bleOK) {
    BLE.setLocalName("BOODI-12");
    BLE.setAdvertisedService(service);
    service.addCharacteristic(diagnosticEvents);
    service.addCharacteristic(commands);
    BLE.addService(service);
    BLE.advertise();
  }
}

void loop() {
  if (bleOK) BLE.poll();
  int cmd = 0;
  if (bleOK && commands.written() && commands.valueLength()==4) {
    if (!memcmp(commands.value(),"GPS?",4)) cmd='B';
    if (!memcmp(commands.value(),"TEST",4)) cmd='!';
    if (!memcmp(commands.value(),"ACTV",4)) cmd='A';
    if (!memcmp(commands.value(),"PASV",4)) cmd='P';
  }
  if (cmd=='B') {
    gpsRequest = millis();
    gpsStreaming = true;
  }
  if (gpsStreaming && (!bleOK || !diagnosticEvents.subscribed())) gpsStreaming=false;
  if (cmd=='!' || cmd=='A' || cmd=='P') {
    if (cmd=='!') testOutputs();
    if (cmd=='A') activeBuzzer();
    if (cmd=='P') passiveBuzzer();
    if (bleOK && diagnosticEvents.subscribed()) diagnosticEvents.writeValue((const uint8_t*)"DONE",4);
  }
  pollGPS();
  unsigned long now = millis();
  bool down = digitalRead(5)==LOW;
  if (down!=candidate) { candidate=down; changed=now; }
  if (now-changed>=30 && pressed!=candidate) {
    pressed=candidate;
    if (pressed) presses++;
  }
  if (imuOK && IMU.accelerationAvailable() && IMU.readAcceleration(ax,ay,az)) {
    fresh=true;
    float g = sqrtf(ax*ax+ay*ay+az*az);
    if (g>peak) peak=g;
  }
  if (now-dhtAt>=2200) {
    dhtAt=now;
    dhtStatus=readDHT();
    sampleToggle ^= 8;
  }
  if (now-reportAt>=500) {
    reportAt=now;
    sendDiagnostic(now);
    fresh=false;
    peak=0;
  }
  delay(1);
}
