// 시리얼 규격과 GPS 해석. Arduino에 의존하지 않아 PC에서도 테스트한다.
#pragma once
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

inline uint8_t lineXor(const char *s, uint8_t n) {
  uint8_t x = 0;
  while (n--) x ^= (uint8_t)*s++;
  return x;
}

inline int8_t hexVal(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

// "body*HH" 확인 후 '*' 자리를 끝으로 바꾼다.
inline bool checkLine(char *s) {
  char *star = strrchr(s, '*');
  if (!star || strlen(star) != 3) return false;
  int8_t a = hexVal(star[1]), b = hexVal(star[2]);
  if (a < 0 || b < 0 || lineXor(s, star - s) != (uint8_t)(a * 16 + b)) return false;
  *star = 0;
  return true;
}

// 다음 쉼표까지 잘라 돌려준다. 빈 칸도 하나의 필드로 친다.
inline char *nextField(char **p) {
  char *s = *p;
  if (!s) return 0;
  char *c = strchr(s, ',');
  if (c) { *c = 0; *p = c + 1; } else *p = 0;
  return s;
}

// "3735.1234" (ddmm.mmmm) -> 도 x 1e6. AVR float는 정밀도가 부족해 정수로 계산한다.
inline int32_t nmeaToMicro(const char *s, char hemi) {
  const char *dot = strchr(s, '.');
  uint8_t whole = dot ? dot - s : strlen(s);
  if (whole < 3) return 0;
  int32_t deg = 0, min4 = 0;
  for (uint8_t i = 0; i < whole - 2; i++) deg = deg * 10 + (s[i] - '0');
  min4 = (s[whole - 2] - '0') * 10 + (s[whole - 1] - '0');
  const char *f = dot ? dot + 1 : "";
  for (uint8_t i = 0; i < 4; i++) min4 = min4 * 10 + (*f ? *f++ - '0' : 0);
  int32_t v = deg * 1000000L + min4 * 5 / 3;
  return (hemi == 'S' || hemi == 'W') ? -v : v;
}

struct Fix { int32_t lat, lon; float knots; };

// "$..RMC,..." 한 줄. 유효한 위치일 때만 true. 줄 내용을 바꾼다.
inline bool parseRmc(char *line, Fix &out) {
  if (line[0] != '$' || strlen(line) < 10 || strncmp(line + 3, "RMC,", 4)) return false;
  char *body = line + 1;
  if (!checkLine(body)) return false;
  char *p = body, *f[8];
  for (uint8_t i = 0; i < 8; i++) if (!(f[i] = nextField(&p))) return false;
  if (f[2][0] != 'A') return false;
  out.lat = nmeaToMicro(f[3], f[4][0]);
  out.lon = nmeaToMicro(f[5], f[6][0]);
  out.knots = atof(f[7]);
  return true;
}

// 한국 위도(약 37.5도) 기준 근사. 교내 거리에는 충분하다.
inline bool near(int32_t lat, int32_t lon, int32_t plat, int32_t plon, float meters) {
  float dy = (lat - plat) * 0.1113f, dx = (lon - plon) * 0.0883f;
  return dx * dx + dy * dy <= meters * meters;
}
