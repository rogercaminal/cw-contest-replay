"""Read the original DXLog SQLite database without modifying it."""

import sqlite3
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from .models import Contest, QSO

QUERY = """
    SELECT q.idqso, q.qsotime, q.callsign, q.band, q.frequency,
           q.stn, q.rcvd, q.xqso, c.cqzone, c.dxcc,
           c.mult1, c.mult2, c.doubleqso, c.invalidqso
    FROM qsodata AS q
    LEFT JOIN qsodatacalc AS c USING (idqso)
"""


def parse_time(value: str) -> float:
    """Convert a DXLog ISO timestamp to Unix UTC seconds.

    Parameters
    ----------
    value : str
        Timestamp with optional fractions of a second and timezone.
        When the timezone is missing, UTC is assumed.

    Returns
    -------
    float
        Seconds since the Unix epoch.
    """
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.timestamp()


def format_utc(timestamp: float, pattern: str = "%d %b %H:%M:%S") -> str:
    """Format a Unix timestamp in UTC.

    Parameters
    ----------
    timestamp : float
        Unix seconds.
    pattern : str, optional
        Datetime format string.

    Returns
    -------
    str
        Formatted date and time.
    """
    return datetime.fromtimestamp(timestamp, UTC).strftime(pattern)


def load_contest(path: Path) -> Contest:
    """Read the main DXLog contest file.

    Parameters
    ----------
    path : pathlib.Path
        Original DXN SQLite file.

    Returns
    -------
    Contest
        Full chronological log, including invalid and duplicate contacts.

    Raises
    ------
    ValueError
        If the log is empty or radio identifiers are unsupported.
    sqlite3.DatabaseError
        If the expected DXLog schema is unavailable.

    Notes
    -----
    R1 and R2 are physical radio identifiers from the DXLog station field.
    For CQ WW, the first valid country or zone on a band is marked as a
    multiplier. Other contest rules are not inferred.
    """
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(QUERY).fetchall()
        headers = {
            str(key).upper(): str(value)
            for key, value in connection.execute(
                "SELECT hdrname, hdrvalue FROM headerinfo"
            )
        }
    finally:
        connection.close()

    contacts = []
    for row in rows:
        if row["stn"] not in ("R1", "R2"):
            raise ValueError(f'QSO {row["idqso"]}: ràdio desconeguda {row["stn"]!r}')
        exchange = (row["rcvd"] or "").split()
        qso = QSO(
            id=row["idqso"],
            t=parse_time(row["qsotime"]),
            call=row["callsign"],
            band=str(row["band"]),
            freq=float(row["frequency"]),
            radio=row["stn"],
            zone=row["cqzone"] or (exchange[-1] if exchange else ""),
            dxcc=row["dxcc"] or "",
            mult=False,
            excluded=bool(row["xqso"]),
            dupe=bool(row["doubleqso"]),
            invalid=bool(row["invalidqso"]),
        )
        contacts.append((qso, (row["mult1"], row["mult2"])))

    if not contacts:
        raise ValueError("El DXN no conté cap QSO")
    contacts.sort(key=lambda item: (item[0].t, item[0].id))
    name = headers.get("CONTESTNAME") or headers.get("CONTEST") or path.stem
    call = headers.get("CALLSIGN") or headers.get("CALL") or path.stem.split("_")[0]
    normalized = name.lower().replace("-", "").replace(" ", "")
    cqww = "cqworldwide" in normalized or "cqww" in normalized
    seen = set()
    qsos = []
    for qso, multipliers in contacts:
        keys = {
            (qso.band, index, key)
            for index, key in enumerate(multipliers)
            if key
        }
        if cqww and qso.valid:
            qso = replace(qso, mult=bool(keys - seen))
            seen.update(keys)
        qsos.append(qso)
    return Contest(call, name, tuple(qsos))
