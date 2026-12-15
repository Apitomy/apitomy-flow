"""The Python distribution ships the repository license unchanged."""

from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]


def test_python_license_is_byte_identical_to_repository_license() -> None:
    """``engine-python/LICENSE`` must stay a byte-for-byte copy of the root ``LICENSE``."""
    assert (REPOSITORY / "engine-python" / "LICENSE").read_bytes() == (REPOSITORY / "LICENSE").read_bytes()
