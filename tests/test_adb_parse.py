from app.core.adb import Device, _parse_wm_size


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
