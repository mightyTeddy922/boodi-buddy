// ST7735 128x160 최소 드라이버. 라이브러리 없이 SRAM과 플래시를 아낀다.
#pragma once
#include <Arduino.h>
#include <SPI.h>
#include "pins.h"

#define C_BLACK 0x0000
#define C_WHITE 0xFFFF
#define C_NAVY 0x018E
#define C_RED 0xF36D
#define C_GREEN 0x7E28
#define C_BLUE 0x5C1F

void lcdCmd(uint8_t c) { digitalWrite(PIN_TFT_DC, LOW); SPI.transfer(c); digitalWrite(PIN_TFT_DC, HIGH); }

void lcdRect(int16_t x, int16_t y, int16_t w, int16_t h, uint16_t c) {
  if (x < 0) { w += x; x = 0; }
  if (y < 0) { h += y; y = 0; }
  if (x + w > 128) w = 128 - x;
  if (y + h > 160) h = 160 - y;
  if (w <= 0 || h <= 0) return;
  digitalWrite(PIN_TFT_CS, LOW);
  lcdCmd(0x2A); SPI.transfer16(x); SPI.transfer16(x + w - 1);
  lcdCmd(0x2B); SPI.transfer16(y); SPI.transfer16(y + h - 1);
  lcdCmd(0x2C);
  for (int16_t n = w * h; n > 0; n--) SPI.transfer16(c);  // 최대 20480
  digitalWrite(PIN_TFT_CS, HIGH);
}

void lcdBegin() {
  pinMode(PIN_TFT_CS, OUTPUT); pinMode(PIN_TFT_DC, OUTPUT); pinMode(PIN_TFT_RST, OUTPUT);
  digitalWrite(PIN_TFT_CS, HIGH);
  digitalWrite(PIN_TFT_RST, LOW); delay(20); digitalWrite(PIN_TFT_RST, HIGH); delay(150);
  SPI.begin();
  pinMode(PIN_OK, INPUT_PULLUP);  // SPI.begin 뒤에 다시 설정
  SPI.beginTransaction(SPISettings(8000000, MSBFIRST, SPI_MODE0));
  digitalWrite(PIN_TFT_CS, LOW);
  lcdCmd(0x11); delay(150);             // sleep out
  lcdCmd(0x3A); SPI.transfer(0x05);     // 16bit
  lcdCmd(0x36); SPI.transfer(0xC0);     // 방향. 색이 바뀌어 보이면 0xC8로
  lcdCmd(0x29); delay(20);
  digitalWrite(PIN_TFT_CS, HIGH);
}

// 3x5 글꼴: 줄마다 8진수 한 자리
const uint16_t FONT_AZ[26] PROGMEM = {
  025755, 065656, 034443, 065556, 074647, 074644, 034553, 055755, 072227, 011152, 055655, 044447, 057755,
  065555, 025552, 065644, 025563, 065655, 034216, 072222, 055557, 055552, 055775, 055255, 055222, 071247};
const uint16_t FONT_09[10] PROGMEM = {075557, 026227, 071747, 071717, 055711, 074717, 074757, 071111, 075757, 075717};

uint16_t glyph(char c) {
  if (c >= 'a' && c <= 'z') c -= 32;
  if (c >= 'A' && c <= 'Z') return pgm_read_word(&FONT_AZ[c - 'A']);
  if (c >= '0' && c <= '9') return pgm_read_word(&FONT_09[c - '0']);
  if (c == '>') return 042124;
  if (c == '-') return 000700;
  if (c == '.') return 000002;
  if (c == ':') return 002020;
  return 0;
}

void lcdText(int16_t x, int16_t y, const char *s, uint16_t fg) {
  for (; *s && x < 128; s++, x += 8) {
    uint16_t g = glyph(*s);
    for (uint8_t r = 0; r < 5; r++)
      for (uint8_t c = 0; c < 3; c++)
        if (g >> (14 - r * 3 - c) & 1) lcdRect(x + c * 2, y + r * 2, 2, 2, fg);
  }
}
