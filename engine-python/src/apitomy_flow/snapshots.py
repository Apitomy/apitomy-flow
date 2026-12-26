"""Recursive ownership snapshots for JSON payloads.

Mirrors the Java ``JsonSnapshots`` policy (see ``engine-java/OWNERSHIP.md``): mappings and lists are copied once
into private read-only containers; already-owned containers are shared; strings, numbers, booleans, and
``None`` are retained; any other object is an opaque, host-owned reference that is neither copied nor
serialized. Cyclic structures are rejected.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, overload

type JsonValue = None | bool | int | float | str | list[JsonValue] | dict[str, JsonValue]
"""Portable wire data."""


class OwnedMap(Mapping[Any, Any]):
    """Read-only, insertion-ordered mapping whose nested containers are also owned snapshots."""

    __slots__ = ("_finite", "_values")

    _finite: bool  # set once require_finite has checked the whole subtree
    _values: dict[Any, Any]

    def __init__(self) -> None:
        raise TypeError("OwnedMap instances are created by freeze()")

    @classmethod
    def _wrap(cls, values: dict[Any, Any]) -> OwnedMap:
        instance = object.__new__(cls)
        object.__setattr__(instance, "_finite", False)
        object.__setattr__(instance, "_values", values)
        return instance

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("OwnedMap is immutable")

    def __reduce__(self) -> tuple[Any, ...]:
        # Rebuilt by freeze(), as an instance cannot be assigned to. The dict is new each time: if a host object
        # below refers back to this map, a shared one would be frozen again before it is filled.
        return freeze, (dict(self._values),)

    def __getitem__(self, key: Any) -> Any:
        return self._values[key]

    def __iter__(self) -> Iterator[Any]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, OwnedMap):
            return self._values == other._values
        if isinstance(other, Mapping):
            return self._values == dict(other)
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"OwnedMap({self._values!r})"


class OwnedList(Sequence[Any]):
    """Read-only list snapshot whose nested containers are also owned snapshots."""

    __slots__ = ("_finite", "_values")

    _finite: bool  # set once require_finite has checked the whole subtree
    _values: tuple[Any, ...]

    def __init__(self) -> None:
        raise TypeError("OwnedList instances are created by freeze()")

    @classmethod
    def _wrap(cls, values: tuple[Any, ...]) -> OwnedList:
        instance = object.__new__(cls)
        object.__setattr__(instance, "_finite", False)
        object.__setattr__(instance, "_values", values)
        return instance

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("OwnedList is immutable")

    def __reduce__(self) -> tuple[Any, ...]:
        # Rebuilt by freeze(), as an instance cannot be assigned to
        return freeze, (self._values,)

    @overload
    def __getitem__(self, index: int) -> Any: ...

    @overload
    def __getitem__(self, index: slice) -> OwnedList: ...

    def __getitem__(self, index: int | slice) -> Any:
        if isinstance(index, slice):
            return OwnedList._wrap(self._values[index])
        return self._values[index]

    def __len__(self) -> int:
        return len(self._values)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, OwnedList):
            return self._values == other._values
        if isinstance(other, list | tuple):
            return list(self._values) == list(other)
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"OwnedList({list(self._values)!r})"


def freeze(value: object) -> object:
    """Return an owned snapshot of ``value``.

    Mappings become :class:`OwnedMap`, lists and tuples become :class:`OwnedList`, owned containers are
    shared as-is, and every other value is retained by reference.

    Raises:
        ValueError: if the structure contains a cycle.
    """
    return _freeze(value, set())


def _freeze(value: object, active: set[int]) -> object:
    if isinstance(value, OwnedMap | OwnedList):
        return value
    if isinstance(value, Mapping):
        marker = id(value)
        if marker in active:
            raise ValueError("cyclic structures are not JSON and cannot be snapshotted")
        active.add(marker)
        try:
            return OwnedMap._wrap({key: _freeze(element, active) for key, element in value.items()})
        finally:
            active.discard(marker)
    if isinstance(value, list | tuple):
        marker = id(value)
        if marker in active:
            raise ValueError("cyclic structures are not JSON and cannot be snapshotted")
        active.add(marker)
        try:
            return OwnedList._wrap(tuple(_freeze(element, active) for element in value))
        finally:
            active.discard(marker)
    return value


def freeze_map(value: Mapping[Any, Any] | None) -> OwnedMap | None:
    """Snapshot an optional mapping, keeping ``None`` as ``None``."""
    if value is None:
        return None
    frozen = freeze(value)
    assert isinstance(frozen, OwnedMap)
    return frozen


def merge(source: Mapping[Any, Any] | None, additions: Mapping[Any, Any] | None) -> OwnedMap:
    """Return ``source`` overlaid with ``additions``, sharing existing owned values.

    Only the top-level index is copied; new values are snapshotted.
    """
    base = freeze_map(source) if source is not None else OwnedMap._wrap({})
    extra = freeze_map(additions) if additions is not None else OwnedMap._wrap({})
    assert base is not None and extra is not None
    values = dict(base._values)
    values.update(extra._values)
    return OwnedMap._wrap(values)


def require_finite(value: object, name: str) -> None:
    """Reject a NaN or infinite float at any depth of ``value``, because it has no JSON form.

    Each owned container is walked only once, so checking a large shared value again is free.

    Raises:
        ValueError: naming the offending location, starting with ``name``.
    """
    path = _non_finite_path(value)
    if path is not None:
        raise ValueError(f"{name}{path} is not a finite number")


_FINITE_TYPES = frozenset({str, int, bool, type(None)})
"""Common leaf types that :func:`_non_finite_path` skips without a call."""


def _non_finite_path(value: object) -> str | None:
    """Path of the first non-finite float below ``value`` (empty for ``value`` itself), or ``None``."""
    if isinstance(value, float):
        return None if math.isfinite(value) else ""
    container = value
    if isinstance(value, OwnedMap | OwnedList):
        if value._finite:
            return None
        container = value._values
    if isinstance(container, Mapping):
        for key, element in container.items():
            if type(element) not in _FINITE_TYPES and (path := _non_finite_path(element)) is not None:
                return f".{key}{path}"
    elif isinstance(container, list | tuple):
        for index, element in enumerate(container):
            if type(element) not in _FINITE_TYPES and (path := _non_finite_path(element)) is not None:
                return f"[{index}]{path}"
    if container is not value:
        object.__setattr__(value, "_finite", True)
    return None


def thaw(value: object) -> JsonValue:
    """Convert a snapshot (or ordinary JSON data) into detached plain JSON data.

    Raises:
        TypeError: if the value contains a non-JSON object, a non-string key, or a non-finite float.
    """
    if value is None or isinstance(value, bool | str):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise TypeError("non-finite floats are not JSON")
        return value
    if isinstance(value, Mapping):
        result: dict[str, JsonValue] = {}
        for key, element in value.items():
            if not isinstance(key, str):
                raise TypeError(f"JSON object key must be a string, got {type(key).__name__}")
            result[key] = thaw(element)
        return result
    if isinstance(value, list | tuple | OwnedList):
        return [thaw(element) for element in value]
    raise TypeError(f"opaque host object of type {type(value).__name__} is not JSON serializable")
