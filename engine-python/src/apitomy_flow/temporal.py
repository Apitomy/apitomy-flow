"""Nanosecond-precise temporal values compatible with ``java.time.Instant`` and ``java.time.Duration``.

No float seconds are used anywhere; values are integer seconds/nanoseconds.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from enum import Enum
from typing import ClassVar

_NANOS_PER_SECOND = 1_000_000_000
_SECONDS_PER_DAY = 86_400
_LONG_MIN = -(2**63)
_LONG_MAX = 2**63 - 1

_DURATION_PATTERN = re.compile(
    r"([-+]?)P(?:([-+]?[0-9]+)D)?"
    r"(T(?:([-+]?[0-9]+)H)?(?:([-+]?[0-9]+)M)?(?:([-+]?[0-9]+)(?:[.,]([0-9]{0,9}))?S)?)?",
    re.IGNORECASE | re.ASCII,
)

_INSTANT_PATTERN = re.compile(
    r"([+-][0-9]{4,}|[0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})"
    r"(?:\.([0-9]{1,9}))?(Z|[+-][0-9]{2}:[0-9]{2}(?::[0-9]{2})?)",
    re.IGNORECASE | re.ASCII,
)


def _trunc_div(numerator: int, denominator: int) -> int:
    """Java-style integer division (truncates toward zero)."""
    quotient = abs(numerator) // abs(denominator)
    return quotient if (numerator >= 0) == (denominator > 0) else -quotient


def _trunc_mod(numerator: int, denominator: int) -> int:
    """Java-style remainder (sign follows the dividend)."""
    return numerator - denominator * _trunc_div(numerator, denominator)


@dataclass(frozen=True, order=True, slots=True)
class Duration:
    """A signed amount of time measured in whole nanoseconds."""

    total_nanoseconds: int

    ZERO: ClassVar[Duration]

    @property
    def seconds(self) -> int:
        """Whole seconds, floored like ``java.time.Duration.getSeconds``."""
        return self.total_nanoseconds // _NANOS_PER_SECOND

    @property
    def nano(self) -> int:
        """Non-negative nanosecond adjustment in ``[0, 999_999_999]``."""
        return self.total_nanoseconds % _NANOS_PER_SECOND

    def is_zero(self) -> bool:
        """Return whether this duration is exactly zero."""
        return self.total_nanoseconds == 0

    def is_negative(self) -> bool:
        """Return whether this duration is below zero."""
        return self.total_nanoseconds < 0

    @staticmethod
    def parse(text: str) -> Duration:
        """Parse ``text`` using the ``java.time.Duration.parse`` grammar.

        Accepts signed, case-insensitive ``PnDTnHnMn.nS`` forms with up to nine fractional second digits.

        Raises:
            ValueError: if the text is malformed or out of Java's range.
        """
        if not isinstance(text, str):
            raise ValueError("duration text must be a string")
        match = _DURATION_PATTERN.fullmatch(text)
        if match is None or match.group(3) is not None and match.group(3).upper() == "T":
            raise ValueError(f"Text cannot be parsed to a Duration: {text}")
        dayText, hourText, minuteText, secondText, fractionText = (
            match.group(2),
            match.group(4),
            match.group(5),
            match.group(6),
            match.group(7),
        )
        if dayText is None and hourText is None and minuteText is None and secondText is None:
            raise ValueError(f"Text cannot be parsed to a Duration: {text}")
        totalSeconds = (
            int(dayText or 0) * _SECONDS_PER_DAY
            + int(hourText or 0) * 3600
            + int(minuteText or 0) * 60
            + int(secondText or 0)
        )
        nanos = int((fractionText or "").ljust(9, "0") or 0)
        if secondText is not None and secondText.startswith("-"):
            nanos = -nanos
        total = totalSeconds * _NANOS_PER_SECOND + nanos
        if match.group(1) == "-":
            total = -total
        if not _LONG_MIN <= total // _NANOS_PER_SECOND <= _LONG_MAX:
            raise ValueError(f"Text cannot be parsed to a Duration: {text}")
        return Duration(total)

    @staticmethod
    def parse_positive(text: str) -> Duration:
        """Parse ``text`` like :meth:`parse` and require a strictly positive result.

        Raises:
            ValueError: if malformed, zero, or negative.
        """
        duration = Duration.parse(text)
        if duration.total_nanoseconds <= 0:
            raise ValueError(f"duration must be positive: {text}")
        return duration

    def __str__(self) -> str:
        """Format exactly like ``java.time.Duration.toString``."""
        if self.total_nanoseconds == 0:
            return "PT0S"
        seconds = self.seconds
        nanos = self.nano
        effectiveTotalSecs = seconds + 1 if seconds < 0 and nanos > 0 else seconds
        hours = _trunc_div(effectiveTotalSecs, 3600)
        minutes = _trunc_div(_trunc_mod(effectiveTotalSecs, 3600), 60)
        secs = _trunc_mod(effectiveTotalSecs, 60)
        text = "PT"
        if hours != 0:
            text += f"{hours}H"
        if minutes != 0:
            text += f"{minutes}M"
        if secs == 0 and nanos == 0 and len(text) > 2:
            return text
        if seconds < 0 and nanos > 0:
            text += "-0" if secs == 0 else str(secs)
        else:
            text += str(secs)
        if nanos > 0:
            digits = str(2 * _NANOS_PER_SECOND - nanos if seconds < 0 else nanos + _NANOS_PER_SECOND)
            text += "." + digits[1:].rstrip("0")
        return text + "S"


Duration.ZERO = Duration(0)


def _days_from_civil(year: int, month: int, day: int) -> int:
    year -= month <= 2
    era = year // 400
    yearOfEra = year - era * 400
    dayOfYear = (153 * (month + (-3 if month > 2 else 9)) + 2) // 5 + day - 1
    dayOfEra = yearOfEra * 365 + yearOfEra // 4 - yearOfEra // 100 + dayOfYear
    return era * 146_097 + dayOfEra - 719_468


def _civil_from_days(days: int) -> tuple[int, int, int]:
    days += 719_468
    era = days // 146_097
    dayOfEra = days - era * 146_097
    yearOfEra = (dayOfEra - dayOfEra // 1460 + dayOfEra // 36_524 - dayOfEra // 146_096) // 365
    dayOfYear = dayOfEra - (365 * yearOfEra + yearOfEra // 4 - yearOfEra // 100)
    monthIndex = (5 * dayOfYear + 2) // 153
    day = dayOfYear - (153 * monthIndex + 2) // 5 + 1
    month = monthIndex + (3 if monthIndex < 10 else -9)
    return yearOfEra + era * 400 + (month <= 2), month, day


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


@dataclass(frozen=True, order=True, slots=True, init=False)
class Instant:
    """A UTC instant stored as epoch seconds plus a nanosecond adjustment in ``[0, 999_999_999]``."""

    epoch_seconds: int
    nano_adjustment: int

    def __init__(self, epoch_seconds: int, nano_adjustment: int = 0) -> None:
        """Create a normalized instant; any ``nano_adjustment`` overflow is carried into the seconds."""
        carry, nanos = divmod(nano_adjustment, _NANOS_PER_SECOND)
        object.__setattr__(self, "epoch_seconds", epoch_seconds + carry)
        object.__setattr__(self, "nano_adjustment", nanos)

    @staticmethod
    def of_epoch_nanos(nanos: int) -> Instant:
        """Create an instant from nanoseconds since the epoch (e.g. ``time.time_ns()``)."""
        return Instant(0, nanos)

    def epoch_nanos(self) -> int:
        """Return nanoseconds since the epoch."""
        return self.epoch_seconds * _NANOS_PER_SECOND + self.nano_adjustment

    @staticmethod
    def parse(text: str) -> Instant:
        """Parse an ISO-8601 instant as accepted by ``java.time.Instant.parse``.

        Seconds are required, up to nine fractional digits are accepted, and the offset may be ``Z`` or
        ``±HH:MM[:SS]``. Leap seconds and ``24:00`` are not supported.

        Raises:
            ValueError: if the text is malformed.
        """
        if not isinstance(text, str):
            raise ValueError("instant text must be a string")
        match = _INSTANT_PATTERN.fullmatch(text)
        if match is None:
            raise ValueError(f"Text cannot be parsed to an Instant: {text}")
        year, month, day, hour, minute, second = (int(match.group(index)) for index in range(1, 7))
        maxDay = 29 if month == 2 and _is_leap(year) else _MONTH_DAYS[month - 1] if 1 <= month <= 12 else 0
        if not (1 <= day <= maxDay and hour < 24 and minute < 60 and second < 60):
            raise ValueError(f"Text cannot be parsed to an Instant: {text}")
        nanos = int((match.group(7) or "").ljust(9, "0"))
        offsetSeconds = 0
        offset = match.group(8)
        if offset.upper() != "Z":
            parts = [int(part) for part in offset[1:].split(":")]
            if parts[0] > 18 or parts[1] > 59 or (len(parts) > 2 and parts[2] > 59):
                raise ValueError(f"Text cannot be parsed to an Instant: {text}")
            offsetSeconds = parts[0] * 3600 + parts[1] * 60 + (parts[2] if len(parts) > 2 else 0)
            if offset[0] == "-":
                offsetSeconds = -offsetSeconds
        seconds = _days_from_civil(year, month, day) * _SECONDS_PER_DAY + hour * 3600 + minute * 60 + second
        return Instant(seconds - offsetSeconds, nanos)

    def __str__(self) -> str:
        """Format exactly like ``java.time.Instant.toString`` (0, 3, 6, or 9 fractional digits)."""
        days, secondOfDay = divmod(self.epoch_seconds, _SECONDS_PER_DAY)
        year, month, day = _civil_from_days(days)
        if year > 9999:
            yearText = f"+{year}"
        elif year < 0:
            yearText = f"-{-year:04d}"
        else:
            yearText = f"{year:04d}"
        hour, rest = divmod(secondOfDay, 3600)
        minute, second = divmod(rest, 60)
        text = f"{yearText}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}"
        nanos = self.nano_adjustment
        if nanos:
            if nanos % 1_000_000 == 0:
                text += f".{nanos // 1_000_000:03d}"
            elif nanos % 1_000 == 0:
                text += f".{nanos // 1_000:06d}"
            else:
                text += f".{nanos:09d}"
        return text + "Z"

    def __add__(self, other: Duration) -> Instant:
        """Return this instant shifted by ``other``."""
        if not isinstance(other, Duration):
            return NotImplemented
        return Instant(self.epoch_seconds, self.nano_adjustment + other.total_nanoseconds)

    def __sub__(self, other: Instant) -> Duration:
        """Return the duration from ``other`` to this instant."""
        if not isinstance(other, Instant):
            return NotImplemented
        return Duration(self.epoch_nanos() - other.epoch_nanos())


class LookbackMode(Enum):
    """Receive-event lookback modes."""

    RUN_START = "run-start"
    NONE = "none"
    DURATION = "duration"


@dataclass(frozen=True, slots=True)
class EventLookback:
    """How far back a receive-event node may match already-delivered events."""

    mode: LookbackMode
    duration: Duration | None = None

    RUN_START_VALUE: ClassVar[str] = "run-start"
    NONE_VALUE: ClassVar[str] = "none"
    RUN_START: ClassVar[EventLookback]
    NONE: ClassVar[EventLookback]

    def __post_init__(self) -> None:
        if self.mode is LookbackMode.DURATION:
            if self.duration is None or self.duration.total_nanoseconds <= 0:
                raise ValueError("lookback duration must be positive")
        elif self.duration is not None:
            raise ValueError("lookback duration is only allowed for DURATION mode")

    @staticmethod
    def of_duration(duration: Duration) -> EventLookback:
        """Create a positive duration lookback."""
        return EventLookback(LookbackMode.DURATION, duration)

    @staticmethod
    def parse(value: str | None) -> EventLookback:
        """Parse a wire lookback: ``None``/``"run-start"``, ``"none"``, or a positive ISO-8601 duration.

        Raises:
            ValueError: if malformed or not positive.
        """
        if value is None or value == EventLookback.RUN_START_VALUE:
            return EventLookback.RUN_START
        if value == EventLookback.NONE_VALUE:
            return EventLookback.NONE
        try:
            duration = Duration.parse(value)
        except ValueError as error:
            raise ValueError(
                f'lookback must be "run-start", "none", or a positive ISO-8601 duration: {value}'
            ) from error
        if duration.total_nanoseconds <= 0:
            raise ValueError(f"lookback duration must be positive: {value}")
        return EventLookback.of_duration(duration)

    def to_wire_value(self) -> str:
        """Return the wire text (duration in Java canonical form)."""
        if self.mode is LookbackMode.RUN_START:
            return EventLookback.RUN_START_VALUE
        if self.mode is LookbackMode.NONE:
            return EventLookback.NONE_VALUE
        return str(self.duration)


EventLookback.RUN_START = EventLookback(LookbackMode.RUN_START)
EventLookback.NONE = EventLookback(LookbackMode.NONE)


def system_instant() -> Instant:
    """Return the current wall-clock instant with nanosecond precision (``time.time_ns``)."""
    return Instant.of_epoch_nanos(time.time_ns())
