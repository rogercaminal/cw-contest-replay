# CW Contest Replay — v0.4.1

[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-blue.svg)](LICENSE)

Generate synchronized 2BSIQ replay videos from a DXLog contest database and
the original stereo RX recordings. During separate reception, R1 is on the
left and R2 is on the right. The replay preserves the original audio and adds
each callsign to the on-screen log at its recorded QSO timestamp.

## 1. Run on Windows or macOS with Docker

- **Windows:** Install and start Docker Desktop with the WSL 2 backend.
  If the Docker Desktop menu offers **Switch to Linux containers**, select
  it. Run the commands below from PowerShell. [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/)
- **macOS:** Install and start Docker Desktop for your Mac (Intel or Apple
  silicon). Run the commands below from Terminal. [Docker Desktop for Mac](https://docs.docker.com/desktop/setup/install/mac-install/)

1. Extract the ZIP archive.
2. Copy the **DXN from the main contest computer** and the DXLog MP3 recordings
   into `contests/`. You can create a subfolder per contest. The main DXN
   contains the required log data, so you can leave Cabrillo, CSV and the
   support station's DXN out.
3. In PowerShell or Terminal, change to the extracted folder that contains
   `compose.yaml` and run:

   ```sh
   docker compose up --build
   ```

4. Open [http://localhost:8501](http://localhost:8501).
5. Select the DXN and the MP3 recordings, then click **Load contest**. For
   EF6T CQ WW CW 2026, deselect the 0001 test recording if you copied it.
6. Select a clip.
   - Search for a callsign or QSO ID and click **Start** or **End**.
   - Enter the QSO IDs directly or click the QSO rate chart.
   - To find the highest-rate window, choose 1, 5, 10, 15, 30 or 60 minutes
     and click **Find highest-rate interval**.
   - Adjust the lead-in and lead-out around the selected QSOs. The clip
     duration can differ from the suggested window. Automatic selection
     leaves room for these margins within the 60-minute export limit.
   - The best-window result shows its own QSO count and rate. The selected
     clip summary shows the average QSO/h including the lead-in and lead-out.
     Both respect **Valid QSOs only**.
7. Select **Technical Stereo** or **Classic**. Use **Check audio coverage**,
   then preview 30 seconds or the full clip before exporting at 1080p.
8. The app saves the MP4 in `output/`. You can play or download it from the
   interface. The recordings stay on your machine.

Press Ctrl+C to stop the server. Run `docker compose up` to restart it.
The first build needs an internet connection to download the image and
dependencies.

## 2. Synchronization

The replay uses absolute UTC timestamps to align the log and recordings.

- The original SQLite DXN supplies sub-second timestamps, frequencies, radio
  IDs and QSO data.
- The MP3 ID3 comment gives the recording start time as a binary .NET
  DateTime written by DXLog.
- The app sorts MP3s by their recorded start times and locates each audio
  segment independently. Gaps preserve the timing of subsequent QSOs.
- The recording computers should have synchronized clocks. In the EF6T
  sample, zero offset and zero drift matched manual verification. Zero is
  the default for both corrections.
- Use the offset control if you find a constant timing difference. A positive
  offset reads from a later position in the MP3. The optional drift is
  measured in seconds per hour relative to each file's start. Positive drift
  consumes more audio per second.
- The app preserves stereo separation. Enable **Swap input channels** if a
  recording uses the opposite channel order.
- Gaps longer than 0.25 seconds block export by default. Enable **Fill audio
  gaps with silence** to allow them. Short gaps also preserve the original
  timeline.
- Alignment uses timestamps alone. The app takes callsigns from the DXN
  and preserves the original RX audio without synthesizing the operator's CW.

## 3. Read the replay

- **NEXT QSO** shows the next logged callsign for each radio until that QSO
  enters the log. It shows a dash when the radio has no remaining contacts.
  This preview uses the DXN and leaves the rate and history unchanged.
- R1 is blue and R2 is orange. In Technical Stereo, the spectrograms show the
  headphone channels alongside the estimated routing at the current time.
- **RX1/RX2** lights are green and show estimated active reception.
  **TX1/TX2** lights are red and show the probable transmitting radio. While
  one radio is transmitting, both ears are assumed to hear the other radio.
- The routing estimator compares channels in 20 ms blocks and looks for a
  brief channel mute at the end of duplicated audio. RX/TX activity is
  inferred from headphone audio without PTT telemetry. `TX ? · MONO RX` means the channels
  contain duplicated audio and the transmitter is unknown. `ROUTE UNKNOWN`
  means the available evidence is insufficient. Clip boundaries, silence and
  other SO2R configurations can produce ambiguous states. The lights affect
  presentation only.
- **Uncertain RX/TX states** defaults to **Show unknown state (default)**.
  Selecting **Assume RX1 + RX2** lights both RX indicators, leaves TX off and
  displays `RX1 + RX2 ASSUMED` for ambiguous states, including mono audio
  with an unidentified transmitter. Identified TX states are preserved.
- The rolling rates use logged contacts over 1, 10 and 60 minutes, including
  log history before the clip. Each radio has its own 10-minute rate.
- `+` indicates a new CQ WW multiplier on the band (zone or country).
  `×` marks an excluded, duplicate or invalid QSO.
- **Valid QSOs only** excludes those marked contacts from rates and counts.
  The log still shows them.

## 4. Python API

The Python modules run independently of the web server and use NumPy-style
docstrings. Run this example from the project root:

```python
from pathlib import Path

from cw_replay.audio import probe_recording
from cw_replay.dxlog import load_contest
from cw_replay.render import render_video
from cw_replay.statistics import select_clip

directory = Path("contests/CQWW")
contest = load_contest(directory / "EF6T_CQWWCW_2026.dxn")
recordings = [
    probe_recording(path)
    for path in sorted(directory.glob("*.mp3"))
    if not path.name.endswith("_0001.mp3")  # Exclude it only if it is a test recording.
]

clip = select_clip(contest.qsos, first=10, last=50, before=8, after=3)
render_video(
    contest,
    recordings,
    clip,
    Path("output/fragment.mp4"),
    preview=True,
    style="technical",
    assume_rx=False,
)
```

| Module | Responsibility |
|---|---|
| `models.py` | Immutable data models for QSOs, contests, recordings and clips |
| `dxlog.py` | Read-only SQLite parsing and UTC timestamps |
| `audio.py` | Metadata, coverage, stereo extraction and spectrograms |
| `statistics.py` | QSO selection, rolling rates and history |
| `dashboard.py` | Classic layout and drawing primitives |
| `technical.py` | Technical Stereo layout and RX/TX indicators |
| `routing.py` | Headphone routing estimation from audio |
| `render.py` | Video rendering and MP4 encoding with FFmpeg |
| `server.py` | Local HTTP endpoints and export jobs |
| `web/` | Plain HTML, CSS and JavaScript |

Use `help(select_clip)` to read the function's docstring. Install the Python
core with `pip install -e .`. The web interface uses the project root.
The Docker image includes FFmpeg, FFprobe and DejaVu Sans fonts.

## 5. Development and tests

```sh
python -m pip install -e '.[dev]'
ruff check .
ruff format --check .
python -m unittest discover -s tests -v
node --check web/app.js
```

Use `ruff check --fix .` and `ruff format .` to apply automatic fixes and
formatting. Audio tests require FFmpeg on the PATH. The Docker image contains
runtime dependencies. Node is only needed for the JavaScript syntax check.

## 6. Scope and limitations

- Validation used a CQ WW CW 2026 DXN with R1/R2 radio IDs and an original
  MP3. Other DXN schemas or radio IDs may require changes.
- Automatic multiplier tracking supports CQ WW.
- The local server supports one user and one export at a time. Run it locally.
- Exports can be up to 60 minutes, and samples can be up to 30 seconds.
- Audio is processed as 8 kHz stereo, matching the original DXLog sample.
  The MP4 uses H.264 video and stereo AAC audio.
- The private contest logs and recordings used for validation stay outside
  the repository.
- Previews are 960 × 540 at 15 FPS. Exports are 1920 × 1080 at 30 FPS.
  Both preserve the original timeline, including periods of silence.

## 7. License

Copyright (C) 2026 Roger Caminal.

CW Contest Replay is licensed under the PolyForm Noncommercial License 1.0.0
(`PolyForm-Noncommercial-1.0.0`). See [LICENSE](LICENSE) for the full license text.

Third-party dependencies retain their respective licenses. Contest logs and
recordings are not covered by this software license.
