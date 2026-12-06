"""Immutable data models shared by the log, audio and rendering layers."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Radio = Literal["R1", "R2"]


@dataclass(frozen=True)
class QSO:
    """A completed contact. Time is Unix UTC seconds; frequency is kHz."""

    id: int
    t: float
    call: str
    band: str
    freq: float
    radio: Radio
    zone: str
    dxcc: str
    mult: bool
    excluded: bool
    dupe: bool
    invalid: bool

    @property
    def valid(self) -> bool:
        """Return whether the contact counts in valid-only statistics."""
        return not (self.excluded or self.dupe or self.invalid)


@dataclass(frozen=True)
class Contest:
    """Contest metadata and contacts sorted by timestamp and ID."""

    call: str
    name: str
    qsos: tuple[QSO, ...]


@dataclass(frozen=True)
class Recording:
    """Stereo MP3 metadata. Start is UTC; duration is in audio seconds."""

    path: Path
    start: float
    duration: float
    sample_rate: int

    @property
    def name(self) -> str:
        """Return the filename of the original recording."""
        return self.path.name


@dataclass(frozen=True)
class Clip:
    """UTC excerpt, with an exclusive end timestamp."""

    start: float
    end: float

    @property
    def duration(self) -> float:
        """Return duration in seconds."""
        return self.end - self.start


@dataclass(frozen=True)
class Correction:
    """Audio-clock correction: offset in seconds, drift in seconds/hour."""

    offset: float = 0.0
    drift: float = 0.0

    @property
    def scale(self) -> float:
        """Return audio seconds per UTC second."""
        return 1.0 + self.drift / 3600.0


@dataclass(frozen=True)
class AudioSegment:
    """Part of a UTC clip. A missing recording denotes a gap."""

    start: float
    end: float
    recording: Recording | None
    position: float = 0.0
    scale: float = 1.0

    @property
    def duration(self) -> float:
        """Return the segment duration in UTC seconds."""
        return self.end - self.start


@dataclass(frozen=True)
class Window:
    """Suggested interval with contact IDs and radio counts."""

    first: int
    last: int
    count: int
    start: float
    end: float
    r1: int
    r2: int
