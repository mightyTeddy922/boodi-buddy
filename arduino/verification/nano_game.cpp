// Host-only Arduino doubles. Exercise the same game.h included by the Nano sketch.
#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <vector>
#include "dht11_frame.h"
using Bytes=std::vector<uint8_t>;
constexpr int A0=14,A1=15,A3=17,LOW=0,HIGH=1,OUTPUT=1,INPUT_PULLUP=2;
constexpr int SPI_MODE0=0,MSBFIRST=0,BLEWrite=1,BLENotify=2;
uint32_t clockMs=0;
int pins[20]{}, hz=0;
void tone(int,int value){hz=value;}
void noTone(int){hz=0;}
void digitalWrite(int pin,int value){pins[pin]=value;}
int digitalRead(int pin){return pins[pin];}
int analogRead(int pin){return pins[pin];}
void pinMode(int,int){}
void analogReadResolution(int){}
uint32_t millis(){return clockMs;}
constexpr uint32_t RNG_CONFIG_DERCEN_Msk=1;
struct FakeRng {
  uint32_t CONFIG=0, INTENSET=0, SHORTS=0, EVENTS_VALRDY=0, VALUE=1;
  uint32_t TASKS_START=0, TASKS_STOP=0;
  int available=8;
} rng;
auto *const NRF_RNG=&rng;
void delay(unsigned long ms){
  clockMs+=ms;
  if (rng.TASKS_START && !rng.TASKS_STOP && rng.available>0) {
    --rng.available;
    rng.EVENTS_VALRDY=1;
  }
}
struct SPISettings { SPISettings(int,int,int){} };
struct { void beginTransaction(SPISettings){} void endTransaction(){} void transfer(void*,int){} } SPI;
void startPanel(){}
void lcdCommand(int,const uint8_t* =nullptr,int=0){}
struct { bool available(){return false;} int read(){return 0;} void begin(int){} } Serial1;
struct {
  bool online=true;
  bool begin(){return true;}
  bool connected(){return online;}
  void disconnect(){online=false;}
  int advertisements=0;
  bool advertiseOK=true;
  void poll(){} bool advertise(){++advertisements;return advertiseOK;} void setLocalName(const char*){}
  template<class T> void setAdvertisedService(T&){}
  template<class T> void addService(T&){}
} BLE;
struct BLECharacteristic {
  Bytes input;
  std::vector<Bytes> out;
  bool subscribedNow=true, pending=false;
  BLECharacteristic(const char*,int,int,bool){}
  bool subscribed(){return subscribedNow;}
  bool written(){bool result=pending;pending=false;return result;}
  int valueLength(){return input.size();}
  const uint8_t* value(){return input.data();}
  int writeValue(const uint8_t *p,int n){out.emplace_back(p,p+n);return 1;}
};
struct BLEService { BLEService(const char*){} void addCharacteristic(BLECharacteristic&){} };
struct {
  float acc=0;
  bool begin(){return true;}
  bool accelerationAvailable(){return true;}
  bool readAcceleration(float &a,float &b,float &c){a=acc;b=0;c=1;return true;}
} IMU;
const char* readDHT(float &t,float &h){t=24;h=60;return "OK";}
#include "game.h"

void writeCommand(Bytes packet) {
  game::commands.input=packet; game::commands.pending=true; game::link();
}
void advance(int ms){clockMs+=ms;game::tick();}
void press(){
  pins[5]=0; advance(15); advance(35); advance(60);
  pins[5]=1; advance(15); advance(35);
}
void move(int axis,int extreme){
  pins[axis]=extreme; advance(15); advance(50);
  pins[axis]=512; advance(15);
}
void rmc(trail::Walk &w,const char *body,uint32_t ms,bool good=true){
  uint8_t sum=0;
  for (const char *p=body;*p;++p) sum^=*p;
  char sentence[100];
  snprintf(sentence,sizeof sentence,"$%s*%02X\r\n",body,good?sum:sum^1);
  for (char *p=sentence;*p;++p) w.byteIn(*p,ms);
}
Bytes rows(int from, int count) {
  auto first=reinterpret_cast<const uint8_t*>(&screen::pixels)+from*screen::width*2;
  return Bytes(first,first+count*screen::width*2);
}

