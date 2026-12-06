"""Render a selected contest clip as an H.264 MP4 with original stereo RX audio."""

import math
import subprocess
import wave
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .audio import SAMPLE_RATE, extract_audio, plan_audio
from .dashboard import Dashboard
from .models import Clip, Contest, Correction, Recording
from .technical import TechnicalStereo

Progress = Callable[[float, str], None]


def _ignore_progress(fraction: float, message: str) -> None:
    """Discard optional progress notifications.

    Parameters
    ----------
    fraction : float
        Completion from zero to one.
    message : str
        Human-readable progress text.
    """


def render_video(
    contest: Contest,
    recordings: list[Recording],
    clip: Clip,
    output: Path,
    *,
    correction: Correction = Correction(),
    allow_gaps: bool = False,
    valid_only: bool = False,
    swap_channels: bool = False,
    preview: bool = False,
    title: str | None = None,
    style: str = "classic",
    assume_rx: bool = False,
    progress: Progress = _ignore_progress,
) -> Path:
    """Render and atomically publish a synchronized MP4.

    Parameters
    ----------
    contest : Contest
        Complete original log.
    recordings : list of Recording
        Validated source recordings.
    clip : Clip
        UTC excerpt selected from the original log.
    output : pathlib.Path
        Destination MP4, in an existing output directory.
    correction : Correction, optional
        Offset and drift correction; defaults to zero.
    allow_gaps : bool, optional
        Allow actual missing audio to be represented as silence.
    valid_only : bool, optional
        Exclude invalid, duplicate and X-QSO contacts from statistics.
    swap_channels : bool, optional
        Flip reversed physical radio channels.
    preview : bool, optional
        Use 960 x 540 at 15 FPS instead of 1920 x 1080 at 30 FPS.
    title : str or None, optional
        Custom heading for the dashboard.
    style : {"classic", "technical"}, optional
        Video dashboard layout. Technical includes inferred RX/TX lights.
    assume_rx : bool, optional
        Display both RX lights for uncertain routing in Technical Stereo.
        Has no effect on the classic layout or audio.
    progress : callable, optional
        Called with a completion fraction and status message.

    Returns
    -------
    pathlib.Path
        Finished MP4 path.

    Raises
    ------
    ValueError
        If coverage or input parameters are invalid.
    RuntimeError
        If FFmpeg fails to produce the video.

    Notes
    -----
    No callsign decoding or timing inference is performed. The log and
    audio are joined solely on their UTC timeline. Output is written to
    a temporary MP4 and renamed only on successful completion.
    """
    progress(0.02, "Extraient l'àudio estèreo")
    segments = plan_audio(recordings, clip, correction)
    audio = extract_audio(segments, clip, allow_gaps, swap_channels)

    width, fps = (960, 15) if preview else (1920, 30)
    progress(0.10, "Calculant espectrogrames")
    if style == "technical":
        dashboard = TechnicalStereo(
            contest, audio, clip, width, valid_only, title, assume_rx=assume_rx
        )
    elif style == "classic":
        dashboard = Dashboard(contest, audio, clip, width, valid_only, title)
    else:
        raise ValueError("Estil de vídeo desconegut")

    wav_path = output.with_suffix(".wav")
    temp_path = output.with_suffix(".partial.mp4")
    duration = len(audio) / SAMPLE_RATE
    frames = math.ceil(duration * fps)
    try:
        with wave.open(str(wav_path), "wb") as wav:
            wav.setnchannels(2)
            wav.setsampwidth(2)
            wav.setframerate(SAMPLE_RATE)
            samples = (np.clip(audio, -1, 0.999969) * 32768).astype("<i2")
            wav.writeframes(samples.tobytes())
        command = [
            "ffmpeg", "-nostdin", "-y", "-v", "error",
            "-f", "rawvideo", "-pixel_format", "rgb24",
            "-video_size", f"{width}x{width * 9 // 16}", "-framerate", str(fps),
            "-i", "-", "-i", str(wav_path), "-c:v", "libx264", "-threads", "4",
            "-preset", "ultrafast" if preview else "veryfast",
            "-crf", "27" if preview else "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "320k",
            "-movflags", "+faststart", "-t", f"{duration:.6f}", str(temp_path),
        ]
        process = subprocess.Popen(command, stdin=subprocess.PIPE)
        try:
            if process.stdin is None:
                raise RuntimeError("No s'ha pogut obrir FFmpeg")
            for index in range(frames):
                process.stdin.write(dashboard.frame(index / fps).tobytes())
                if index % fps == 0:
                    progress(
                        0.12 + 0.85 * index / frames,
                        f"Renderitzant {index / fps:.0f} / {duration:.0f} s",
                    )
            process.stdin.close()
            if process.wait():
                raise RuntimeError("FFmpeg ha fallat")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            if process.stdin is not None and not process.stdin.closed:
                process.stdin.close()
        temp_path.replace(output)
        progress(1.0, "Vídeo preparat")
    finally:
        wav_path.unlink(missing_ok=True)
        temp_path.unlink(missing_ok=True)
    return output
