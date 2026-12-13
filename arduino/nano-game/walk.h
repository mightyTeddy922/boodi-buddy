#pragma once
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>

namespace trail {
struct Point { int32_t lat, lon; };
#include "campus.h"
constexpr size_t vertices = sizeof(campus) / sizeof(Point);

inline int64_t cross(Point a, Point b, Point p) {
  return int64_t(b.lat-a.lat)*(p.lon-a.lon) - int64_t(b.lon-a.lon)*(p.lat-a.lat);
}

inline bool between(int32_t a, int32_t b, int32_t x) {
  return (a<=x && x<=b) || (b<=x && x<=a);
}

inline bool onEdge(Point a, Point b, Point p) {
  return between(a.lat,b.lat,p.lat) && between(a.lon,b.lon,p.lon) && !cross(a,b,p);
}

inline bool inside(Point p) {
  bool odd = false;
  for (size_t i=0; i<vertices; ++i) {
    Point a=campus[i], b=campus[(i+1)%vertices];
    if (onEdge(a,b,p)) return true;
    if ((a.lat>p.lat)!=(b.lat>p.lat) && ((cross(a,b,p)<0)==(b.lat>a.lat))) odd=!odd;
  }
  return odd;
}

// Call only with two verified interior fixes. Exclude shortcuts through concave edges.
inline bool continuous(Point a, Point b) {
  for (size_t i=0; i<vertices; ++i) {
    Point c=campus[i], d=campus[(i+1)%vertices];
    if (onEdge(c,d,a) || onEdge(c,d,b)) continue;
    if (onEdge(a,b,c) || onEdge(a,b,d)) return false;
    int64_t u=cross(a,b,c), v=cross(a,b,d), w=cross(c,d,a), z=cross(c,d,b);
    if (u && v && w && z && (u<0)!=(v<0) && (w<0)!=(z<0)) return false;
  }
  return inside({(a.lat+b.lat)/2,(a.lon+b.lon)/2});
}

inline int fraction(const char *s, int width) {
  if (*s++!='.' || !*s) return -1;
  int result=0;
  for (; *s; ++s) {
    if (*s<'0' || *s>'9') return -1;
    if (width>0) { result=result*10+(*s-'0'); --width; }
  }
  while (width-->0) result*=10;
  return result;
}

inline int digits(const char *s, int count) {
  int result=0;
  for (int i=0; i<count; ++i) {
    if (s[i]<'0' || s[i]>'9') return -1;
    result=result*10+s[i]-'0';
  }
  return result;
}

inline bool coordinate(const char *s, const char *dir, bool lat, int32_t &value) {
  const int n=lat?2:3, limit=lat?90:180;
  if (strlen(s)<size_t(n+4) || strlen(dir)!=1) return false;
  int deg=digits(s,n), minutes=digits(s+n,2), decimal=fraction(s+n+2,6);
  if (deg<0 || deg>limit || minutes<0 || minutes>=60 || decimal<0) return false;
  if (deg==limit && (minutes || strspn(s+n+3,"0")!=strlen(s+n+3))) return false;
  value=deg*1000000+(minutes*1000000+decimal+30)/60;
  if (*dir==(lat?'S':'W')) value=-value;
  else if (*dir!=(lat?'N':'E')) return false;
  return true;
}

inline int utc(const char *s) {
  if (strlen(s)<6) return -1;
  int h=digits(s,2), m=digits(s+2,2), sec=digits(s+4,2), ms=s[6]?fraction(s+6,3):0;
  if (h<0 || h>23 || m<0 || m>59 || sec<0 || sec>59 || ms<0) return -1;
  return ((h*60+m)*60+sec)*1000+ms;
}

enum class Location { NoData, NoFix, Campus, Outside };

struct Walk {
  uint64_t id=0, lastAck=0;
  uint32_t duration=0, received=0, gpsTime=0, lastRmc=0;
  bool pending=false, previous=false, seen=false, fixed=false;
  bool onCampus=false;
  Point point{};
  char line[82]{};
  size_t used=0;

  // Reception is independent of whether a walk is being recorded.
  Location location(uint32_t now) const {
    if (!seen || now-lastRmc>maxGap) return Location::NoData;
    if (!fixed) return Location::NoFix;
    return onCampus?Location::Campus:Location::Outside;
  }
  bool active() const { return id && !pending; }
  bool begin(uint64_t next) {
    if (!next || id || next==lastAck) return false;
    id=next;
    duration=0;
    previous=false;
    used=0;
    return true;
  }
  bool acknowledge(uint64_t session) {
    if (!session) return false;
    if (session==lastAck) return true;
    if (!pending || session!=id) return false;
    lastAck=id;
    id=0;
    pending=false;
    return true;
  }
  void summary(uint8_t *buf) const {
    const uint16_t minutes=duration/60000;
    memcpy(buf,&id,8);
    buf[8]=0; buf[9]=1; // No approved place IDs configured.
    memcpy(buf+10,&minutes,2);
  }
  void record(Point p, uint32_t time, uint32_t now) {
    if (!inside(p)) { previous=false; return; }
    if (previous) {
      uint32_t dt=(time+86400000UL-gpsTime)%86400000UL, local=now-received;
      if (!dt || dt>43200000) return;
      if (dt<=maxGap && local && local<=maxGap && continuous(point,p)) {
        uint32_t step=dt<local?dt:local;
        if (duration+step<65536UL*60000) duration+=step;
      }
    }
    point=p; previous=true; gpsTime=time; received=now;
  }
  void parse(uint32_t now) {
    if (used<11 || used>80 || (strncmp(line,"$GPRMC,",7) && strncmp(line,"$GNRMC,",7))) return;
    char *star=line+used-3;
    if (*star!='*' || !isxdigit(star[1]) || !isxdigit(star[2])) return;
    uint8_t sum=0;
    for (char *p=line+1; p<star; ++p) sum^=*p;
    if (sum!=strtol(star+1,nullptr,16)) return;
    *star=0;
    char *fields[13]={line};
    size_t count=1;
    for (char *p=line; p<star; ++p) {
      if (*p!=',') continue;
      *p=0;
      if (count==13) break;
      fields[count++]=p+1;
    }
    if (count<12 || (strcmp(fields[2],"A") && strcmp(fields[2],"V"))) return;
    seen=true; lastRmc=now;
    Point p{};
    int time=utc(fields[1]);
    fixed=fields[2][0]=='A' && time>=0 &&
          (count==12 || !strcmp(fields[12],"A") || !strcmp(fields[12],"D")) &&
          coordinate(fields[3],fields[4],true,p.lat) && coordinate(fields[5],fields[6],false,p.lon);
    onCampus=fixed && inside(p);
    if (active() && onCampus) record(p,time,now);
    else previous=false;
  }
  void byteIn(char c, uint32_t now) {
    if (c=='$') used=0;
    else if (!used || c=='\r') return;
    if (c=='\n') {
      line[used]=0; parse(now); used=0;
    } else if (used<sizeof(line)-1 && c>=32 && c<=126) line[used++]=c;
    else used=0;
  }
};
} // namespace trail