void testWalkDisplay(){
  using trail::Location;
  trail::Walk w;
  const char *inside="GPRMC,120000.00,A,3734.9200,N,12700.6000,E,0,0,010101,,,A";
  const char *outside="GPRMC,120002.00,A,3736.0000,N,12700.6000,E,0,0,010101,,,A";
  const char *noFix="GPRMC,120003.00,V,,,,,,,010101,,,N";
  assert(w.begin(7));
  screen::walkInfo(w,0,true);
  auto missing=rows(86,34), zero=rows(120,19);
  assert(w.location(0)==Location::NoData);
  rmc(w,noFix,500);
  screen::walkInfo(w,500,false);
  auto searching=rows(86,34);
  assert(w.location(500)==Location::NoFix && missing!=searching);
  rmc(w,inside,1000);
  screen::walkInfo(w,1000,false);
  auto campus=rows(86,34);
  assert(w.location(1000)==Location::Campus && !w.duration && campus!=searching);
  rmc(w,inside,2000);
  rmc(w,"GPRMC,120001.00,A,3734.9200,N,12700.6000,E,0,0,010101,,,A",3000);
  screen::walkInfo(w,3000,false);
  auto second=rows(120,19);
  assert(w.duration==1000 && second!=zero);
  rmc(w,outside,4000);
  screen::walkInfo(w,4000,false);
  assert(w.location(4000)==Location::Outside && rows(86,34)!=campus);
  assert(!w.previous && w.duration==1000 && rows(120,19)==second);
  rmc(w,inside,5000,false);
  assert(w.location(6500)==Location::Outside);
  screen::walkInfo(w,6501,false);
  assert(w.location(6501)==Location::NoData && rows(86,34)==missing);
  rmc(w,noFix,7000);
  screen::walkInfo(w,7000,false);
  assert(rows(86,34)==searching && rows(120,19)==second);
  rmc(w,inside,8000);
  screen::walkInfo(w,8000,false);
  assert(rows(86,34)==campus && w.duration==1000);
  w.duration=65536UL*60000-1;
  screen::walkInfo(w,8000,false);
  assert(rows(120,19)!=second);
  w.pending=true;
  assert(w.acknowledge(7));
  assert(w.begin(8));
  screen::walkInfo(w,8000,false);
  assert(rows(120,19)==zero);
  rmc(w,inside,UINT32_MAX-500);
  assert(w.location(500)==Location::Campus && w.location(2000)==Location::NoData);
}

void testGps(){
  trail::Walk w;
  assert(w.begin(5));
  const char *a="GPRMC,235959.00,A,3734.9200,N,12700.6000,E,0,0,010101,,,A";
  const char *b="GNRMC,000000.00,A,3734.9200,N,12700.6000,E,0,0,020101,,,A";
  rmc(w,a,1000,false); assert(!w.seen);
  rmc(w,a,1000); rmc(w,b,2000); assert(w.duration==1000);
  rmc(w,b,3000); assert(w.duration==1000);
  rmc(w,"GPRMC,000001.00,V,,,,,,,020101,,,N",3000);
  assert(!w.fixed && !w.previous);
  rmc(w,a,5000);rmc(w,b,8000);assert(w.duration==1000);
  assert(!trail::inside({0,0}));
  w.pending=true; assert(!w.acknowledge(6) && w.pending);
  assert(w.acknowledge(5) && w.acknowledge(5) && !w.begin(5));
}

void testWalkSeed(){
  for (int samples : {0,7,8}) {
    rng=FakeRng{};
    rng.available=samples;
    rng.VALUE=samples==8?0:1;
    auto start=millis();
    assert(game::firstWalkId()==0);
    assert(millis()-start<=32 && rng.TASKS_STOP && !rng.CONFIG && !rng.EVENTS_VALRDY);
  }
  rng=FakeRng{};
  rng.INTENSET=1;
  assert(!game::firstWalkId() && !rng.TASKS_START);
  rng=FakeRng{};
}

