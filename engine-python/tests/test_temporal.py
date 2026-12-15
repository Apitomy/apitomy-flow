import pytest

from apitomy_flow.temporal import Duration, EventLookback, Instant, LookbackMode


@pytest.mark.parametrize(
    ("text", "nanos"),
    [
        ("PT0S", 0),
        ("PT0.5S", 500_000_000),
        ("P1D", 86_400 * 10**9),
        ("p1dt2h3m4.000000005s", (86_400 + 7_200 + 180 + 4) * 10**9 + 5),
        ("-PT1S", -(10**9)),
        ("PT-0.5S", -500_000_000),
        ("-PT-1H", 3_600 * 10**9),
        ("+PT1M", 60 * 10**9),
        ("PT1,25S", 1_250_000_000),
        ("PT-1.5S", -1_500_000_000),
        ("P-1DT1H", (-86_400 + 3_600) * 10**9),
        ("PT1.S", 10**9),
    ],
)
def test_duration_parse(text: str, nanos: int) -> None:
    assert Duration.parse(text).total_nanoseconds == nanos


@pytest.mark.parametrize(
    "text",
    ["", "P", "PT", "1D", "P1H", "PT1D", "PT1.0000000001S", "P1.5D", "PT1.5H", "P1DT", "PTS", "PT 1S", "P1W"],
)
def test_duration_malformed(text: str) -> None:
    with pytest.raises(ValueError):
        Duration.parse(text)


@pytest.mark.parametrize(
    ("nanos", "text"),
    [
        (0, "PT0S"),
        (500_000_000, "PT0.5S"),
        (86_400 * 10**9, "PT24H"),
        (-(10**9), "PT-1S"),
        (-500_000_000, "PT-0.5S"),
        (-1_500_000_000, "PT-1.5S"),
        (3_661 * 10**9 + 1, "PT1H1M1.000000001S"),
        (3_600 * 10**9, "PT1H"),
        (-3_600 * 10**9 - 1, "PT-1H-0.000000001S"),
        (-61 * 10**9 - 250_000_000, "PT-1M-1.25S"),
        (60 * 10**9, "PT1M"),
    ],
)
def test_duration_format_matches_java(nanos: int, text: str) -> None:
    assert str(Duration(nanos)) == text


def test_duration_ordering_and_predicates() -> None:
    assert Duration(0).is_zero()
    assert Duration(-1).is_negative()
    assert Duration(1) > Duration(0)
    assert Duration.parse("P1D") == Duration.parse("PT24H")


@pytest.mark.parametrize(
    ("text", "seconds", "nanos", "formatted"),
    [
        ("2026-12-14T10:20:30.123456789Z", 1_797_243_630, 123_456_789, "2026-12-14T10:20:30.123456789Z"),
        ("2026-01-02T03:04:05Z", 1_767_323_045, 0, "2026-01-02T03:04:05Z"),
        ("2026-01-02T03:04:06.123Z", 1_767_323_046, 123_000_000, "2026-01-02T03:04:06.123Z"),
        ("2026-01-02T03:04:06.1Z", 1_767_323_046, 100_000_000, "2026-01-02T03:04:06.100Z"),
        ("2026-01-02T03:04:06.1234Z", 1_767_323_046, 123_400_000, "2026-01-02T03:04:06.123400Z"),
        ("2026-01-02T03:04:06.000Z", 1_767_323_046, 0, "2026-01-02T03:04:06Z"),
        ("1970-01-01T00:00:00Z", 0, 0, "1970-01-01T00:00:00Z"),
        ("1969-12-31T23:59:59.5Z", -1, 500_000_000, "1969-12-31T23:59:59.500Z"),
        ("1960-06-15T12:00:00.000000001Z", -301_233_600, 1, "1960-06-15T12:00:00.000000001Z"),
        ("2026-01-02t03:04:05z", 1_767_323_045, 0, "2026-01-02T03:04:05Z"),
        ("2026-01-02T04:04:05+01:00", 1_767_323_045, 0, "2026-01-02T03:04:05Z"),
        ("+10000-01-01T00:00:00Z", 253_402_300_800, 0, "+10000-01-01T00:00:00Z"),
    ],
)
def test_instant_parse_and_format(text: str, seconds: int, nanos: int, formatted: str) -> None:
    instant = Instant.parse(text)
    assert (instant.epoch_seconds, instant.nano_adjustment) == (seconds, nanos)
    assert str(instant) == formatted


def test_instant_normalizes_negative_adjustment() -> None:
    instant = Instant(0, -1)
    assert (instant.epoch_seconds, instant.nano_adjustment) == (-1, 999_999_999)
    assert str(instant) == "1969-12-31T23:59:59.999999999Z"
    assert Instant(1, 2_500_000_000) == Instant(3, 500_000_000)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "2026-01-02",
        "2026-01-02T03:04Z",
        "2026-01-02T03:04:05",
        "2026-01-02T03:04:05.1234567890Z",
        "2026-13-02T03:04:05Z",
        "2026-02-30T03:04:05Z",
        "2026-01-02T25:04:05Z",
        "1767323045",
    ],
)
def test_instant_malformed(text: str) -> None:
    with pytest.raises(ValueError):
        Instant.parse(text)


def test_instant_arithmetic_and_ordering() -> None:
    start = Instant.parse("2026-01-02T03:04:05.999999999Z")
    later = start + Duration(2)
    assert str(later) == "2026-01-02T03:04:06.000000001Z"
    assert later > start
    assert later - start == Duration(2)


def test_lookback_parse() -> None:
    assert EventLookback.parse(None) == EventLookback.RUN_START
    assert EventLookback.parse("run-start").mode is LookbackMode.RUN_START
    assert EventLookback.parse("none") == EventLookback.NONE
    lookback = EventLookback.parse("P1D")
    assert lookback.mode is LookbackMode.DURATION
    assert lookback.duration == Duration(86_400 * 10**9)
    assert lookback.to_wire_value() == "PT24H"
    assert EventLookback.NONE.to_wire_value() == "none"


@pytest.mark.parametrize("text", ["PT0S", "-PT1S", "PT-0.5S", "garbage", "RUN-START", ""])
def test_lookback_rejects_non_positive_or_malformed(text: str) -> None:
    with pytest.raises(ValueError):
        EventLookback.parse(text)


def test_lookback_construction_rules() -> None:
    with pytest.raises(ValueError):
        EventLookback(LookbackMode.DURATION, None)
    with pytest.raises(ValueError):
        EventLookback(LookbackMode.NONE, Duration(1))
    assert EventLookback.of_duration(Duration(1)).duration == Duration(1)


def test_parse_positive_duration_for_timeouts() -> None:
    assert Duration.parse_positive("PT1S") == Duration(10**9)
    for bad in ("PT0S", "-PT1S"):
        with pytest.raises(ValueError, match="positive"):
            Duration.parse_positive(bad)
