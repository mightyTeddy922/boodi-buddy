#pragma once
#include <SPI.h>
void outputWait(unsigned long ms);

// ST7735R 128x160, D8 reset, D9 D/C, D10 CS. No backlight drive.
static void lcdCommand(uint8_t op, const uint8_t *args=nullptr, int n=0) {
  digitalWrite(9, LOW);
  SPI.transfer(op);
  digitalWrite(9, HIGH);
  for (int i=0; i<n; ++i) SPI.transfer(args[i]);
}

static void startPanel() {
  pinMode(10,OUTPUT); digitalWrite(10,HIGH);
  pinMode(9,OUTPUT); pinMode(8,OUTPUT);
  SPI.begin();
  digitalWrite(8,LOW); outputWait(15);
  digitalWrite(8,HIGH); outputWait(150);
  SPI.beginTransaction(SPISettings(8000000, MSBFIRST, SPI_MODE0));
  digitalWrite(10,LOW);
  lcdCommand(0x11); outputWait(150); // sleep out
  const uint8_t format=5, order=0xC8;
  lcdCommand(0x3A,&format,1);
  lcdCommand(0x36,&order,1);
}
