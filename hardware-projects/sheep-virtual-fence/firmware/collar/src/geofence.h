// Polygon geofence with signed distance (+ inside, - outside) in metres.
// Uses a local equirectangular projection around the first vertex: error < 0.1 % for
// pastures up to several km, far below GNSS error. Mirror: server/flockfence/geo.py
#pragma once
#include <stdint.h>
#include "../config.h"

struct LatLonE7 {
  int32_t lat;  // degrees * 1e7
  int32_t lon;
};

class Geofence {
 public:
  // Returns false (and clears) if fewer than 3 or more than MAX_FENCE_VERTICES vertices.
  bool set(const LatLonE7* verts, uint8_t n);
  void clear() { n_ = 0; }
  bool valid() const { return n_ >= 3; }
  uint8_t count() const { return n_; }
  const LatLonE7& vertex(uint8_t i) const { return v_[i]; }

  // Signed distance to the boundary in metres: positive inside, negative outside.
  float signedDistanceM(int32_t lat_e7, int32_t lon_e7) const;

 private:
  void project(int32_t lat_e7, int32_t lon_e7, float& x, float& y) const;
  LatLonE7 v_[MAX_FENCE_VERTICES];
  float x_[MAX_FENCE_VERTICES];
  float y_[MAX_FENCE_VERTICES];
  uint8_t n_ = 0;
  float kx_ = 0;  // metres per 1e-7 degree of longitude at origin latitude
  float ky_ = 0;  // metres per 1e-7 degree of latitude
};
