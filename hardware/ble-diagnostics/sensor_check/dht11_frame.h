#pragma once
#include <stdint.h>

// SPIM receives MSB first at 500 kbit/s, one sample every two microseconds.
namespace dht11 {
constexpr unsigned frameBytes=375; // 6 ms, including the response and 40 data bits

inline const char *decode(const uint8_t (&samples)[frameBytes], float &temp, float &humidity) {
  unsigned pos=0;
  auto pulse=[&](bool high, unsigned minUs, unsigned maxUs) {
    const unsigned start=pos;
    while (pos<frameBytes*8 && bool(samples[pos/8] & (0x80u>>(pos%8)))==high) ++pos;
    const unsigned us=(pos-start)*2;
    return pos<frameBytes*8 && minUs<=us && us<=maxUs;
  };
  // Host releases D2, then the sensor responds with an 80 us low and high.
  if (!pulse(false,0,500) || !pulse(true,4,120) ||
      !pulse(false,50,120) || !pulse(true,50,120)) return "NO_RESPONSE";
  uint8_t data[5]={};
  for (unsigned i=0;i<40;++i) {
    if (!pulse(false,28,90)) return "TIMEOUT";
    const unsigned start=pos;
    if (!pulse(true,12,100)) return "TIMEOUT";
    data[i/8]=(data[i/8]<<1) | ((pos-start)*2>48);
  }
  if (uint8_t(data[0]+data[1]+data[2]+data[3])!=data[4]) return "CHECKSUM";
  float t=data[2]+(data[3]&15)*0.1f;
  if (data[3]&128) t-=1;
  const float h=data[0]+data[1]*0.1f;
  if (h<=0 || h>100 || t<0 || t>50) return "RANGE";
  temp=t;
  humidity=h;
  return "OK";
}
}
