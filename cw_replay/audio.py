"""Construct an absolute audio timeline from DXLog MP3 metadata."""

import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from .dxlog import format_utc
from .models import AudioSegment, Clip, Correction, Recording

SAMPLE_RATE = 8000
GAP_TOLERANCE = 0.25
DOTNET_EPOCH_TICKS = 621355968000000000
TICKS_PER_SECOND = 10_000_000


def decode_dxlog_timestamp(comment: str) -> float:
    """Decode the .NET DateTime value stored in a DXLog ID3 comment.

    Parameters
    ----------
    comment : str
        ID3 comment of the form DXLog.net - <integer>.

    Returns
    -------
    float
        Recording start in Unix UTC seconds.

    Raises
    ------
    ValueError
        If the expected timestamp is missing.

    Notes
    -----
    The timestamp is stored as 100-nanosecond ticks since year 1.
    Strip the upper kind bits and subtract the .NET-to-Unix epoch.
    """
    match = re.search(r"DXLog\.net\s*-\s*(-?\d+)", comment or "", re.IGNORECASE)
    if match is None:
        raise ValueError("DXLog timestamp not found in the ID3 tag")
    ticks = int(match.group(1)) & ((1 << 62) - 1)
    return (ticks - DOTNET_EPOCH_TICKS) / TICKS_PER_SECOND


def probe_recording(path: Path) -> Recording:
    """Read the start, duration and stereo properties of a DXLog MP3.

    Parameters
    ----------
    path : pathlib.Path
        Source MP3.

    Returns
    -------
    Recording
        Validated metadata.

    Raises
    ------
    ValueError
        If stereo audio or valid metadata is missing.
    subprocess.CalledProcessError
        If FFprobe cannot open the recording.
    """
    command = [
        "ffprobe", "-v", "error", "-show_format", "-show_streams",
        "-of", "json", str(path),
    ]
    metadata = json.loads(subprocess.check_output(command))
    audio = next(
        (stream for stream in metadata["streams"] if stream["codec_type"] == "audio"),
        None,
    )
    if audio is None or audio["channels"] != 2:
        raise ValueError("Audio must be stereo")
    tags = {k.lower(): v for k, v in metadata["format"].get("tags", {}).items()}
    start = decode_dxlog_timestamp(tags.get("comment", ""))
    duration = float(audio.get("duration") or metadata["format"]["duration"])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid recording duration")
    return Recording(path.resolve(), start, duration, int(audio["sample_rate"]))


def plan_audio(
    recordings: list[Recording],
    clip: Clip,
    correction: Correction = Correction(),
) -> list[AudioSegment]:
    """Map a UTC excerpt to recording positions and explicit gaps.

    Parameters
    ----------
    recordings : list of Recording
        Input MP3 metadata; need not be sorted.
    clip : Clip
        Requested excerpt on the DXLog UTC timeline.
    correction : Correction, optional
        Offset and drift, zero by default.

    Returns
    -------
    list of AudioSegment
        Ordered and contiguous coverage of the excerpt.

    Raises
    ------
    ValueError
        If the clip or clock correction is invalid.

    Notes
    -----
    Position = (UTC - MP3 start) * scale + offset. Overlaps prefer the
    earlier recording. Gaps remain on the timeline, rather than shifting
    subsequent QSOs.
    """
    if not all(math.isfinite(v) for v in (correction.offset, correction.drift)):
        raise ValueError("Invalid time correction")
    if not math.isfinite(clip.duration) or clip.duration <= 0:
        raise ValueError("Invalid clip duration")
    scale = correction.scale
    if not 0.95 < scale < 1.05:
        raise ValueError("Drift is out of range")
    segments = []
    cursor = clip.start
    for recording in sorted(recordings, key=lambda item: item.start):
        start = recording.start - correction.offset / scale
        end = start + recording.duration / scale
        if end <= cursor or start >= clip.end:
            continue
        if start > cursor:
            segments.append(AudioSegment(cursor, start, None))
            cursor = start
        segment_end = min(end, clip.end)
        if segment_end > cursor:
            position = max(0.0, (cursor - start) * scale)
            segments.append(AudioSegment(cursor, segment_end, recording, position, scale))
            cursor = segment_end
        if cursor >= clip.end:
            break
    if cursor < clip.end:
        segments.append(AudioSegment(cursor, clip.end, None))
    return segments


def validate_coverage(segments: list[AudioSegment], allow_gaps: bool = False) -> None:
    """Reject missing audio unless silence was explicitly accepted.

    Parameters
    ----------
    segments : list of AudioSegment
        Coverage plan returned by plan_audio.
    allow_gaps : bool, optional
        Permit filling missing intervals with silence.

    Raises
    ------
    ValueError
        If a gap exceeds 0.25 seconds and gaps are not allowed.
    """
    if allow_gaps:
        return
    for segment in segments:
        if segment.recording is None and segment.duration > GAP_TOLERANCE:
            raise ValueError(
                f"Missing audio from {format_utc(segment.start)} – {format_utc(segment.end)}"
            )


