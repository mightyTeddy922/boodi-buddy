#pragma once
#include <stdint.h>
#include <string.h>

namespace wire {
enum Code : uint8_t { Action=1, State=2, WalkAck=3, WalkStart=4, WalkFinish=5, PlayWait=6 };
struct Packet {
  uint8_t bytes[20]{};
  uint8_t size=0;
  uint32_t id() const {
    uint32_t value;
    memcpy(&value,bytes,4);
    return value;
  }
  bool operator==(const Packet &other) const {
    return size==other.size && !memcmp(bytes,other.bytes,size);
  }
  bool valid() const {
    const uint8_t *p=bytes;
    switch (bytes[4]) {
      case State: return size==10 && p[5]>=1 && p[5]<=3 && p[6]<=100 && p[7]<=100 &&
                         p[8]<=100 && p[9]<=1;
      case Action: return size==8 && p[5]<=7 && p[6]<=23 && p[7]<=4;
      case WalkAck: case WalkFinish: return size==13 && session()!=0;
      case PlayWait: case WalkStart: return size==5;
      default: return false;
    }
  }
  uint64_t session() const {
    uint64_t value;
    memcpy(&value,bytes+5,8);
    return value;
  }
};

enum Decision { Ignore, Execute, Success, Failure };
struct History {
  struct Entry { Packet packet; bool success; } recent[8]{};
  uint8_t index=0;
  Packet current{};
  bool busy=false;
  Decision accept(const Packet &p) {
    if (p.size<4) return Ignore;
    for (const auto &e:recent) {
      if (e.packet.size && p.id()==e.packet.id())
        return e.success && p==e.packet?Success:Failure;
    }
    if (busy) return p.id()==current.id() && !(p==current)?Failure:Ignore;
    if (current.size && p.id()<=current.id()) return Failure;
    current=p;
    busy=true;
    return Execute;
  }
  void finish(bool ok) {
    recent[index]={current,ok};
    index=(index+1)%8;
    busy=false;
  }
};
} // namespace wire
