from app.core.adb import Device, _parse_wm_size, is_connect_success, is_pair_success


def test_parse_wm_size_prefers_override() -> None:
    output = "Physical size: 1440x3168\nOverride size: 1080x2400\n"
    assert _parse_wm_size(output, "Physical size") == (1440, 3168)
    assert _parse_wm_size(output, "Override size") == (1080, 2400)


def test_parse_wm_size_missing() -> None:
    assert _parse_wm_size("Physical size: 1440x3168", "Override size") is None


def test_device_display_name_and_online() -> None:
    device = Device(serial="ABC123", state="device", model="iQOO_Neo_10_Pro_Plus")
    assert device.online is True
    assert device.display_name == "iQOO Neo 10 Pro Plus"

    unauthorized = Device(serial="ABC123", state="unauthorized")
    assert unauthorized.online is False
    assert unauthorized.display_name == "ABC123"


def test_adb_connect_and_pair_output_validation() -> None:
    assert is_connect_success("connected to 192.168.1.20:5555") is True
    assert is_connect_success("already connected to 192.168.1.20:5555") is True
    assert is_connect_success("failed to connect to '192.168.1.20:5555': Connection refused") is False
    assert is_connect_success("cannot connect to 192.168.1.20:5555: (10061)") is False
    assert is_connect_success("") is False

    assert is_pair_success("Successfully paired to 192.168.1.20:37123 [guid=abc]") is True
    assert is_pair_success("Failed: Unable to start pairing client.") is False
    assert is_pair_success("") is False
