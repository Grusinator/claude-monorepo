#include "fence_logic.h"

using namespace proto;

static const float OUTWARD_TREND_M = -0.8f;  // over ~4 s  (≈0.2 m/s toward the line)
static const float INWARD_TREND_M = 0.5f;
static const uint32_t TURNBACK_TIMEOUT_MS = 10000;
static const uint32_t OUTSIDE_ESCAPE_MS = 60000;
static const uint32_t NO_FIX_STATE_MS = 30000;
static const uint8_t RETURN_FIXES = 3;

void FenceLogic::reset() {
  state_ = ST_NO_FENCE;
  have_d_ = false;
  hist_n_ = hist_head_ = 0;
  outward_ = inward_ = false;
  audio_active_ms_ = 0;
  outside_since_ms_ = 0;
  bad_fix_since_ms_ = 0;
  pulses_event_ = 0;
  return_count_ = 0;
  gnss_lost_reported_ = false;
  escape_event_pending_ = false;
}

void FenceLogic::clearEscape() {
  if (state_ == ST_ESCAPED) state_ = ST_NEAR;
  pulses_event_ = 0;
  return_count_ = 0;
  outside_since_ms_ = 0;
  escape_event_pending_ = false;
}

bool FenceLogic::needsContinuousGnss(const CollarConfig& cfg) const {
  if (state_ == ST_NEAR || state_ == ST_WARNING || state_ == ST_ESCAPED) return true;
  return have_d_ && d_ema_ < cfg.near_dist_m;
}

void FenceLogic::pushHistory(uint32_t ms, float d) {
  hist_ms_[hist_head_] = ms;
  hist_d_[hist_head_] = d;
  hist_head_ = (hist_head_ + 1) % HIST;
  if (hist_n_ < HIST) hist_n_++;
}

float FenceLogic::trend(uint32_t now) const {
  // Compare the newest smoothed distance with the sample closest to 4 s ago (between 2.5 and 8 s).
  if (hist_n_ < 2) return 0;
  const uint8_t newest = (hist_head_ + HIST - 1) % HIST;
  float best_err = 1e9f;
  int best = -1;
  for (uint8_t k = 1; k < hist_n_; k++) {
    const uint8_t idx = (newest + HIST - k) % HIST;
    const uint32_t age = now - hist_ms_[idx];
    if (age < 2500 || age > 8000) continue;
    const float err = age > 4000 ? (float)(age - 4000) : (float)(4000 - age);
    if (err < best_err) { best_err = err; best = idx; }
  }
  if (best < 0) return 0;
  return hist_d_[newest] - hist_d_[best];
}

uint16_t FenceLogic::pitchFor(float d, float warn) {
  float frac = (warn - d) / warn;  // 0 at the start of the zone, 1 at the line
  if (frac < 0) frac = 0;
  if (frac > 1) frac = 1;
  return (uint16_t)(600 + frac * 2600);  // 600 Hz -> 3200 Hz
}

void FenceLogic::onPulseDelivered(uint8_t max_per_event, LogicOutput& out) {
  pulses_event_++;
  audio_active_ms_ = 0;  // a fresh full warning is required before any further pulse
  out.event = EV_PULSE;
  out.event_arg = pulses_event_;
  if (pulses_event_ >= max_per_event) {
    state_ = ST_ESCAPED;
    return_count_ = 0;
    out.audio_on = false;
    escape_event_pending_ = true;  // EV_ESCAPED goes out with the next fix (one event per output)
  }
}

