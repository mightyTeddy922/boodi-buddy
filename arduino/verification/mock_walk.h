#pragma once
#include <stdio.h>
#include "walk.h"

// Synthetic NMEA only. Use the same checksum, parser, fence and clock as the UART.
namespace mock_walk {
enum Fix { Missing, Outside, Campus };

inline void sentence(char (&line)[82], uint32_t ms, Fix fix) {
  // A short east-west path near the middle of the test polygon.
  unsigned t=ms/1000, phase=t%40;
  unsigned lon=6000+(phase<=20?phase:40-phase)*6;
  char position[40];
  if (fix==Missing) snprintf(position,sizeof(position),"V,,,,,");
  else snprintf(position,sizeof(position),"A,%s,N,12700.%04u,E,",
                fix==Campus?"3734.9200":"3736.0000",lon);
  int n=snprintf(line,sizeof(line),"$GPRMC,12%02u%02u.%03u,%s0,0,010101,,,%c",
                 (t/60)%60,t%60,unsigned(ms%1000),position,fix==Missing?'N':'A');
  uint8_t checksum=0;
  for (int i=1;i<n;++i) checksum^=line[i];
  snprintf(line+n,sizeof(line)-n,"*%02X\r\n",unsigned(checksum));
}

inline void poll(trail::Walk &walk, uint32_t now) {
  static uint64_t session=0;
  static uint32_t start=0, last=0;
  if (!walk.active()) return;
  if (session!=walk.id) {
    session=walk.id;
    start=now;
  } else if (now-last<1000) return;
  last=now;
  uint32_t elapsed=now-start;
  char line[82];
  sentence(line,elapsed,elapsed<3000?Missing:elapsed<7000?Outside:Campus);
  for (const char *p=line;*p;++p) walk.byteIn(*p,now);
}
}
