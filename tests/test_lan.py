import json

from acbridge.core.lan import handshake, state
from acbridge.core.lan.client import print_start_payload


def test_sign_matches_reference_formula():
    import hashlib
    md5 = lambda t: hashlib.md5(t.encode()).hexdigest()  # noqa: E731
    tok = "a" * 16 + "b" * 16
    assert handshake.sign(tok, "1700000000000", "abcdef") == md5(md5("a" * 16) + "1700000000000" + "abcdef")


def test_aes_round_trip_and_bad_padding():
    tok, iv = "0123456789abcdef" * 2, "fedcba9876543210"
    blob = handshake.encrypt(tok, iv, json.dumps({"username": "u"}).encode())
    assert json.loads(handshake.decrypt(tok, iv, blob)) == {"username": "u"}
    try:
        handshake.decrypt(tok, iv, blob[:-1])
    except handshake.HandshakeError as e:
        assert e.code == "decrypt_failed"
    else:
        raise AssertionError("expected HandshakeError")


def test_upload_target_uses_printer_address_only():
    path = handshake.upload_target({"fileUploadurl": "http://evil.example:80/gcode_upload?s=1"}, "192.168.1.5")
    assert "evil" not in str(path)


def test_state_print_lifecycle():
    st = state.PrinterStatus()
    state.apply(st, "info", {"data": {"state": "free", "version": "2.7.0.0", "features": {"auto_leveling_support": 1}}})
    assert st.online and st.state == "idle" and st.firmware == "2.7.0.0" and st.features["auto_leveling_support"]
    state.apply(st, "print", {"action": "start", "state": "preheating", "data": {"progress": 0}})
    assert st.state == "printing" and st.preparing
    state.apply(st, "print", {"action": "report", "state": "printing", "data": {"progress": 40, "remain_time": 30}})
    assert st.progress == 40 and st.remaining_s == 1800
    state.apply(st, "print", {"action": "stop", "state": "stoped", "code": 10111, "msg": "abnormal"})
    assert st.state == "error" and st.last_code == 10111


def test_start_payload_shape():
    p = print_start_payload("a.gcode", 10, "x", {"use_ams": False, "ams_box_mapping": []},
                            {"auto_leveling": True, "timelapse": False})
    assert p["filename"] == "a.gcode" and p["filepath"] == "/" and p["filetype"] == 1
    assert p["task_settings"]["auto_leveling"] in (1, True)
