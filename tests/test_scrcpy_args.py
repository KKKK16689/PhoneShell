from app.core.scrcpy_runner import (
    ScrcpyOptions,
    ScrcpyRunner,
    is_wireless_serial,
    recording_command,
    stream_profile,
)


def test_window_command_contains_geometry_and_borderless() -> None:
    options = ScrcpyOptions(
        serial="SERIAL",
        window_title="PhoneShell-SERIAL",
        width=420,
        height=900,
        x=12,
        y=34,
        audio=False,
    )
    command = ScrcpyRunner(options).build_command()
    assert command[0].endswith("scrcpy.exe") or command[0].endswith("scrcpy")
    assert "--window-borderless" in command
    assert command[command.index("--window-width") + 1] == "420"
    assert command[command.index("--window-height") + 1] == "900"
    assert command[command.index("--window-x") + 1] == "12"
    assert command[command.index("--window-y") + 1] == "34"
    assert "--no-audio" in command


def test_window_command_audio_and_on_top() -> None:
    options = ScrcpyOptions(
        serial="SERIAL",
        window_title="PhoneShell-SERIAL",
        width=420,
        height=900,
        audio=True,
        always_on_top=True,
    )
    command = ScrcpyRunner(options).build_command()
    assert "--no-audio" not in command
    assert "--always-on-top" in command


def test_recording_command_is_headless() -> None:
    command = recording_command("SERIAL", "out.mp4")
    assert "--no-window" in command
    assert "--no-control" in command
    assert command[command.index("--record") + 1] == "out.mp4"
    assert command[command.index("--record-format") + 1] == "mp4"


def test_wireless_serial_detection() -> None:
    assert is_wireless_serial("192.168.1.20:5555")
    assert is_wireless_serial("adb-10AF6A09GB001GK-hpNC78._adb-tls-connect._tcp")
    assert not is_wireless_serial("V2463A")


def test_stream_profile_limits_wireless() -> None:
    assert stream_profile("192.168.1.20:5555", 1600, 60, "12M", True) == (
        1024,
        60,
        "4M",
        False,
    )


def test_stream_profile_keeps_usb_quality() -> None:
    assert stream_profile("V2463A", 1920, 60, "16M", True) == (1920, 60, "16M", True)
    assert stream_profile("V2463A", 1600, 60, "12M", True) == (1600, 60, "12M", True)


def test_runner_last_error_prefers_error_line() -> None:
    runner = ScrcpyRunner(
        ScrcpyOptions(serial="S", window_title="PhoneShell-S", width=400, height=800)
    )
    runner._stderr_lines.extend([
        "INFO: scrcpy 5.0.1",
        "ERROR: Could not find any ADB device",
        "Server disconnected",
    ])
    assert runner.last_error() == "ERROR: Could not find any ADB device"