void testDHT(){
  uint8_t samples[dht11::frameBytes]{};
  float t=-1,h=-1;
  assert(!strcmp(dht11::decode(samples,t,h),"NO_RESPONSE"));
  memset(samples,0xff,sizeof samples);
  assert(!strcmp(dht11::decode(samples,t,h),"NO_RESPONSE"));
  auto frame=[&](int humidity,int checksum,int bits) {
    memset(samples,0,sizeof samples);
    int position=0;
    auto signal=[&](bool high,int us) {
      for (int i=0;i<us;i+=2,++position) {
        assert(position<int(sizeof(samples)*8));
        if (high) samples[position/8]|=0x80>>(position%8);
      }
    };
    signal(false,12);signal(true,24);signal(false,80);signal(true,80);
    int data[5]={humidity,0,24,7,checksum};
    for (int i=0;i<bits;++i) {
      signal(false,50);
      signal(true,(data[i/8] & (0x80>>(i%8)))?70:26);
    }
    if (bits==40) { signal(false,50);signal(true,150); }
    return dht11::decode(samples,t,h);
  };
  assert(!strcmp(frame(42,73,40),"OK") && fabs(t-24.7f)<0.01f && h==42);
  assert(!strcmp(frame(42,73,39),"TIMEOUT"));
  assert(!strcmp(frame(42,72,40),"CHECKSUM"));
  assert(!strcmp(frame(101,132,40),"RANGE"));
  assert(fabs(t-24.7f)<0.01f && h==42);
}

