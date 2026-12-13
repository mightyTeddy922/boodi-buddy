#pragma once
#include <mbed.h>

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

const char *readDHT(float &temp, float &humidity) {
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
