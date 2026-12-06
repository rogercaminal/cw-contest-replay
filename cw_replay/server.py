"""Local web API for loading a contest and rendering one video at a time."""

import json
import os
import re
import threading
import uuid
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import __version__
from .audio import plan_audio, probe_recording, validate_coverage
from .dxlog import load_contest
from .models import Clip, Contest, Correction, Recording
from .render import render_video
from .statistics import best_window, select_clip

ROOT = Path(os.getenv("CONTEST_DIR", "contests")).resolve()
OUTPUT = Path(os.getenv("OUTPUT_DIR", "output")).resolve()
WEB = Path(__file__).resolve().parent.parent / "web"
JOBS: dict[str, dict] = {}
JOB_LOCK = threading.Lock()


def source_path(relative: str, extension: str) -> Path:
    """Resolve a selected source file safely inside the contest directory.

    Parameters
    ----------
    relative : str
        Relative path supplied by the local web interface.
    extension : str
        Expected extension, including the dot.

    Returns
    -------
    pathlib.Path
        Absolute path to an existing file.

    Raises
    ------
    ValueError
        If the path is outside the contest directory or has the wrong type.
    """
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT) or not path.is_file():
        raise ValueError("File unavailable in contests/")
    if path.suffix.lower() != extension:
        raise ValueError(f"The file must have the {extension} extension")
    return path


def inspect_sources(data: dict) -> tuple[Contest, list[Recording], list[str]]:
    """Load the main DXN and validate each selected MP3.

    Parameters
    ----------
    data : dict
        Request with log path and list of audio paths.

    Returns
    -------
    Contest
        Parsed original contest log.
    list of Recording
        Successfully inspected recordings, sorted by UTC.
    list of str
        Individual recording validation errors.
    """
    contest = load_contest(source_path(data["log"], ".dxn"))
    recordings, errors = [], []
    for relative in dict.fromkeys(data["audio"]):
        try:
            recordings.append(probe_recording(source_path(relative, ".mp3")))
        except Exception as exc:
            errors.append(f"{relative}: {exc}")
    recordings.sort(key=lambda recording: recording.start)
    return contest, recordings, errors


def run_job(
    job_id: str,
    contest: Contest,
    recordings: list[Recording],
    clip: Clip,
    data: dict,
) -> None:
    """Render a job in the background and update its visible progress.

    Parameters
    ----------
    job_id : str
        Unique rendering job identifier.
    contest : Contest
        Full original log.
    recordings : list of Recording
        Validated input audio.
    clip : Clip
        Requested UTC excerpt.
    data : dict
        Export settings selected in the local web interface.
    """
    def progress(fraction: float, message: str) -> None:
        """Update the job status under the shared lock.

        Parameters
        ----------
        fraction : float
            Completion fraction from zero to one.
        message : str
            Progress message.
        """
        with JOB_LOCK:
            JOBS[job_id].update(progress=fraction, message=message)

    try:
        call = re.sub(r"[^A-Za-z0-9_-]", "", contest.call)
        first, last = int(data["first"]), int(data["last"])
        mode = "preview" if data["preview"] else "1080p"
        name = f"{call}_QSO{first}-{last}_{mode}_{job_id[:8]}.mp4"
        render_video(
            contest, recordings, clip, OUTPUT / name,
            correction=Correction(float(data["offset"]), float(data["drift"])),
            allow_gaps=bool(data["gaps"]),
            valid_only=bool(data["valid"]),
            swap_channels=bool(data["swap"]),
            preview=bool(data["preview"]),
            title=str(data.get("title", ""))[:65] or None,
            style=str(data.get("style", "classic")),
            assume_rx=bool(data.get("assume_rx", False)),
            progress=progress,
        )
        with JOB_LOCK:
            JOBS[job_id].update(status="done", file=name, progress=1)
    except Exception as exc:
        with JOB_LOCK:
            JOBS[job_id].update(status="error", message=str(exc))


