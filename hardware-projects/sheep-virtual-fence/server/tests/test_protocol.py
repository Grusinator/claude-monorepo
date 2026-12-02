import pytest

from flockfence import protocol as P

KEY = bytes(32)


# verifies: REQ-RF-03
def test_device_key_derivation_is_deterministic_and_distinct():
    m = bytes(range(32))
    assert P.derive_device_key(m, 1) == P.derive_device_key(m, 1)
    assert P.derive_device_key(m, 1) != P.derive_device_key(m, 2)
    assert len(P.derive_device_key(m, 1)) == 32


# verifies: REQ-FUN-05
def test_status_roundtrip_and_frame_size():
    st = P.Status(55.6201234, 11.8512345, 1.8, -3.4, 3912, -5, 11, P.State.WARNING, 0x85, 7, 3, 12, 1, 300, 42)
    payload = st.encode()
    assert len(payload) == 30
    frame = P.seal(KEY, P.MsgType.UP_STATUS, 101, 5, P.DIR_UP, payload)
    assert len(frame) == 8 + 30 + 16  # matches tools/power_budget.py frame size
    fr = P.unseal(KEY, P.DIR_UP, frame)
    assert (fr.type, fr.device_id, fr.counter) == (P.MsgType.UP_STATUS, 101, 5)
    back = P.Status.decode(fr.payload)
    assert back.lat == pytest.approx(55.6201234)
    assert back.dist_m == pytest.approx(-3.4)
    assert back.temp_c == -5
    assert "fix" in back.flag_names and "learning" in back.flag_names


# verifies: REQ-FUN-05
def test_unknown_distance_encodes_sentinel():
    st = P.Status(0, 0, 0, None, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    assert P.Status.decode(st.encode()).dist_m is None


# verifies: REQ-RF-03
def test_tamper_and_wrong_direction_rejected():
    frame = bytearray(P.seal(KEY, P.MsgType.UP_EVENT, 7, 1, P.DIR_UP,
                             P.EventMsg(P.Event.PULSE, 1, 55.0, 11.0, 1.0, 3900).encode()))
    with pytest.raises(P.ProtocolError):
        P.unseal(KEY, P.DIR_DOWN, bytes(frame))  # direction is part of the nonce
    frame[3] ^= 0x01  # header is authenticated (device id)
    with pytest.raises(P.ProtocolError):
        P.unseal(KEY, P.DIR_UP, bytes(frame))


# verifies: REQ-SAF-05 REQ-FUN-05
def test_config_roundtrip_and_clamp():
    cfg = P.CollarConfig(cfg_ver=9, stim_enabled=True, learning_mode=False, pulse_ms=5000,
                         max_pulses_event=10, max_pulses_day=99, min_audio_ms=100)
    cfg.clamp()
    assert (cfg.pulse_ms, cfg.max_pulses_event, cfg.max_pulses_day, cfg.min_audio_ms) == (1000, 3, 20, 3000)
    enc = cfg.encode(P.DL_FLAG_MORE)
    assert len(enc) == 21
    flags, back = P.CollarConfig.decode(enc)
    assert flags == P.DL_FLAG_MORE and back.to_dict() == cfg.to_dict()


# verifies: REQ-FUN-04
def test_fence_chunks_cover_all_vertices():
    verts = [(55.0 + i * 1e-4, 11.0 + (i % 5) * 1e-4) for i in range(30)]
    count = P.fence_chunk_count(len(verts))
    assert count == 3
    got = []
    for i in range(count):
        enc = P.encode_fence_chunk(42, verts, i)
        assert len(enc) + 8 + 16 <= P.MAX_FRAME
        ch = P.decode_fence_chunk(enc)
        assert (ch.fence_ver, ch.idx, ch.count, ch.total) == (42, i, 3, 30)
        got += ch.vertices
    assert [tuple(round(x, 7) for x in v) for v in got] == [tuple(round(x, 7) for x in v) for v in verts]


# verifies: REQ-RF-02
def test_airtime_matches_semtech_reference():
    # SF9/125k/CR4/5, 54 bytes: ~349 ms (Semtech LoRa calculator)
    assert P.lora_airtime_ms(54) == pytest.approx(349, abs=3)
