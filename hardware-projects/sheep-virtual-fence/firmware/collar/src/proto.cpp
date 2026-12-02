#include "proto.h"

#include <ChaChaPoly.h>  // "Crypto" library by Rhys Weatherley
#include <string.h>

namespace proto {

static void make_nonce(uint16_t device_id, uint8_t dir, uint32_t counter, uint8_t nonce[12]) {
  memset(nonce, 0, 12);
  nonce[0] = device_id & 0xFF;
  nonce[1] = device_id >> 8;
  nonce[2] = dir;
  nonce[3] = 0;
  nonce[4] = counter & 0xFF;
  nonce[5] = (counter >> 8) & 0xFF;
  nonce[6] = (counter >> 16) & 0xFF;
  nonce[7] = (counter >> 24) & 0xFF;
}

size_t seal(const uint8_t key[32], uint8_t type, uint16_t device_id, uint32_t counter, uint8_t dir,
            const uint8_t* payload, size_t plen, uint8_t* out, size_t out_cap) {
  const size_t total = HEADER_LEN + plen + TAG_LEN;
  if (plen > MAX_PAYLOAD || total > out_cap) return 0;

  Writer w(out, out_cap);
  w.u8(VERSION);
  w.u8(type);
  w.u16(device_id);
  w.u32(counter);

  uint8_t nonce[12];
  make_nonce(device_id, dir, counter, nonce);

  ChaChaPoly aead;
  aead.setKey(key, 32);
  aead.setIV(nonce, 12);
  aead.addAuthData(out, HEADER_LEN);
  aead.encrypt(out + HEADER_LEN, payload, plen);
  aead.computeTag(out + HEADER_LEN + plen, TAG_LEN);
  aead.clear();
  return total;
}

bool unseal(const uint8_t key[32], uint8_t dir, const uint8_t* frame, size_t flen, uint8_t& type,
          uint16_t& device_id, uint32_t& counter, uint8_t* payload, size_t& plen) {
  if (flen < HEADER_LEN + TAG_LEN || flen > MAX_FRAME) return false;
  Reader r(frame, flen);
  if (r.u8() != VERSION) return false;
  type = r.u8();
  device_id = r.u16();
  counter = r.u32();
  plen = flen - HEADER_LEN - TAG_LEN;

  uint8_t nonce[12];
  make_nonce(device_id, dir, counter, nonce);

  ChaChaPoly aead;
  aead.setKey(key, 32);
  aead.setIV(nonce, 12);
  aead.addAuthData(frame, HEADER_LEN);
  aead.decrypt(payload, frame + HEADER_LEN, plen);
  bool ok = aead.checkTag(frame + HEADER_LEN + plen, TAG_LEN);
  aead.clear();
  if (!ok) memset(payload, 0, plen);
  return ok;
}

}  // namespace proto
