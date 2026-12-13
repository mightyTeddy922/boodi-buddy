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

static void testScreen() {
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
  const uint8_t cols[]={0,0,0,127}, rows[]={0,0,0,159};
  lcdCommand(0x2A,cols,4);
  lcdCommand(0x2B,rows,4);
  lcdCommand(0x2C);
  for (int y=0; y<160; y++) {
    for (int x=0; x<128; x++) {
      uint16_t color = x<43 ? 0xF800 : x<85 ? 0x07E0 : 0x001F;
      if (x<3 || x>=125 || y<3 || y>=157) color=0xFFFF;
      SPI.transfer(color>>8);
      SPI.transfer(color&255);
    }
  }
  lcdCommand(0x13);
  lcdCommand(0x29);
  digitalWrite(10,HIGH);
  SPI.endTransaction();
}

static void testOutputs() {
  testScreen();
  const int pins[]={6,7,A3};
  for (int pin : pins) {
    pinMode(pin,OUTPUT);
    digitalWrite(pin,HIGH);
  }
  for (int pin : pins) {
    digitalWrite(pin,LOW);
    outputWait(800);
    digitalWrite(pin,HIGH);
  }
}

static void activeBuzzer() {
  pinMode(3, OUTPUT);
  for (int i=0; i<2; ++i) {
    digitalWrite(3,HIGH);
    outputWait(500);
    digitalWrite(3,LOW);
    outputWait(250);
  }
}

static void passiveBuzzer() {
  for (int hz : {1000,2000,3000}) {
    tone(3,hz);
    outputWait(450);
    noTone(3);
    pinMode(3,OUTPUT);
    digitalWrite(3,LOW);
    outputWait(150);
  }
}