int main(){
  using namespace game;
  testDHT();
  testGps();
  testWalkDisplay();
  testWalkSeed();
  pins[5]=1; pins[A0]=pins[A1]=512; begin();
  assert(nextWalkId==0x0101010101010101ULL && rng.TASKS_STOP);
  rng=FakeRng{};
  rng.available=0; // No RNG access is allowed after boot.
  Bytes initial={1,0,0,0,2,1,70,60,50,0}, effect={2,0,0,0,1,3,1,1};
  walks.subscribedNow=false;
  writeCommand(initial);assert(!ready);
  walks.subscribedNow=true;
  writeCommand(effect);assert(!action && events.out.empty());
  auto blank=rows(112,28);
  writeCommand(initial);assert(ready && events.out.back()==Bytes({1,0,4,1,0,0,0,0}));
  writeCommand(effect); assert(action && !pins[7] && hz==1000);
  assert(events.out.back()==Bytes({2,0,5,2,0,0,0}));
  writeCommand(effect); assert(events.out.size()==2);
  for(int i=0;i<3;++i) advance(160);
  assert(events.out.size()==2);
  advance(160);assert(!action && pins[7] && !hz && events.out.back()[7]==0);
  writeCommand(effect);assert(!action && !hz && events.out.back()[7]==0);
  effect[6]=2;writeCommand(effect);assert(!action && events.out.back()[7]==1);
  writeCommand({3,0,0,0,1,9,2,1});assert(events.out.back()[7]==1);
  advance(2300); auto env=events.out.back();
  assert(Bytes(env.begin()+2,env.end())==Bytes({1,240,0,88,2}));
  IMU.acc=1;advance(40);assert(events.out.back()[2]==2);
  press();assert(characters);
  move(A0,1000);press();assert(requested==2 && events.out.back()[3]==7);
  writeCommand({4,0,0,0,2,2,29,60,100,0});
  assert(!requested && state[0]==2 && animation()==2);
  move(A1,0);press();assert(events.out.back()[3]==4);
  writeCommand({5,0,0,0,2,2,30,60,100,1});
  assert(animation()==4);press();assert(events.out.back()[3]==5);
  writeCommand({6,0,0,0,2,3,70,60,50,0});
  move(A1,0);move(A1,0);press();assert(status);
  auto stats=rows(86,53);
  rmc(walk,"GPRMC,120003.00,V,,,,,,,010101,,,N",millis());
  advance(20); assert(rows(86,53)==stats);
  press();assert(!status && rows(86,53)!=stats);
  assert(spriteTop()==64 && rows(112,28)==blank);
  move(A1,1000);move(A1,1000);
  assert(options().items[selection]==Walk && !walk.active());
  advance(2700); assert(rows(112,28)==blank);
  uint64_t first=nextWalkId;
  auto walkMenu=rows(140,20);
  nextWalkId=0;
  dirty=true;
  press(); assert(!walk.active() && !nextWalkId && rows(140,20)!=walkMenu);
  move(A1,1000); assert(options().items[selection]==Status);
  move(A1,0); assert(options().items[selection]==Walk);
  advance(2300); assert(events.out.back()[2]==1 && !rng.TASKS_START);
  nextWalkId=first;
  dirty=true; advance(20); assert(rows(140,20)==walkMenu);
  press();assert(walk.active() && spriteTop()==36);
  const auto checkWalkStart = [&]() {
    const auto &menu=events.out[events.out.size()-2], &progress=events.out.back();
    assert(walk.id==first && menu[2]==3 && menu[3]==Walk);
    assert(progress.size()==16 && progress[2]==6 && progress[15]==0);
    assert(!memcmp(progress.data()+3,&first,8));
  };
  checkWalkStart();
  auto gpsInfo=rows(86,53);
  assert(rows(112,28)!=blank);
  auto walkFrame=frame;
  advance(200); assert(rows(86,53)==gpsInfo);
  assert(frame!=walkFrame);
  advance(2300); assert(events.out.back()[2]==1 && !rng.TASKS_START);
  BLE.online=false;advance(50);
  assert(walk.active() && rows(86,53)==gpsInfo);
  const int ads=BLE.advertisements;
  BLE.advertiseOK=false;
  advance(500); assert(BLE.advertisements==ads && !ready);
  advance(500); assert(BLE.advertisements==ads+1);
  BLE.advertiseOK=true;
  advance(1000); assert(BLE.advertisements==ads+2);
  advance(1000); assert(BLE.advertisements==ads+2 && walk.active() && walk.id==first);
  BLE.online=true;advance(50);
  writeCommand({7,0,0,0,2,3,70,60,50,0});
  checkWalkStart();
  assert(events.out[events.out.size()-3][2]==4);
  // No new commands for over three minutes. Keep the same walk and session.
  const auto liveConnection=connection;
  for (int i=0;i<90;++i) {
    const auto sent=events.out.size();
    advance(2200);
    assert(events.out.size()==sent+2 && events.out[sent][2]==6 && events.out.back()[2]==1);
    assert(BLE.online && ready && connection==liveConnection);
    assert(BLE.advertisements==ads+2 && walk.id==first);
  }
  BLE.online=false;advance(50);
  press();assert(walk.pending && walks.out.empty());
  assert(spriteTop()==64 && rows(112,28)==blank);
  rmc(walk,"GPRMC,120005.00,V,,,,,,,010101,,,N",millis());
  advance(200); assert(rows(112,28)==blank);
  BLE.online=true;advance(50);assert(walks.out.empty());
  writeCommand({8,0,0,0,2,3,70,60,50,0});
  assert(events.out.back()[2]==4);
  assert(walks.out.size()==1 && walks.out.back().size()==12);
  advance(5001);assert(walks.out.size()==2 && walks.out[0]==walks.out[1]);
  writeCommand({9,0,0,0,3,1,1,1,1,1,1,1,1});
  assert(!walk.pending && events.out.back()[7]==0 && rows(112,28)==blank);
  move(A1,1000);move(A1,1000);press();
  assert(walk.active() && walk.id==first+1 && !rng.TASKS_START);
  press(); assert(walk.pending && walks.out.size()==3);
  writeCommand({10,0,0,0,3,2,1,1,1,1,1,1,1});
  assert(!walk.pending && !walk.active() && !rng.TASKS_START);
  writeCommand({11,0,0,0,2,2,30,60,100,0});
  assert(animation()==0);
  writeCommand({12,0,0,0,1,6,22,3}); // play, purple, fast, happy
  assert(action && animation()==6 && hz==1600);
  int red=pins[6];
  assert(pins[7] && pins[6]!=pins[A3]);
  advance(2);
  assert(pins[7] && pins[6]!=pins[A3] && pins[6]!=red);
  advance(160);assert(!hz && pins[6] && pins[7] && pins[A3]);
  advance(160);assert(hz==2400 && pins[6]!=pins[A3]);
  advance(160);advance(160);
  assert(!action && !hz && animation()==0 && events.out.back()[7]==0);
  writeCommand({13,0,0,0,1,5,11,4}); // refuse, blue, slow
  assert(animation()==5 && !pins[A3] && hz==1400);
  advance(160);assert(!pins[A3] && hz==700);
  advance(160);assert(pins[A3] && !hz);
  advance(160);advance(160);assert(!action);
  writeCommand({14,0,0,0,1,5,24,0});assert(!action && events.out.back()[7]==1);
  writeCommand({15,0,0,0,1,5,0,5});assert(!action && events.out.back()[7]==1);
  // A happy reaction uses two notes.
  writeCommand({16,0,0,0,2,1,83,90,50,0});
  advance(1200);
  writeCommand({17,0,0,0,1,1,9,3}); // happy, green, slow
  assert(action && animation()==1 && !pins[7] && hz==1600);
  advance(160);assert(!hz && !pins[7]);
  advance(160);assert(hz==2400 && pins[7]);
  advance(160);assert(!hz);
  advance(160);assert(!action && !hz && events.out.back()[2]==4 && events.out.back()[7]==0);
  writeCommand({18,0,0,0,2,1,83,90,50,1});
  writeCommand({19,0,0,0,4});
  assert(!walk.active() && events.out.back()[7]==1);
  writeCommand({20,0,0,0,2,1,83,90,50,0});
  writeCommand({21,0,0,0,4});
  assert(walk.active() && walk.id==first+2 && events.out.back()[2]==6);
  writeCommand({21,0,0,0,4});
  assert(walk.id==first+2 && events.out.back()[7]==0);
  writeCommand({22,0,0,0,5,2,1,1,1,1,1,1,1});
  assert(walk.active() && events.out.back()[7]==1);
  walk.duration=65536000;
  advance(10);
  const auto &progress=events.out.back();
  assert(progress.size()==16 && progress[2]==6 && progress[11]==0 && progress[12]==0 &&
         progress[13]==1 && progress[14]==0);
  writeCommand({23,0,0,0,5,3,1,1,1,1,1,1,1});
  assert(walk.pending && !walk.active() && events.out.back()[7]==0);
  writeCommand({24,0,0,0,3,3,1,1,1,1,1,1,1});
  assert(!walk.pending && !walk.active());
  writeCommand({25,0,0,0,6});
  assert(playWaiting && !action && !hz && animation()==6 && events.out.back()[7]==0);
  const auto started=playAt;
  advance(1500);
  writeCommand({25,0,0,0,6});
  assert(playAt==started && !hz);
  clockMs=playAt+4999;
  advance(0);assert(playWaiting && !hz);
  advance(0);assert(!playWaiting && !hz && animation()==0 && pins[6] && pins[A3]);
  writeCommand({26,0,0,0,6});
  IMU.acc+=1; advance(40);
  assert(!playWaiting && events.out.back()==Bytes({uint8_t(seq),uint8_t(seq>>8),7,26,0,0,0}));
  auto count=events.out.size();
  IMU.acc-=1; advance(40);
  assert(!hz && count==events.out.size());
  writeCommand({27,0,0,0,1,1,22,3});
  assert(action && animation()==1 && hz==1600);
  for (int i=0;i<4;i++) advance(160);
  assert(!action && !hz && events.out.back()[7]==0);
  writeCommand({28,0,0,0,2,1,83,95,50,1});
  writeCommand({29,0,0,0,6});
  assert(!playWaiting && events.out.back()[7]==1);
  writeCommand({30,0,0,0,2,1,83,95,50,0});
  nextWalkId=UINT64_MAX;
  confirm(Walk,millis());
  assert(walk.id==UINT64_MAX && nextWalkId==1);
  walks.subscribedNow=false; advance(1); advance(15001);
  assert(!BLE.online && !ready);
  advance(1);
  const int beforeWrap=BLE.advertisements;
  clockMs=UINT32_MAX-500;
  advance(0); assert(BLE.advertisements==beforeWrap+1);
  advance(1000); assert(BLE.advertisements==beforeWrap+1);
  advance(14000); assert(BLE.advertisements==beforeWrap+2 && walk.active());
  puts("Nano game host checks passed");
}
