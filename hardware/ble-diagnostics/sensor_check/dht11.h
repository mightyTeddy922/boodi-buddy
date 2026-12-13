#pragma once
#include <mbed.h>
#include <nrf.h>
#include "dht11_frame.h"

// Nano 33 BLE (nRF52840). Sample D2 with the spare SPIM3 EasyDMA receiver.
// No clock/data output or LCD SPI pins are used. Radio IRQs stay enabled.
inline const char *readDHT(float &temp, float &humidity) {
  static mbed::DigitalInOut pin(digitalPinToPinName(2),PIN_INPUT,PullUp,0);
  alignas(4) static uint8_t samples[dht11::frameBytes];
  auto &rx=*NRF_SPIM3;
  if (rx.ENABLE) return "TIMEOUT";
  pin.write(0);
  pin.output();
  delay(20);

  rx.PSEL.SCK=rx.PSEL.MOSI=rx.PSEL.CSN=0xFFFFFFFFu;
  rx.PSEL.MISO=uint32_t(digitalPinToPinName(2));
  rx.CONFIG=0;
  rx.FREQUENCY=SPIM_FREQUENCY_FREQUENCY_K500;
  rx.TXD.MAXCNT=0;
  rx.RXD.PTR=reinterpret_cast<uintptr_t>(samples);
  rx.RXD.MAXCNT=sizeof(samples);
  rx.ENABLE=SPIM_ENABLE_ENABLE_Enabled;
  rx.EVENTS_END=rx.EVENTS_STOPPED=0;
  uint32_t start=micros();
  rx.TASKS_START=1;
  pin.input();
  pin.mode(PullUp);
  while (!rx.EVENTS_END && micros()-start<10000) delay(1);
  bool complete=rx.EVENTS_END && rx.RXD.AMOUNT==sizeof(samples);
  if (!complete) {
    rx.TASKS_STOP=1;
    start=micros();
    while (!rx.EVENTS_STOPPED && micros()-start<500) {}
  }
  rx.ENABLE=0;
  rx.PSEL.MISO=0xFFFFFFFFu;
  __DMB();
  return complete?dht11::decode(samples,temp,humidity):"TIMEOUT";
}
