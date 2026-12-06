"""Clip selection, rate calculations and per-radio QSO history."""

import math
from bisect import bisect_left, bisect_right
from collections.abc import Sequence

from .models import Clip, QSO, Radio, Window

RADIOS = ("R1", "R2")
MAX_CLIP_SECONDS = 3600


def select_clip(
    qsos: Sequence[QSO], first: int, last: int, before: float = 8, after: float = 3
) -> Clip:
    """Select a UTC excerpt using two contact IDs.

    Parameters
    ----------
    qsos : sequence of QSO
        Chronological contest contacts.
    first, last : int
        Selected original DXLog contact IDs.
    before, after : float, optional
        Margins in seconds before and after the contact timestamps.

    Returns
    -------
    Clip
        UTC interval with an exclusive end.

    Raises
    ------
    ValueError
        If IDs, margins, order or interval duration are invalid.
    """
    by_id = {qso.id: qso for qso in qsos}
    if first not in by_id or last not in by_id:
        raise ValueError("QSO ID not found")
    if not all(math.isfinite(v) and v >= 0 for v in (before, after)):
        raise ValueError("Lead-in and lead-out must be non-negative")
    start, end = by_id[first].t, by_id[last].t
    if end < start:
        raise ValueError("The last QSO is earlier than the first QSO")
    clip = Clip(start - before, end + after)
    if not 0.1 <= clip.duration <= MAX_CLIP_SECONDS:
        raise ValueError("Clip duration must be between 0.1 seconds and 60 minutes")
    return clip


def best_window(
    qsos: Sequence[QSO], seconds: float = 600, valid_only: bool = False
) -> Window | None:
    """Find the highest-rate sliding window.

    Parameters
    ----------
    qsos : sequence of QSO
        Chronological contest contacts.
    seconds : float, optional
        Window duration.
    valid_only : bool, optional
        Exclude duplicate, invalid and X-QSO contacts.

    Returns
    -------
    Window or None
        Best interval and radio counts, or None for an empty log.
    """
    if seconds <= 0 or not math.isfinite(seconds):
        raise ValueError("Window duration must be positive")
    data = [qso for qso in qsos if not valid_only or qso.valid]
    if not data:
        return None
    times = [qso.t for qso in data]
    first = last = end = 0
    for index, time in enumerate(times):
        while end < len(times) and times[end] < time + seconds:
            end += 1
        if end - index > last - first:
            first, last = index, end
    selected = data[first:last]
    return Window(
        selected[0].id, selected[-1].id, len(selected), selected[0].t,
        selected[0].t + seconds, sum(q.radio == "R1" for q in selected),
        sum(q.radio == "R2" for q in selected),
    )


class Statistics:
    """Index the full contest log for efficient frame-by-frame statistics.

    Parameters
    ----------
    qsos : sequence of QSO
        Full log, sorted chronologically.
    valid_only : bool, optional
        Count only valid contacts in rates and totals, without hiding
        excluded or duplicate contacts from the history.
    """

    def __init__(self, qsos: Sequence[QSO], valid_only: bool = False) -> None:
        self.contacts = {
            radio: tuple(q for q in qsos if q.radio == radio)
            for radio in RADIOS
        }
        self.times = {
            radio: [q.t for q in contacts]
            for radio, contacts in self.contacts.items()
        }
        eligible = [q for q in qsos if not valid_only or q.valid]
        self.eligible_times = {
            radio: [q.t for q in eligible if q.radio == radio]
            for radio in RADIOS
        }
        self.all_times = [q.t for q in eligible]

    def rate(self, time: float, seconds: int, radio: Radio | None = None) -> int:
        """Calculate contacts per hour over a trailing time window.

        Parameters
        ----------
        time : float
            Reference UTC timestamp in Unix seconds.
        seconds : int
            Window duration.
        radio : Radio or None, optional
            Physical radio, or both combined.

        Returns
        -------
        int
            Hourly rate over (time - seconds, time].
        """
        times = self.eligible_times[radio] if radio else self.all_times
        count = bisect_right(times, time) - bisect_right(times, time - seconds)
        return count * 3600 // seconds

    def recent(self, time: float, radio: Radio, count: int = 5) -> tuple[QSO, ...]:
        """Return the latest logged contacts, newest first.

        Parameters
        ----------
        time : float
            Current UTC timestamp.
        radio : Radio
            Radio to select.
        count : int, optional
            Maximum number of contacts.

        Returns
        -------
        tuple of QSO
            Contacts logged no later than time.
        """
        index = bisect_right(self.times[radio], time)
        return self.contacts[radio][max(0, index - count):index][::-1]

    def next_qso(self, time: float, radio: Radio) -> QSO | None:
        """Return the next contact to be logged on the selected radio.

        Parameters
        ----------
        time : float
            Current UTC timestamp.
        radio : Radio
            Physical radio to select.

        Returns
        -------
        QSO or None
            First contact with a timestamp strictly after time, or None
            when that radio has no remaining contacts.

        Notes
        -----
        Uses the full log, including duplicates and excluded contacts,
        regardless of the rate filter. This is a preview of a future log
        entry, not an estimate of when its callsign is heard.
        """
        index = bisect_right(self.times[radio], time)
        contacts = self.contacts[radio]
        return contacts[index] if index < len(contacts) else None

    def clip_count(self, time: float, start: float) -> int:
        """Count eligible contacts recorded since the clip start.

        Parameters
        ----------
        time, start : float
            Current and initial UTC timestamps.

        Returns
        -------
        int
            Cumulative number of contacts in the excerpt.
        """
        return bisect_right(self.all_times, time) - bisect_left(self.all_times, start)

    def events(self, time: float, radio: Radio, seconds: int = 30) -> list[float]:
        """Return QSO timestamps for the per-radio recent-event timeline.

        Parameters
        ----------
        time : float
            Current UTC timestamp.
        radio : Radio
            Radio to select.
        seconds : int, optional
            Trailing window duration.

        Returns
        -------
        list of float
            Timestamps of all contacts in the interval.
        """
        times = self.times[radio]
        return times[bisect_left(times, time - seconds):bisect_right(times, time)]
