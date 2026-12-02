// Virtual-fence decision logic (audio cue -> pulse -> escape). Hardware independent.
// Mirror used by the simulator and unit tests: server/flockfence/collar_logic.py
#pragma once
#include <stdint.h>

#include "geofence.h"
#include "proto.h"
#include "settings.h"

struct FixInfo {
  bool valid;         // receiver reports gnssFixOK and 3D fix
  int32_t lat, lon;   // 1e-7 deg
  uint16_t hacc_dm;
  uint8_t sats;
  uint32_t ms;        // millis() when the fix was taken
};

struct LogicOutput {
  bool audio_on = false;
  uint16_t audio_hz = 0;
  bool request_pulse = false;
  uint8_t event = 0;       // proto::EventCode or 0
  uint8_t event_arg = 0;
};

class FenceLogic {
 public:
  void reset();
  // Call for every GNSS solution (good or bad).
  void onFix(const FixInfo& fix, const Geofence& fence, const CollarConfig& cfg, LogicOutput& out);
  // Call when the stimulus module actually delivered / refused a requested pulse.
  void onPulseDelivered(uint8_t max_per_event, LogicOutput& out);
  void clearEscape();

  proto::CollarState state() const { return state_; }
  float distanceM() const { return d_ema_; }
  bool distanceKnown() const { return have_d_; }
  bool moving() const { return outward_ || inward_; }
  uint8_t pulsesThisEvent() const { return pulses_event_; }
  // True while the logic needs 1 Hz positions.
  bool needsContinuousGnss(const CollarConfig& cfg) const;

 private:
  static constexpr uint8_t HIST = 12;
  void pushHistory(uint32_t ms, float d);
  float trend(uint32_t now) const;  // change of smoothed distance over ~4 s (m), <0 = outward
  static uint16_t pitchFor(float d, float warn);

  proto::CollarState state_ = proto::ST_NO_FENCE;
  bool have_d_ = false;
  float d_ema_ = 0;
  uint32_t hist_ms_[HIST] = {0};
  float hist_d_[HIST] = {0};
  uint8_t hist_n_ = 0, hist_head_ = 0;
  bool outward_ = false, inward_ = false;

  uint32_t last_fix_ms_ = 0;
  uint32_t last_outward_ms_ = 0;
  uint32_t audio_active_ms_ = 0;
  uint32_t outside_since_ms_ = 0;
  uint32_t bad_fix_since_ms_ = 0;
  uint8_t pulses_event_ = 0;
  uint8_t return_count_ = 0;
  bool gnss_lost_reported_ = false;
  bool escape_event_pending_ = false;
};
