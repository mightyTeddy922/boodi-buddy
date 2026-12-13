// Nano 33 BLE Rev2, controlled demo network. USB is only used to upload and power the board.
#include <ArduinoBLE.h>
#include <Arduino_BMI270_BMM150.h>
#include <mbed.h>
#include <nrf.h>
#include "panel.h"
#include "dht11.h"
#include "game.h"

void setup() { game::begin(); }
void loop() { game::tick(); }
