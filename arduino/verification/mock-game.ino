// Only built by mock_walk.sh. Normal builds never copy this sketch.
#define BOODI_MOCK_WALK
#include <ArduinoBLE.h>
#include <Arduino_BMI270_BMM150.h>
#include <mbed.h>
#include <nrf.h>
#include "panel.h"
#include "dht11.h"
#include "game.h"

void setup() { game::begin(); }

void loop() {
  game::tick();
#ifndef BOODI_MANUAL
  static uint32_t readyAt=0, startedAt=0;
  if (!game::ready) return;
  uint32_t now=millis();
  if (!readyAt) readyAt=now;
  if (!startedAt && now-readyAt>=2500) {
    if (!game::walk.active()) game::confirm(game::Walk,now);
    startedAt=now;
  }
  if (startedAt && game::walk.active() && now-startedAt>=73000)
    game::confirm(game::Finish,now);
#endif
}