def _decode_segment(segment: AudioSegment, samples: int) -> NDArray[np.float32]:
    """Decode a covered interval with FFmpeg at 8 kHz stereo.

    Parameters
    ----------
    segment : AudioSegment
        Covered interval with MP3 position and correction scale.
    samples : int
        Requested output sample count.

    Returns
    -------
    numpy.ndarray
        Decoded float32 audio of shape (samples, 2) before drift correction.
    """
    if segment.recording is None:
        raise ValueError("Cannot decode an audio segment without a recording")
    command = [
        "ffmpeg", "-nostdin", "-v", "error",
        "-ss", f"{segment.position:.6f}", "-i", str(segment.recording.path),
        "-t", f"{samples / SAMPLE_RATE * segment.scale:.6f}",
        "-map", "0:a:0", "-ac", "2", "-ar", str(SAMPLE_RATE), "-f", "f32le", "-",
    ]
    raw = subprocess.check_output(command)
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 2)


def extract_audio(
    segments: list[AudioSegment],
    clip: Clip,
    allow_gaps: bool = False,
    swap_channels: bool = False,
) -> NDArray[np.float32]:
    """Extract continuous stereo audio from a UTC coverage plan.

    Parameters
    ----------
    segments : list of AudioSegment
        Ordered recording segments and gaps.
    clip : Clip
        Desired UTC interval.
    allow_gaps : bool, optional
        Permit explicitly requested silence.
    swap_channels : bool, optional
        Correct reversed physical radio channels.

    Returns
    -------
    numpy.ndarray
        Float32 PCM with shape (samples, 2), at 8000 Hz. Channels preserve
        left/right headphone audio; no normalization or downmix.

    Raises
    ------
    ValueError
        If selected audio is missing without permission.
    """
    validate_coverage(segments, allow_gaps)
    audio = np.zeros((round(clip.duration * SAMPLE_RATE), 2), dtype=np.float32)
    for segment in segments:
        if segment.recording is None:
            continue
        first = round((segment.start - clip.start) * SAMPLE_RATE)
        last = round((segment.end - clip.start) * SAMPLE_RATE)
        samples = last - first
        if samples <= 0:
            continue
        decoded = _decode_segment(segment, samples)
        expected = samples * segment.scale
        if len(decoded) < expected - SAMPLE_RATE * GAP_TOLERANCE and not allow_gaps:
            raise ValueError("The recording ended earlier than expected")
        if not len(decoded):
            continue
        if segment.scale == 1.0:
            # At the normal zero correction, preserve decoded samples exactly.
            count = min(samples, len(decoded))
            audio[first:first + count] = decoded[:count]
        else:
            positions = np.arange(samples) * segment.scale
            source_positions = np.arange(len(decoded))
            for channel in range(2):
                audio[first:last, channel] = np.interp(
                    positions, source_positions, decoded[:, channel], right=0
                )
    return audio[:, ::-1].copy() if swap_channels else audio


def spectrogram(audio: NDArray[np.float32]) -> NDArray[np.uint8]:
    """Calculate independent scrolling spectra for the two radios.

    Parameters
    ----------
    audio : numpy.ndarray
        Stereo PCM of shape (samples, 2), sampled at 8 kHz.

    Returns
    -------
    numpy.ndarray
        Time by frequency by radio array, in 0-255, with 50 time bins
        per second and frequencies from 250 to 1250 Hz.

    Notes
    -----
    A 256-sample Hann FFT is calculated in bounded batches. The display
    uses a fixed -80 to -15 dBFS scale.
    """
    hop, fft_size = 160, 256
    padded = np.pad(audio, ((fft_size, 0), (0, 0)))
    count = math.ceil(len(audio) / hop) + 1
    frequencies = np.fft.rfftfreq(fft_size, 1 / SAMPLE_RATE)
    keep = (frequencies >= 250) & (frequencies <= 1250)
    result = np.empty((count, keep.sum(), 2), dtype=np.uint8)
    window = np.hanning(fft_size).astype(np.float32)
    for first in range(0, count, 2048):
        positions = np.arange(first, min(first + 2048, count)) * hop
        indices = np.minimum(
            positions[:, None] + np.arange(fft_size), len(padded) - 1
        )
        frames = padded[indices] * window[None, :, None]
        magnitude = np.abs(np.fft.rfft(frames, axis=1)) / (window.sum() / 2)
        db = 20 * np.log10(np.maximum(magnitude[:, keep, :], 1e-8))
        result[first:first + len(positions)] = np.clip(
            (db + 80) / 65 * 255, 0, 255
        ).astype(np.uint8)
    return result
