// Persistent storage on the nRF52 internal flash (LittleFS): config, fence, counters.
#pragma once
#include <stdint.h>

#include "geofence.h"
#include "settings.h"

// Stimulus counters survive a reboot, so a crash loop cannot reset the daily limit (FMEA F3).
struct StimState {
  uint32_t day = 0;      // unix day the count belongs to
  uint16_t today = 0;    // pulses delivered that day
};

struct PersistState {
  uint32_t counter_reserve = 0;  // uplink counter may be used up to this value
  bool disarmed = false;
};

namespace storage {
bool begin();
bool loadConfig(CollarConfig& cfg);
bool saveConfig(const CollarConfig& cfg);
bool loadFence(Geofence& fence, uint16_t& fence_ver);
bool saveFence(const Geofence& fence, uint16_t fence_ver);
bool loadState(PersistState& st);
bool saveState(const PersistState& st);
bool loadStim(StimState& st);
bool saveStim(const StimState& st);
void factoryReset();
}  // namespace storage