class Handler(BaseHTTPRequestHandler):
    """Serve static application assets, JSON endpoints and completed MP4s."""

    def send_json(self, value: object, status: int = 200) -> None:
        """Return a UTF-8 JSON response.

        Parameters
        ----------
        value : object
            JSON-serializable response.
        status : int, optional
            HTTP status code.
        """
        body = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_asset(self, name: str, content_type: str) -> None:
        """Serve an allowlisted static frontend asset.

        Parameters
        ----------
        name : str
            Filename inside the web directory.
        content_type : str
            HTTP MIME type.
        """
        body = (WEB / name).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_video(self, name: str) -> None:
        """Serve a finished MP4, including single byte-range requests.

        Parameters
        ----------
        name : str
            URL-decoded output filename.
        """
        path = (OUTPUT / name).resolve()
        if (
            not path.is_relative_to(OUTPUT)
            or not path.is_file()
            or path.suffix != ".mp4"
            or ".partial." in name
        ):
            self.send_error(404)
            return
        size = path.stat().st_size
        first, last = 0, size - 1
        range_header = self.headers.get("Range", "")
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header)
        if match:
            if match[1]:
                first = int(match[1])
                if match[2]:
                    last = min(last, int(match[2]))
            elif match[2]:
                first = max(0, size - int(match[2]))
            if first > last:
                self.send_error(416)
                return
        self.send_response(206 if match else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        if match:
            self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
        self.send_header("Content-Length", str(last - first + 1))
        self.end_headers()
        try:
            with path.open("rb") as file:
                file.seek(first)
                remaining = last - first + 1
                while remaining:
                    chunk = file.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            # The user can seek or close the video player at any moment.
            pass

    def do_GET(self) -> None:  # noqa: N802
        """Handle read-only HTTP requests."""
        path = urlparse(self.path).path
        assets = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript; charset=utf-8"),
            "/styles.css": ("styles.css", "text/css; charset=utf-8"),
        }
        if path in assets:
            self.send_asset(*assets[path])
        elif path == "/api/files":
            files = [
                str(item.relative_to(ROOT))
                for item in ROOT.rglob("*")
                if item.is_file()
                and item.resolve().is_relative_to(ROOT)
                and item.suffix.lower() in (".dxn", ".mp3")
            ]
            self.send_json({
                "version": f"v{__version__}",
                "logs": sorted(f for f in files if f.lower().endswith(".dxn")),
                "audio": sorted(f for f in files if f.lower().endswith(".mp3")),
            })
        elif path.startswith("/api/job/"):
            with JOB_LOCK:
                job = JOBS.get(path.rsplit("/", 1)[-1], {}).copy()
            self.send_json(job or {"status": "error", "message": "Unknown job"})
        elif path.startswith("/video/"):
            self.send_video(unquote(path[len("/video/"):]))
        else:
            self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        """Inspect a contest, check audio coverage or start a render."""
        if self.path not in ("/api/inspect", "/api/best", "/api/plan", "/api/render"):
            self.send_error(404)
            return
        try:
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise ValueError("Expected a JSON request")
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 100000:
                raise ValueError("Invalid request")
            data = json.loads(self.rfile.read(size))
            if self.path == "/api/best":
                contest = load_contest(source_path(data["log"], ".dxn"))
                best = best_window(contest.qsos, float(data["seconds"]), bool(data["valid"]))
                self.send_json(asdict(best) if best else {})
                return
            contest, recordings, errors = inspect_sources(data)
            if self.path == "/api/inspect":
                self.send_json({
                    "log": asdict(contest),
                    "recordings": [
                        dict(name=r.name, start=r.start, duration=r.duration, rate=r.sample_rate)
                        for r in recordings
                    ],
                    "errors": errors,
                })
                return

            clip = select_clip(
                contest.qsos, int(data["first"]), int(data["last"]),
                float(data["before"]), float(data["after"]),
            )
            if not recordings:
                raise ValueError("No valid recordings")
            if data.get("preview") and data.get("sample"):
                clip = Clip(clip.start, min(clip.end, clip.start + 30))
            correction = Correction(float(data["offset"]), float(data["drift"]))
            segments = plan_audio(recordings, clip, correction)
            if self.path == "/api/plan":
                self.send_json({
                    "start": clip.start, "end": clip.end,
                    "segments": [
                        dict(
                            start=s.start, end=s.end, pos=s.position,
                            file=s.recording.name if s.recording else None,
                        )
                        for s in segments
                    ],
                    "errors": errors,
                })
                return

            validate_coverage(segments, bool(data["gaps"]))
            with JOB_LOCK:
                if any(job["status"] == "running" for job in JOBS.values()):
                    raise ValueError("An export is already in progress")
                job_id = uuid.uuid4().hex
                JOBS[job_id] = {"status": "running", "progress": 0, "message": "Preparing"}
            threading.Thread(
                target=run_job,
                args=(job_id, contest, recordings, clip, data),
                daemon=True,
            ).start()
            self.send_json({"job": job_id})
        except Exception as exc:
            self.send_json({"error": str(exc)}, 400)


def main() -> None:
    """Start the local web server on port 8501."""
    ROOT.mkdir(parents=True, exist_ok=True)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    print("CW Contest Replay — http://localhost:8501", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8501), Handler).serve_forever()


if __name__ == "__main__":
    main()
