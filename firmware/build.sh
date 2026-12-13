#!/bin/bash
# arduino-cli 없이 Arduino IDE가 설치한 AVR 도구로 컴파일만 확인한다 (업로드는 Arduino IDE에서).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
A15="${ARDUINO15:-$HOME/Library/Arduino15}"; LIBS="${ARDUINO_LIBS:-$HOME/Documents/Arduino/libraries}"
HW=$(ls -d "$A15"/packages/arduino/hardware/avr/* | tail -1); BIN=$(ls -d "$A15"/packages/arduino/tools/avr-gcc/*/bin | tail -1)
OUT="$ROOT/../build/firmware"; rm -rf "$OUT"; mkdir -p "$OUT"
FLAGS=(-mmcu=atmega328p -DF_CPU=16000000L -DARDUINO=10819 -DARDUINO_AVR_UNO -DARDUINO_ARCH_AVR -Os -w
  -ffunction-sections -fdata-sections -flto -I"$HW/cores/arduino" -I"$HW/variants/standard" -I"$ROOT/boodi"
  -I"$LIBS/DHT_sensor_library" -I"$LIBS/Adafruit_Unified_Sensor")
for l in SPI EEPROM SoftwareSerial; do FLAGS+=(-I"$HW/libraries/$l/src"); done
CXX=(-std=gnu++11 -fpermissive -fno-exceptions -fno-threadsafe-statics)
n=0
for f in "$HW"/cores/arduino/*.{c,cpp,S} "$HW"/libraries/{SPI,SoftwareSerial}/src/*.cpp "$LIBS"/DHT_sensor_library/DHT.cpp; do
  n=$((n+1))
  case "$f" in
    *.cpp) "$BIN/avr-g++" "${FLAGS[@]}" "${CXX[@]}" -c "$f" -o "$OUT/$n.o";;
    *.S) "$BIN/avr-gcc" "${FLAGS[@]}" -x assembler-with-cpp -c "$f" -o "$OUT/$n.o";;
    *) "$BIN/avr-gcc" "${FLAGS[@]}" -std=gnu11 -c "$f" -o "$OUT/$n.o";;
  esac
done
# IDE가 자동으로 만들어 주는 함수 선언을 대신 붙인다
{ echo '#include <Arduino.h>'; echo 'void endWalkMode();'; cat "$ROOT/boodi/boodi.ino"; } > "$OUT/boodi.cpp"
"$BIN/avr-g++" "${FLAGS[@]}" "${CXX[@]}" -Wall -c "$OUT/boodi.cpp" -o "$OUT/boodi.o"
"$BIN/avr-g++" "${FLAGS[@]}" -fuse-linker-plugin -Wl,--gc-sections "$OUT"/*.o -lm -o "$OUT/boodi.elf"
"$BIN/avr-size" "$OUT/boodi.elf"
