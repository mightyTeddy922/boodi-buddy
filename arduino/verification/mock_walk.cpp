// Feed synthetic sentences to the shipping Nano parser and print the BLE summaries.
#include "mock_walk.h"
#include <cassert>
#include <cstdio>
#include <initializer_list>

using namespace mock_walk;
using trail::Location;
using trail::Walk;

static void sample(Walk &walk, unsigned sec, Fix fix) {
  char line[82];
  sentence(line,sec*1000,fix);
  for (const char *p=line; *p; ++p) walk.byteIn(*p,sec*1000);
  Location expected=fix==Campus?Location::Campus:fix==Outside?Location::Outside:Location::NoFix;
  assert(walk.location(sec*1000)==expected);
}

static void result(const char *name, Walk &walk, unsigned seconds) {
  assert(walk.duration==seconds*1000);
  walk.pending=true;
  uint8_t packet[12];
  walk.summary(packet);
  printf("%s %u ",name,unsigned(walk.duration/1000));
  for (auto byte:packet) printf("%02x",byte);
  puts("");
}

int main(int argc, char **argv) {
  assert(argc==2);
  uint64_t id=0;
  for (unsigned seconds:{59u,60u,120u,2700u}) {
    Walk walk;
    assert(walk.begin(++id));
    for (unsigned i=0;i<=seconds;++i) sample(walk,i,Campus);
    result("교내",walk,seconds);
  }
  for (Fix fix:{Missing,Outside}) {
    Walk walk;
    assert(walk.begin(++id));
    for (unsigned i=0;i<=90;++i) sample(walk,i,fix);
    result(fix==Missing?"미확정":"교외",walk,0);
  }
  Walk gap;
  assert(gap.begin(++id));
  for (unsigned i=0;i<=30;++i) sample(gap,i,Campus);
  assert(gap.location(33000)==Location::NoData);
  for (unsigned i=35;i<=64;++i) sample(gap,i,Campus);
  result("5초수신단절",gap,59);

  Walk mixed;
  assert(mixed.begin(++id));
  FILE *fixture=fopen(argv[1],"wb");
  assert(fixture);
  for (unsigned i=0;i<=73;++i) {
    poll(mixed,i*1000);
    assert(mixed.location(i*1000)==(i<3?Location::NoFix:i<7?Location::Outside:Location::Campus));
    char line[82];
    sentence(line,i*1000,i<3?Missing:i<7?Outside:Campus);
    assert(fputs(line,fixture)>=0);
  }
  assert(fclose(fixture)==0);
  result("실물용경로",mixed,66);
}
