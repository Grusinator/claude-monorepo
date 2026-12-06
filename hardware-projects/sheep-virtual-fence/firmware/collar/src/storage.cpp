#include "storage.h"

#include <Adafruit_LittleFS.h>
#include <Arduino.h>
#include <InternalFileSystem.h>

using namespace Adafruit_LittleFS_Namespace;

static const uint32_t MAGIC_CFG = 0x46434647;    // "FCFG"
static const uint32_t MAGIC_FENCE = 0x46464E43;  // "FFNC"
static const uint32_t MAGIC_STATE = 0x46535454;  // "FSTT"
static const uint32_t MAGIC_STIM = 0x4653544D;   // "FSTM"

static uint32_t crc32(const uint8_t* p, size_t n) {
  uint32_t c = 0xFFFFFFFF;
  while (n--) {
    c ^= *p++;
    for (int k = 0; k < 8; k++) c = (c >> 1) ^ (0xEDB88320 & (-(int32_t)(c & 1)));
  }
  return ~c;
}

// File layout: magic u32 | len u32 | data | crc32(data)
static bool writeBlob(const char* path, uint32_t magic, const void* data, uint32_t len) {
  InternalFS.remove(path);
  File f(InternalFS);
  if (!f.open(path, FILE_O_WRITE)) return false;
  const uint32_t crc = crc32((const uint8_t*)data, len);
  bool ok = f.write((const uint8_t*)&magic, 4) == 4 && f.write((const uint8_t*)&len, 4) == 4 &&
            f.write((const uint8_t*)data, len) == len && f.write((const uint8_t*)&crc, 4) == 4;
  f.close();
  return ok;
}

static bool readBlob(const char* path, uint32_t magic, void* data, uint32_t len) {
  File f(InternalFS);
  if (!f.open(path, FILE_O_READ)) return false;
  uint32_t m = 0, l = 0, crc = 0;
  bool ok = f.read(&m, 4) == 4 && m == magic && f.read(&l, 4) == 4 && l == len &&
            f.read(data, len) == (int)len && f.read(&crc, 4) == 4 &&
            crc == crc32((const uint8_t*)data, len);
  f.close();
  return ok;
}

namespace storage {

bool begin() { return InternalFS.begin(); }

bool loadConfig(CollarConfig& cfg) {
  CollarConfig tmp;
  if (!readBlob("/cfg.bin", MAGIC_CFG, &tmp, sizeof(tmp))) return false;
  tmp.clamp();
  cfg = tmp;
  return true;
}

bool saveConfig(const CollarConfig& cfg) { return writeBlob("/cfg.bin", MAGIC_CFG, &cfg, sizeof(cfg)); }

struct FenceBlob {
  uint16_t ver;
  uint8_t n;
  LatLonE7 v[MAX_FENCE_VERTICES];
};

bool loadFence(Geofence& fence, uint16_t& fence_ver) {
  static FenceBlob b;
  if (!readBlob("/fence.bin", MAGIC_FENCE, &b, sizeof(b))) return false;
  if (!fence.set(b.v, b.n)) return false;
  fence_ver = b.ver;
  return true;
}

bool saveFence(const Geofence& fence, uint16_t fence_ver) {
  static FenceBlob b;
  memset(&b, 0, sizeof(b));
  b.ver = fence_ver;
  b.n = fence.count();
  for (uint8_t i = 0; i < b.n; i++) b.v[i] = fence.vertex(i);
  return writeBlob("/fence.bin", MAGIC_FENCE, &b, sizeof(b));
}

bool loadState(PersistState& st) { return readBlob("/state.bin", MAGIC_STATE, &st, sizeof(st)); }

bool saveState(const PersistState& st) { return writeBlob("/state.bin", MAGIC_STATE, &st, sizeof(st)); }

bool loadStim(StimState& st) { return readBlob("/stim.bin", MAGIC_STIM, &st, sizeof(st)); }

bool saveStim(const StimState& st) { return writeBlob("/stim.bin", MAGIC_STIM, &st, sizeof(st)); }

void factoryReset() {
  InternalFS.remove("/cfg.bin");
  InternalFS.remove("/fence.bin");
  // keep /state.bin: the counter must never go backwards
}

}  // namespace storage