void FenceLogic::onFix(const FixInfo& fix, const Geofence& fence, const CollarConfig& cfg,
                       LogicOutput& out) {
  out = LogicOutput();
  const uint32_t now = fix.ms;
  const uint32_t dt = last_fix_ms_ ? now - last_fix_ms_ : 1000;
  last_fix_ms_ = now;

  if (!fence.valid()) {
    state_ = ST_NO_FENCE;
    have_d_ = false;
    return;
  }

  const bool good = fix.valid && fix.sats >= GNSS_MIN_SATS && fix.hacc_dm <= cfg.max_hacc_dm;
  if (!good) {
    // Never act on a poor position: silence, abandon any warning.
    if (!bad_fix_since_ms_) bad_fix_since_ms_ = now;
    if (state_ == ST_WARNING) state_ = ST_NEAR;
    if (now - bad_fix_since_ms_ > NO_FIX_STATE_MS && state_ != ST_ESCAPED) {
      state_ = ST_NO_FIX;
      if (!gnss_lost_reported_) {
        gnss_lost_reported_ = true;
        out.event = EV_GNSS_LOST;
      }
    }
    outward_ = inward_ = false;
    return;
  }
  bad_fix_since_ms_ = 0;
  gnss_lost_reported_ = false;

  const float d_raw = fence.signedDistanceM(fix.lat, fix.lon);
  // Reset smoothing after a gap so a stale value can't fake a trend.
  if (!have_d_ || dt > 10000) {
    d_ema_ = d_raw;
    hist_n_ = 0;
  } else {
    d_ema_ = 0.5f * d_raw + 0.5f * d_ema_;
  }
  have_d_ = true;
  pushHistory(now, d_ema_);
  const float tr = trend(now);
  outward_ = tr < OUTWARD_TREND_M;
  inward_ = tr > INWARD_TREND_M;
  const float d = d_ema_;
  const float warn = cfg.warn_dist_m;

  // ---- escaped: silent, wait for a clear return
  if (state_ == ST_ESCAPED) {
    if (escape_event_pending_) {
      // first fix after the last allowed pulse: announce once
      escape_event_pending_ = false;
      out.event = EV_ESCAPED;
      out.event_arg = 1;
      return;
    }
    if (d > warn) {
      if (++return_count_ >= RETURN_FIXES) {
        state_ = d > cfg.near_dist_m ? ST_SAFE : ST_NEAR;
        pulses_event_ = 0;
        return_count_ = 0;
        outside_since_ms_ = 0;
        out.event = EV_RETURNED;
      }
    } else {
      return_count_ = 0;
    }
    return;
  }

  // ---- far outside: escape, never stimulate
  if (d < -STIM_OUTSIDE_LIMIT_M) {
    state_ = ST_ESCAPED;
    return_count_ = 0;
    outside_since_ms_ = now;
    out.event = EV_ESCAPED;
    out.event_arg = 0;
    return;
  }

  // ---- standing just outside without a warning (e.g. pushed through): escape after 60 s
  if (d < 0 && state_ != ST_WARNING) {
    if (!outside_since_ms_) outside_since_ms_ = now;
    if (now - outside_since_ms_ > OUTSIDE_ESCAPE_MS) {
      state_ = ST_ESCAPED;
      return_count_ = 0;
      out.event = EV_ESCAPED;
      out.event_arg = 2;
      return;
    }
  } else if (d >= 0) {
    outside_since_ms_ = 0;
  }

  if (state_ == ST_WARNING) {
    if (outward_) {
      last_outward_ms_ = now;
      audio_active_ms_ += dt > 2000 ? 2000 : dt;
      out.audio_on = true;
      out.audio_hz = pitchFor(d, warn);
      if (audio_active_ms_ >= cfg.min_audio_ms && d <= (float)cfg.pulse_dist_m) {
        out.request_pulse = true;
      }
    } else {
      // standing or turning: tone pauses; leave the warning after a while or once clearly back
      out.audio_on = false;
      const bool back = inward_ && d > warn;
      if (back || now - last_outward_ms_ > TURNBACK_TIMEOUT_MS || d > warn + 3.0f) {
        state_ = d > cfg.near_dist_m ? ST_SAFE : ST_NEAR;
        out.event = EV_TURNED_BACK;
      }
    }
    return;
  }

  // ---- SAFE / NEAR / NO_FIX / NO_FENCE
  if (d <= warn && d >= 0 && outward_) {
    state_ = ST_WARNING;
    audio_active_ms_ = 0;
    pulses_event_ = 0;
    last_outward_ms_ = now;
    out.audio_on = true;
    out.audio_hz = pitchFor(d, warn);
    out.event = EV_WARNING_START;
    return;
  }
  state_ = d > cfg.near_dist_m ? ST_SAFE : ST_NEAR;
}
