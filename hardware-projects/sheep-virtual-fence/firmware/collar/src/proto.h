// FlockFence radio protocol v1. Spec: docs/14-radio-protocol.md. Mirror: server/flockfence/protocol.py
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace proto {

constexpr uint8_t VERSION = 0xF1;
constexpr size_t HEADER_LEN = 8;
constexpr size_t TAG_LEN = 16;
constexpr size_t MAX_FRAME = 255;
constexpr size_t MAX_PAYLOAD = MAX_FRAME - HEADER_LEN - TAG_LEN;

constexpr uint8_t DIR_UP = 0;
constexpr uint8_t DIR_DOWN = 1;

enum MsgType : uint8_t {
  UP_STATUS = 0x01,
  UP_EVENT = 0x02,
  UP_HELLO = 0x03,
  UP_PULL = 0x05,
  DN_ACK = 0x81,
  DN_CONFIG = 0x82,
  DN_FENCE_CHUNK = 0x83,
  DN_COMMAND = 0x84,
};

constexpr uint8_t DL_FLAG_MORE = 0x01;
constexpr uint8_t CFG_FLAG_STIM = 0x01;
constexpr uint8_t CFG_FLAG_LEARNING = 0x02;
constexpr uint8_t FENCE_VERTS_PER_CHUNK = 12;
constexpr int16_t DIST_UNKNOWN = -32768;

enum EventCode : uint8_t {
  EV_WARNING_START = 1,
  EV_TURNED_BACK = 2,
  EV_PULSE = 3,
  EV_ESCAPED = 4,
  EV_RETURNED = 5,
  EV_LOW_BATTERY = 6,
  EV_GNSS_LOST = 7,
  EV_STIM_INHIBITED = 9,
  EV_FENCE_APPLIED = 10,
  EV_CONFIG_APPLIED = 11,
};

enum Command : uint8_t {
  CMD_LOCATE = 1,
  CMD_DISARM = 2,
  CMD_REARM = 3,
  CMD_REBOOT = 4,
  CMD_CLEAR_ESCAPE = 6,
  CMD_TEST_TONE = 7,
};

enum CollarState : uint8_t {
  ST_NO_FENCE = 0,
  ST_SAFE = 1,
  ST_NEAR = 2,
  ST_WARNING = 3,
  ST_ESCAPED = 4,
  ST_NO_FIX = 5,
  ST_HIBERNATE = 6,
};

// Little-endian byte writer / reader with overflow tracking.
struct Writer {
  uint8_t* buf;
  size_t cap;
  size_t len = 0;
  bool ok = true;
  Writer(uint8_t* b, size_t c) : buf(b), cap(c) {}
  void u8(uint8_t v) { if (len + 1 > cap) { ok = false; return; } buf[len++] = v; }
  void u16(uint16_t v) { u8(v & 0xFF); u8(v >> 8); }
  void i16(int16_t v) { u16((uint16_t)v); }
  void u32(uint32_t v) { u16(v & 0xFFFF); u16(v >> 16); }
  void i32(int32_t v) { u32((uint32_t)v); }
  void i8(int8_t v) { u8((uint8_t)v); }
};

struct Reader {
  const uint8_t* buf;
  size_t len;
  size_t pos = 0;
  bool ok = true;
  Reader(const uint8_t* b, size_t l) : buf(b), len(l) {}
  uint8_t u8() { if (pos + 1 > len) { ok = false; return 0; } return buf[pos++]; }
  uint16_t u16() { uint16_t lo = u8(); return lo | ((uint16_t)u8() << 8); }
  int16_t i16() { return (int16_t)u16(); }
  uint32_t u32() { uint32_t lo = u16(); return lo | ((uint32_t)u16() << 16); }
  int32_t i32() { return (int32_t)u32(); }
};

// Encrypt+authenticate payload into a frame. Returns frame length, 0 on error.
size_t seal(const uint8_t key[32], uint8_t type, uint16_t device_id, uint32_t counter, uint8_t dir,
            const uint8_t* payload, size_t plen, uint8_t* out, size_t out_cap);

// Verify+decrypt. Returns true if the tag is valid. Payload buffer must hold MAX_PAYLOAD bytes.
bool unseal(const uint8_t key[32], uint8_t dir, const uint8_t* frame, size_t flen, uint8_t& type,
          uint16_t& device_id, uint32_t& counter, uint8_t* payload, size_t& plen);

}  // namespace proto
