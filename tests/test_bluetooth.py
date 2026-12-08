from app.core.bluetooth import (
    BluetoothDevice,
    match_phone,
    name_matches,
    normalize_name,
    parse_mdns_endpoints,
    select_endpoint,
    split_endpoint,
)


def test_normalize_name_ignores_spaces_and_case() -> None:
    assert normalize_name("K的iQOO Neo10 Pro+") == "k的iqooneo10pro"
    assert normalize_name("iQOO Neo 10 Pro+") == "iqooneo10pro"


def test_name_matches_prefix_and_punctuation() -> None:
    assert name_matches("K的iQOO Neo10 Pro+", "iQOO Neo 10 Pro+")
    assert not name_matches("KGRTF25", "iQOO Neo 10 Pro+")


def test_match_phone_uses_known_model() -> None:
    devices = [
        BluetoothDevice("KGRTF25", connected=True),
        BluetoothDevice("K的iQOO Neo10 Pro+", connected=True),
    ]
    phone = match_phone(devices, ["iQOO Neo 10 Pro+"])
    assert phone is not None
    assert phone.name == "K的iQOO Neo10 Pro+"


def test_match_phone_ignores_headset() -> None:
    devices = [
        BluetoothDevice("KGRTF25", connected=True),
        BluetoothDevice("联想thinkplus-GM2 pro", connected=True),
    ]
    assert match_phone(devices, []) is None


def test_match_phone_single_phone_hint() -> None:
    assert match_phone([BluetoothDevice("K的iQOO Neo10 Pro+", connected=True)], []) is not None
    assert match_phone([BluetoothDevice("K的iQOO Neo10 Pro+", connected=False)], []) is None


def test_select_endpoint_prefers_matching_name() -> None:
    endpoints = {
        "iqooneo10pro": "192.168.1.20:5555",
        "pixel9": "192.168.1.30:5555",
    }
    assert select_endpoint(endpoints, "192.168.1.99:5555", "K的iQOO Neo10 Pro+") == "192.168.1.20:5555"


def test_select_endpoint_falls_back_to_last() -> None:
    assert select_endpoint({}, "192.168.1.99:5555", "unknown") == "192.168.1.99:5555"


def test_parse_mdns_endpoints() -> None:
    lines = [
        "adb-ABC._adb-tls-connect._tcp.    192.168.1.20:37123",
        "adb-ABC._adb-tls-pairing._tcp.     192.168.1.20:38000",
        "adb-XYZ._adb-tls-connect._tcp.     192.168.1.21:40000",
    ]
    assert parse_mdns_endpoints(lines) == ["192.168.1.20:37123", "192.168.1.21:40000"]


def test_split_endpoint() -> None:
    assert split_endpoint("192.168.1.20:5555") == ("192.168.1.20", 5555)
    assert split_endpoint("192.168.1.20") is None
