#pragma once
#include "walk.h"
#include "commands.h"
#include "screen.h"
#ifdef BOODI_MOCK_WALK
#include "mock_walk.h"
#endif

void outputWait(unsigned long ms) { delay(ms); } // Only used before BLE starts.

namespace game {
#define BOODI_SUFFIX "-92bc-45d8-a923-045ddf66a91a"
#ifdef BOODI_MOCK_WALK
BLEService service("f3d23f00" BOODI_SUFFIX);
#else
BLEService service("f3d23000" BOODI_SUFFIX);
#endif
BLECharacteristic events("f3d23001" BOODI_SUFFIX,BLENotify,20,false);
BLECharacteristic commands("f3d23002" BOODI_SUFFIX,BLEWrite,20,false);
BLECharacteristic walks("f3d23003" BOODI_SUFFIX,BLENotify,20,false);
wire::History history;
trail::Walk walk;
uint64_t nextWalkId=0;
bool imuOK=false, bleOK=false, connected=false, ready=false, dirty=true;
uint16_t seq=0;
uint32_t connection=0, actionConnection=0, walkSent=0, requestAt=0;
uint8_t state[5]={}; // pet, satiety, happiness, energy, sleeping
uint8_t requested=0, selection=0, frame=0;
uint32_t frameAt=0;
bool characters=false, status=false, action=false, walkSentOnce=false;
constexpr uint32_t frameMs=160, playWaitMs=5000;
bool playWaiting=false;
uint32_t playAt=0, playId=0;
enum Option : uint8_t { Feed=1, Walk=2, Status=3, Sleep=4, Wake=5, Boogi=6, Nyangi=7,
                        Sangjji=8, Back=9, Finish=10, Choose=11, Waiting=12 };
const uint8_t labelFor[]={0,0,1,2,3,4,7,8,9,5,6,17,18};
const uint8_t home[]={Choose,Feed,Walk,Status,Sleep}, pets[]={Boogi,Nyangi,Sangjji,Back},
              offline[]={Walk,Status}, settling[]={Feed,Status}, asleep[]={Wake},
              onWalk[]={Finish}, goBack[]={Back}, waiting[]={Waiting};
struct Menu { const uint8_t *items; int size; };
Menu options() {
  if (requested) return {waiting,1};
  if (characters) return {pets,4};
  if (walk.active()) return {onWalk,1};
  if (status) return {goBack,1};
  if (state[4]) return {asleep,1};
  if (walk.pending) return {settling,2};
  if (!state[0]) return {offline,2};
  if (ready) return {home,5};
  return {home+1,4};
}

void pollGPS() {
#ifdef BOODI_MOCK_WALK
  mock_walk::poll(walk,millis());
#else
  for (int i=0;i<128 && Serial1.available();++i) walk.byteIn(Serial1.read(),millis());
#endif
}

uint8_t animation() {
  if (action) return history.current.bytes[5];
  if (playWaiting) return 6;
  if (state[4]) return 4;
  if (walk.active()) return 7;
  return state[1]<30?2:0;
}

int spriteTop() { return walk.active()?36:64; }

void render() {
  using namespace screen;
  Menu menu=options();
  if (selection>=menu.size) selection=0;
  uint8_t choice=menu.items[selection];
  box(0,0,128,140,paper);
  if (menu.items==home) label(17,3,2,choice==Choose);
  label(state[0]?6+state[0]:13,menu.items==home?68:6,2);
  label(!ready?15:walk.pending?16:14,6,19);
  if (walk.pending && !ready) label(16,68,19);
#ifdef BOODI_MOCK_WALK
  if (!walk.pending || ready) label(caption::Mock,88,19,true);
#endif
  box(0,140,128,20,ink);
  if (choice==Walk && !nextWalkId) label(caption::WalkError,6,143,true);
  else if (choice!=Choose) label(labelFor[choice],6,143,true);
  if (status && !action) {
    if (!state[0]) label(13,6,42);
    else for (int i=0;i<3;++i) {
      int y=37+i*34;
      label(10+i,6,y);
      box(6,y+14,116,5,panel);
      box(6,y+14,116*state[i+1]/100,5,bars[i]);
    }
  } else {
    sprite(state[0],animation(),frame,spriteTop());
    if (walk.active()) walkInfo(walk,millis(),true);
  }
  for (int y=0;y<160;y+=16) {
    flush(y,16);
    pollGPS();
  }
  dirty=false;
}

bool notify(uint8_t type, const void *payload, size_t size) {
  if (!connected || !events.subscribed()) return false;
  uint8_t b[20]={};
  ++seq;
  memcpy(b,&seq,2); b[2]=type;
  if (size) memcpy(b+3,payload,size);
  return events.writeValue(b,3+size)!=0;
}

void ack(uint32_t id, bool ok) {
  uint8_t b[5];
  memcpy(b,&id,4); b[4]=ok?0:1;
  notify(4,b,5);
}

bool sendMenu(uint8_t item) {
  return ready && notify(3,&item,1);
}

// Run once before BLE owns the RNG. Never wait for entropy in the input loop.
uint64_t firstWalkId() {
  if (NRF_RNG->INTENSET || NRF_RNG->SHORTS) return 0;
  const uint32_t config=NRF_RNG->CONFIG;
  NRF_RNG->CONFIG=config | RNG_CONFIG_DERCEN_Msk;
  NRF_RNG->EVENTS_VALRDY=0;
  NRF_RNG->TASKS_START=1;
  uint64_t id=0;
  size_t bytes=0;
  for (int attempt=0;attempt<32 && bytes<sizeof(id);++attempt) {
    delay(1);
    if (!NRF_RNG->EVENTS_VALRDY) continue;
    id=(id<<8) | uint8_t(NRF_RNG->VALUE);
    ++bytes;
    NRF_RNG->EVENTS_VALRDY=0;
  }
  NRF_RNG->TASKS_STOP=1;
  NRF_RNG->EVENTS_VALRDY=0;
  NRF_RNG->CONFIG=config;
  return bytes==sizeof(id)?id:0;
}

void confirm(uint8_t item, uint32_t now) {
  switch (item) {
    case Back: characters=status=false; break;
    case Choose: characters=true; break;
    case Boogi: case Nyangi: case Sangjji:
      if (!sendMenu(item)) return;
      characters=false; requested=item-5; requestAt=now; break;
    case Waiting: return;
    case Status: status=true; sendMenu(item); break;
    case Walk:
      if (!walk.begin(nextWalkId)) return;
      if (++nextWalkId==0) nextWalkId=1;
      sendMenu(item); break;
    case Finish: walk.pending=true; walkSentOnce=false; break;
    default: sendMenu(item); return;
  }
  selection=0; dirty=true;
}

void pollInputs(uint32_t now) {
  static bool latched=false, candidate=false, pressed=false;
  static uint32_t changed=0, lastRead=0;
  if (now-lastRead<10) return;
  lastRead=now;
  int x=analogRead(A0), y=analogRead(A1);
  int direction=y<240?-1:y>780?1:x<240?-1:x>780?1:0;
  Menu menu=options();
  if (x>350 && x<680 && y>350 && y<680) latched=false;
  if (!playWaiting && direction && !latched) {
    selection=(selection+direction+menu.size)%menu.size;
    latched=true; dirty=true;
  }
  bool down=digitalRead(5)==LOW;
  if (down!=candidate) { candidate=down; changed=now; }
  if (now-changed>=30 && pressed!=candidate) {
    pressed=candidate;
    if (!playWaiting && pressed && selection<menu.size) confirm(menu.items[selection],now);
  }
}

void light(uint8_t id);

void endPlayWait() {
  if (!playWaiting) return;
  playWaiting=false;
  light(0);
  dirty=true;
}

void sensors(uint32_t now) {
  static uint32_t dhtAt=0, imuAt=0, shakeAt=0;
  static bool previous=false;
  static float x=0,y=0,z=0;
  if (imuOK && now-imuAt>=35 && IMU.accelerationAvailable()) {
    imuAt=now;
    float a,b,c;
    if (IMU.readAcceleration(a,b,c)) {
      float dx=a-x,dy=b-y,dz=c-z;
      if (ready && previous && dx*dx+dy*dy+dz*dz>=0.49f) {
        if (playWaiting && now-playAt<playWaitMs) {
          if (notify(7,&playId,4)) {
            endPlayWait();
            shakeAt=now;
          }
        } else if (now-shakeAt>=2000) {
          notify(2,nullptr,0);
          shakeAt=now;
        }
      }
      x=a;y=b;z=c;previous=true;
    } else previous=false;
  }
  if (ready && now-dhtAt>=2200) {
    dhtAt=now;
    float temp,humidity;
    if (!strcmp(readDHT(temp,humidity),"OK")) {
      int16_t values[]={int16_t(lroundf(temp*10)),int16_t(lroundf(humidity*10))};
      notify(1,values,4);
    }
  }
}

// LED id = color + 8 * pattern. Multiplex mixed colors one channel at a time.
void light(uint8_t id) {
  constexpr uint8_t channels[][3]={
    {0,0,0},{7,0,0},{6,0,0},{A3,0,0},{6,7,0},{7,A3,0},{6,A3,0},{6,7,A3}
  };
  static uint8_t phase=0;
  uint8_t color=id%8, pattern=id/8;
  if ((pattern==1 && frame>=2) || (pattern==2 && (frame&1))) color=0;
  if (phase>=3 || !channels[color][phase]) phase=0;
  uint8_t pin=channels[color][phase++];
  digitalWrite(6,HIGH); digitalWrite(7,HIGH); digitalWrite(A3,HIGH);
  if (pin) digitalWrite(pin,LOW);
}

void silence() {
  noTone(3); pinMode(3,OUTPUT); digitalWrite(3,LOW);
}

void playFrame(uint8_t sound) {
  constexpr uint16_t notes[][4]={
    {0,0,0,0}, {1000,2000,3000,0}, {1200,1200,0,0},
    {1600,0,2400,0}, {1400,700,0,0}
  };
  uint16_t hz=notes[sound][frame];
  if (hz) tone(3,hz);
  else silence();
}

void animate(uint32_t now) {
  if (playWaiting && now-playAt>=playWaitMs) endPlayWait();
  if (now-frameAt<frameMs) {
    if (playWaiting) light(22);
    if (action && history.current.bytes[6]%8>=4) light(history.current.bytes[6]);
    return;
  }
  frameAt=now;
  frame=(frame+1)%4;
  if (playWaiting) light(22);
  if (action) {
    if (frame) {
      light(history.current.bytes[6]);
      playFrame(history.current.bytes[7]);
    } else {
      light(0);
      silence();
      action=false;
      history.finish(true);
      if (ready && connection==actionConnection) ack(history.current.id(),true);
      dirty=true;
    }
  }
  if (!dirty && state[0] && (!status || action)) {
    screen::sprite(state[0],animation(),frame,spriteTop());
    screen::flush(spriteTop(),48,40,48);
  }
}

void receive() {
  if (!commands.written() || !connected) return;
  int length=commands.valueLength();
  if (length<4 || length>20) return;
  wire::Packet packet;
  packet.size=length;
  memcpy(packet.bytes,commands.value(),length);
  const uint8_t *p=packet.bytes;
  if (!ready && !(p[4]==wire::State && packet.valid())) return;
  wire::Decision decision=history.accept(packet);
  if (decision==wire::Ignore) return;
  if (decision!=wire::Execute) {
    if (ready) ack(packet.id(),decision==wire::Success);
    return;
  }
  bool ok=packet.valid();
  if (ok && p[4]==wire::PlayWait) {
    ok=ready && !action && !playWaiting && options().items==home;
    if (ok) {
      playId=packet.id();
      playWaiting=true;
      frame=0;
      silence();
      render();
      light(22);
      playAt=frameAt=millis();
    }
  } else if (ok) endPlayWait();
  if (ok && p[4]==wire::WalkStart) {
    // Use exactly the LCD menu entry, including the normal WALK notification.
    ok=ready && !action && options().items==home && nextWalkId;
    if (ok) {
      confirm(Walk,millis());
      ok=walk.active();
    }
  }
  if (ok && p[4]==wire::WalkFinish) {
    ok=ready && walk.active() && packet.session()==walk.id;
    if (ok) confirm(Finish,millis());
  }
  if (ok && p[4]==wire::Action) {
    action=true; actionConnection=connection;
    frame=0; dirty=true;
    render();
    light(p[6]);
    playFrame(p[7]);
    frameAt=millis();
    notify(5,p,4); // ACTION_STARTED only after the first frame. EXEC_ACK stays at the end.
    return;
  }
  const bool resumeWalk=ok && p[4]==wire::State && !ready && walk.active();
  if (ok && p[4]==wire::State) {
    const uint8_t *before=options().items;
    memcpy(state,p+5,5);
    if (requested==state[0] || !ready) requested=0;
    if (state[4]) characters=false;
    ready=true;
    if (options().items!=before) selection=0;
    frame=0;
    render();
    frameAt=millis();
  } else if (ok && p[4]==wire::WalkAck) {
    ok=walk.acknowledge(packet.session());
    if (ok) { selection=0; dirty=true; }
  }
  history.finish(ok);
  ack(packet.id(),ok);
  if (resumeWalk) sendMenu(Walk);
}

// Report the LCD zone and accumulated campus time without sending coordinates.
void walkProgress(uint32_t now) {
  static uint64_t lastId=0;
  static uint32_t lastConnection=0, sentAt=0;
  static uint32_t lastSeconds=0;
  static uint8_t lastZone=0;
  if (!ready || !walk.active()) return;
  const auto loc=walk.location(now);
  const uint8_t zone=loc==trail::Location::Campus?1:loc==trail::Location::Outside?2:
                     loc==trail::Location::NoFix?3:0;
  const uint32_t seconds=walk.duration/1000;
  if (lastId==walk.id && lastConnection==connection && seconds==lastSeconds &&
      zone==lastZone && now-sentAt<2000) return;
  uint8_t payload[13];
  memcpy(payload,&walk.id,8);
  memcpy(payload+8,&seconds,4);
  payload[12]=zone;
  if (notify(6,payload,sizeof(payload))) {
    lastId=walk.id; lastConnection=connection; sentAt=now;
    lastSeconds=seconds; lastZone=zone;
  }
}

void link() {
  if (!bleOK) return;
  BLE.poll();
  // A central may vanish between connecting and completing both subscriptions.
  // Reopen advertising without rebooting or dropping the local walk.
  static bool linked=false;
  static uint32_t linkAt=0, advertisedAt=0;
  static bool retryAdvertising=false;
  bool active=BLE.connected();
  if (active!=linked) {
    linked=active;
    linkAt=advertisedAt=millis();
    // ArduinoBLE normally restarts advertising itself on disconnect. Give
    // it a moment to reconnect, then rebuild the advertisement if still idle.
    retryAdvertising=!active;
  }
  if (!active && millis()-advertisedAt>=(retryAdvertising?1000u:15000u)) {
    retryAdvertising=!BLE.advertise();
    advertisedAt=millis();
  }
  bool both=active && events.subscribed() && walks.subscribed();
  if (connected!=both) {
    linkAt=millis();
    endPlayWait();
    connected=both; ++connection;
    ready=false; characters=false; selection=0; walkSentOnce=false; dirty=true;
  }
  receive();
  if (!ready) {
    if (active && millis()-linkAt>=15000) {
      BLE.disconnect();
      linkAt=millis();
    }
    return;
  }
  uint32_t now=millis();
  walkProgress(now);
  if (requested && now-requestAt>=5000) {
    BLE.disconnect(); requestAt=now; return;
  }
  if (walk.pending && (!walkSentOnce || now-walkSent>=5000)) {
    uint8_t b[12];
    walk.summary(b);
    walks.writeValue(b,sizeof(b));
    walkSent=now; walkSentOnce=true;
  }
}

void begin() {
  nextWalkId=firstWalkId();
#ifndef BOODI_MOCK_WALK
  Serial1.begin(9600);
#endif
  pinMode(5,INPUT_PULLUP);
  pinMode(3,OUTPUT); digitalWrite(3,LOW);
  pinMode(6,OUTPUT); pinMode(7,OUTPUT); pinMode(A3,OUTPUT);
  light(0);
  analogReadResolution(10);
  imuOK=IMU.begin();
  screen::init();
  render();
  bleOK=BLE.begin();
  if (!bleOK) return;
#ifdef BOODI_MOCK_WALK
  BLE.setLocalName("BOODI-M");
#else
  BLE.setLocalName("BOODI-12");
#endif
  BLE.setAdvertisedService(service);
  service.addCharacteristic(events);
  service.addCharacteristic(commands);
  service.addCharacteristic(walks);
  BLE.addService(service);
  BLE.advertise();
}

void tick() {
  pollGPS();
  link();
  animate(millis());
  pollInputs(millis());
  sensors(millis());
  if (dirty) render();
  else if (walk.active()) screen::walkInfo(walk,millis(),false);
  delay(1);
}
} // namespace game
