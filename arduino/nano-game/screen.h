#pragma once
#include "assets.h"
#include "walk.h"

// Local RGB565 framebuffer. Only changed rows are flushed, with no visible erase pass.
namespace screen {
constexpr int width=128, height=160;
uint8_t pixels[height][width*2];

void pixel(int x, int y, uint16_t color) {
  pixels[y][2*x]=color>>8;
  pixels[y][2*x+1]=color&255;
}

void box(int x, int y, int w, int h, uint16_t color) {
  for (int i=y;i<y+h;++i)
    for (int j=x;j<x+w;++j) pixel(j,i,color);
}

const uint8_t *glyph(int index) {
  return labels+labels[4+2*index]+256*labels[5+2*index];
}

void label(int index, int x, int y, bool inverse=false) {
  const uint8_t *mask=glyph(index);
  int w=*mask++, stride=(w+7)/8;
  for (int row=0;row<14;++row) {
    for (int col=0;col<w;++col) {
      bool bit=mask[row*stride+col/8] & (128>>(col%8));
      pixel(x+col,y+row,bit!=inverse?ink:paper);
    }
  }
}

void sprite(int pet, int animation, int frame, int spriteY) {
  if (!pet) return;
  int offset=(((pet-1)*8+animation)*4+frame)*48*48*2;
  for (int y=0;y<48;++y) memcpy(&pixels[spriteY+y][80],frames+offset+y*96,96);
}

// Short SPI transactions keep UART and BLE serviced while drawing full screens.
void flush(int y, int count, int x=0, int w=width) {
  uint8_t row[width*2];
  SPI.beginTransaction(SPISettings(8000000,MSBFIRST,SPI_MODE0));
  digitalWrite(10,LOW);
  uint8_t cols[]={0,uint8_t(x),0,uint8_t(x+w-1)}, rows[]={0,uint8_t(y),0,uint8_t(y+count-1)};
  lcdCommand(0x2A,cols,4);
  lcdCommand(0x2B,rows,4);
  lcdCommand(0x2C);
  for (int i=y;i<y+count;++i) {
    memcpy(row,&pixels[i][2*x],2*w);
    SPI.transfer(row,2*w);
  }
  digitalWrite(10,HIGH);
  SPI.endTransaction();
}

// The longest timer is 65535:59. Draw right-to-left in fixed columns.
void timer(uint32_t seconds) {
  int x=114;
  label(caption::Digit0+seconds%10,x,122);
  label(caption::Digit0+(seconds/10)%6,x-8,122);
  label(caption::Colon,x-14,122);
  uint32_t minutes=seconds/60;
  x-=22;
  for (int i=0;i<2 || minutes;++i) {
    label(caption::Digit0+minutes%10,x,122);
    x-=8;
    minutes/=10;
  }
}

void walkInfo(const trail::Walk &walk, uint32_t now, bool full) {
  using trail::Location;
  static Location last=Location::NoData;
  static uint32_t lastSeconds=0;
  const Location current=walk.location(now);
  const uint32_t seconds=walk.duration/1000;
  if (full || current!=last) {
    const bool fixed=current==Location::Campus || current==Location::Outside;
    int gps=fixed?caption::Fix:current==Location::NoFix?caption::NoFix:caption::NoData;
    int zone=!fixed?caption::UnknownZone:current==Location::Campus?caption::OnCampus:caption::OffCampus;
    box(0,86,width,34,paper);
    label(caption::GpsTitle,6,87);
    label(gps,122-*glyph(gps),87);
    label(caption::ZoneTitle,6,104);
    label(zone,122-*glyph(zone),104);
    last=current;
    if (!full) flush(86,34);
  }
  if (full || seconds!=lastSeconds) {
    box(0,120,width,19,panel);
    box(0,121,width,16,paper);
    label(caption::TimeTitle,6,122);
    timer(seconds);
    lastSeconds=seconds;
    if (!full) flush(120,19);
  }
}

void init() {
  startPanel();
  lcdCommand(0x13);
  lcdCommand(0x29);
  digitalWrite(10,HIGH);
  SPI.endTransaction();
}
} // namespace screen
