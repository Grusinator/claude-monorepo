#include "geofence.h"

#include <math.h>

static const double EARTH_R_M = 6371008.8;
static const double DEG2RAD = 0.017453292519943295;

bool Geofence::set(const LatLonE7* verts, uint8_t n) {
  if (n < 3 || n > MAX_FENCE_VERTICES) {
    n_ = 0;
    return false;
  }
  const double m_per_deg = EARTH_R_M * DEG2RAD;
  const double lat0 = verts[0].lat * 1e-7 * DEG2RAD;
  ky_ = (float)(m_per_deg * 1e-7);
  kx_ = (float)(m_per_deg * 1e-7 * cos(lat0));
  n_ = n;
  for (uint8_t i = 0; i < n; i++) {
    v_[i] = verts[i];
    project(verts[i].lat, verts[i].lon, x_[i], y_[i]);
  }
  return true;
}

void Geofence::project(int32_t lat_e7, int32_t lon_e7, float& x, float& y) const {
  // Integer deltas keep full precision; float only sees small numbers.
  x = (float)(lon_e7 - v_[0].lon) * kx_;
  y = (float)(lat_e7 - v_[0].lat) * ky_;
}

float Geofence::signedDistanceM(int32_t lat_e7, int32_t lon_e7) const {
  if (!valid()) return 0;
  float px, py;
  project(lat_e7, lon_e7, px, py);

  bool inside = false;
  float best2 = 3.0e38f;
  for (uint8_t i = 0, j = n_ - 1; i < n_; j = i++) {
    const float xi = x_[i], yi = y_[i], xj = x_[j], yj = y_[j];
    // even-odd ray casting
    if (((yi > py) != (yj > py)) && (px < (xj - xi) * (py - yi) / (yj - yi) + xi)) inside = !inside;
    // distance to segment j->i
    const float dx = xi - xj, dy = yi - yj;
    const float len2 = dx * dx + dy * dy;
    float t = len2 > 0 ? ((px - xj) * dx + (py - yj) * dy) / len2 : 0;
    t = t < 0 ? 0 : (t > 1 ? 1 : t);
    const float cx = xj + t * dx - px, cy = yj + t * dy - py;
    const float d2 = cx * cx + cy * cy;
    if (d2 < best2) best2 = d2;
  }
  const float d = sqrtf(best2);
  return inside ? d : -d;
}
