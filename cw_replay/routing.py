"""Infer headphone routing from stereo audio, not from radio PTT telemetry."""

from enum import IntEnum

import numpy as np
from numpy.typing import NDArray

from .audio import SAMPLE_RATE

BLOCK_SECONDS = 0.02
BLOCK_SIZE = round(SAMPLE_RATE * BLOCK_SECONDS)
MIN_MONO_BLOCKS = 15
ANCHOR_BLOCKS = 8


class Route(IntEnum):
    """Estimated RX/TX state for a 20 ms block of audio."""

    UNKNOWN = 0
    RX_BOTH = 1
    TX1 = 2
    TX2 = 3
    TX_UNKNOWN = 4


def infer_routing(audio: NDArray[np.float32]) -> NDArray[np.uint8]:
    """Estimate the SO2R headphone routing and transmitting radio.

    Parameters
    ----------
    audio : numpy.ndarray
        Stereo PCM at 8 kHz, shape (samples, 2). For separate RX,
        the left and right channels must correspond to R1 and R2.

    Returns
    -------
    numpy.ndarray
        One Route value per 20 ms block, including any final partial block.

    Notes
    -----
    A sustained, almost identical signal on both ears suggests mono RX.
    At the end of such a span, a brief mute on just one channel suggests
    that its radio was transmitting. Only a single unambiguous end anchor
    assigns TX1 or TX2. Other mono spans are marked TX_UNKNOWN.
    Quiet and ambiguous blocks remain UNKNOWN. This heuristic assumes the
    operator mixes the receiving radio to both ears while transmitting;
    it cannot prove PTT or individual CW key-down timing.
    """
    if audio.ndim != 2 or audio.shape[1] != 2:
        raise ValueError("Expected stereo PCM with shape (samples, 2)")
    count = len(audio) // BLOCK_SIZE
    result = np.full(
        (len(audio) + BLOCK_SIZE - 1) // BLOCK_SIZE, Route.UNKNOWN, dtype=np.uint8
    )
    if not count:
        return result
    frames = audio[:count * BLOCK_SIZE].reshape(-1, BLOCK_SIZE, 2)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    db = 20 * np.log10(np.maximum(rms, 1e-8))
    corr = np.mean(frames[:, :, 0] * frames[:, :, 1], axis=1)
    corr /= np.maximum(rms[:, 0] * rms[:, 1], 1e-12)
    balance = np.abs(db[:, 0] - db[:, 1])
    audible = db.min(axis=1) > -55
    mono = (corr > 0.95) & audible & (balance < 3)
    stereo = (corr <= 0.95) & audible
    result[:count][stereo] = Route.RX_BOTH
    # Bridge isolated 20 ms decoder/switching glitches within a mono run.
    if count >= 3:
        mono[1:-1] |= mono[:-2] & mono[2:] & audible[1:-1]
    mute = (db.min(axis=1) < -60) & (db.max(axis=1) > -45) & (balance > 25)
    edges = np.flatnonzero(np.diff(np.r_[False, mono, False].astype(np.int8)))
    for start, end in zip(edges[::2], edges[1::2]):
        result[start:end] = Route.TX_UNKNOWN
        if end - start < MIN_MONO_BLOCKS:
            continue
        stop = min(count, end + ANCHOR_BLOCKS)
        # Use only the transition immediately after the mono run, before
        # another mono span begins. A start anchor may belong to prior TX.
        later_mono = np.flatnonzero(mono[end:stop])
        if len(later_mono):
            stop = end + int(later_mono[0])
        muted = np.argmin(db[end:stop][mute[end:stop]], axis=1)
        if len(muted) and np.all(muted == muted[0]):
            result[start:end] = Route.TX1 if muted[0] == 0 else Route.TX2
    return result


def route_at(states: NDArray[np.uint8], elapsed: float) -> Route:
    """Get the inferred routing at a video timestamp.

    Parameters
    ----------
    states : numpy.ndarray
        Block states from infer_routing.
    elapsed : float
        Seconds from the start of the audio excerpt.

    Returns
    -------
    Route
        Estimated state, or UNKNOWN outside the measured interval.
    """
    index = int(elapsed / BLOCK_SECONDS)
    if elapsed < 0 or index >= len(states):
        return Route.UNKNOWN
    return Route(states[index])


def display_route(state: Route, assume_rx: bool = False) -> tuple[Route, bool]:
    """Choose how to display an uncertain routing estimate.

    Parameters
    ----------
    state : Route
        Original audio-based routing estimate.
    assume_rx : bool, optional
        Display both radios receiving when the estimate is uncertain.

    Returns
    -------
    tuple of Route and bool
        Display state and whether it is an assumption rather than the
        original estimate. Known states are never changed.
    """
    if assume_rx and state in (Route.UNKNOWN, Route.TX_UNKNOWN):
        return Route.RX_BOTH, True
    return state, False
