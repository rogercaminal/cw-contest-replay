# CW Contest Replay — contributor instructions

## Project purpose

CW Contest Replay generates synchronized 16:9 video replays of amateur-radio
CW contests from a DXLog contest database and the original stereo MP3 audio.
The main use case is SO2R/2BSIQ, with R1 and R2 operating independently.
The video should be easy to follow with headphones, including on YouTube.

## Development principles

- Prefer simple, readable, maintainable code over clever shortcuts.
- Follow the existing architecture; avoid unrelated refactoring or unnecessary
  patches, dependencies, wrappers and abstractions.
- Use Python 3.12+, type annotations and NumPy-style docstrings for functions
  and methods. Document units, assumptions, return values and relevant errors.
- Use English for project communication, documentation, source code,
  identifiers, docstrings, commit messages, web UI and video labels.
  Keep error messages and progress updates in English, including those
  returned by the HTTP API.
- Keep the Python core independent of the local web server. The frontend uses
  plain HTML, CSS and JavaScript; do not introduce a framework without a need.
- Preserve existing behavior unless a requested change requires otherwise.
  Discuss significant architectural changes before implementing them.

## Architecture

| Path | Responsibility |
| --- | --- |
| `cw_replay/models.py` | Immutable data models (QSO, Contest, Recording, Clip) |
| `cw_replay/dxlog.py` | Read-only DXN SQLite parsing and UTC timestamps |
| `cw_replay/audio.py` | MP3 metadata, audio coverage, extraction and spectrograms |
| `cw_replay/statistics.py` | Contact selection, rolling rates and log history |
| `cw_replay/routing.py` | Inferred headphone routing and RX/TX state |
| `cw_replay/dashboard.py` | Classic video layout and drawing primitives |
| `cw_replay/technical.py` | Technical Stereo layout and RX/TX indicators |
| `cw_replay/render.py` | Video rendering and FFmpeg encoding |
| `cw_replay/server.py` | Local HTTP API and export jobs |
| `web/` | Local web interface |
| `tests/` | Unit and regression tests |

## Synchronization and audio invariants

- Use the DXN from the main contest computer as the authoritative QSO log.
  Do not require the support-station DXN, CSV or Cabrillo.
- Synchronize QSO timestamps and recordings on an absolute UTC timeline.
  DXLog's MP3 ID3 comment contains a binary .NET DateTime start timestamp.
  Preserve sub-second precision. Sort recordings by start time, not filename.
- Zero offset and drift are the default. The original CQ WW CW 2026 sample
  was validated against the recording without manual correction. Any optional
  correction must be explicit; do not silently shift a recording.
- Missing audio must not shift subsequent QSOs. Preserve the UTC timeline;
  significant gaps require explicit permission to fill with silence.
- Preserve stereo and the original audio content. Do not synthesize the
  operator's CW, infer unlogged callsigns or downmix the audio.
- Audio channels correspond to the operator's ears. In separate RX, left is
  R1 and right is R2. While transmitting, the receiving radio may be routed
  to both ears. The optional channel swap must remain consistent.

## Video semantics and UI

- A QSO enters the history at its exact log timestamp, never before.
- NEXT QSO is the next logged contact strictly after the current timestamp,
  independently for each radio. It is a preview, not detected CW.
- Rolling rates (1, 10 and 60 minutes globally, 10 minutes per radio) use
  the full prior log, not just the selected clip. The valid-only option
  affects rates and counts, not the display of logged contacts.
- The QSO event timeline shows the past 30 seconds, not future contacts.
- Keep Classic available. Technical Stereo is the preferred UI selection:
  two radio panels side by side, combined chronological log, independent
  headphone spectrograms, rates and RX/TX lights.
- RX1/RX2 lights are green; TX1/TX2 lights are red. All are inferred from
  audio, not actual PTT telemetry. Identical stereo signals and channel
  mute transitions are heuristic evidence, not ground truth.
- Preserve unknown RX/TX states when evidence is insufficient. The optional
  "Assume RX1 + RX2" policy changes display only and must be labelled as
  assumed. It must never change identified TX states or the underlying
  classifier, audio or timing.
- Maintain the QSO ID-based manual selection, preview, coverage check and
  1080p export workflows. Use H.264 video and stereo AAC audio.

## Testing and local execution

Install development dependencies:

```sh
python -m pip install -e '.[dev]'
```

Run relevant checks before completing a code change:

```sh
ruff check .
ruff format --check .
python -m unittest discover -s tests -v
node --check web/app.js
```

FFmpeg, FFprobe and DejaVu Sans fonts are required for audio/video tests;
the Docker image includes them. Node is needed only for the JS syntax check.
Add targeted regression tests for new behavior, especially UTC alignment,
clip boundaries, per-radio selection, RX/TX uncertainty and stereo audio.
For rendering changes, generate a short preview and inspect the output.
Use local contest data only when appropriate; otherwise use synthetic data.
Report which checks actually ran and which could not be run.

The local application is served at http://localhost:8501:

```sh
docker compose up --build
```

For a forced rebuild, use `docker compose build --no-cache` followed by
`docker compose up --force-recreate`.

## Data, Git and releases

- Treat `contests/` as read-only input. Keep DXN files, MP3 recordings,
  CSV/Cabrillo files, generated videos and other personal contest data out
  of Git. Generated output belongs in `output/`; keep its .gitignore rules.
- Never overwrite source recordings, alter the original DXN, or delete user
  data. Do not upload recordings or contest data to external services without
  explicit authorization.
- Make focused changes. Review `git diff` and `git status` before committing.
  Do not commit, push, merge, publish, or change repository visibility unless
  the user asks for it.
- Keep README, validation notes and version metadata synchronized when
  preparing releases. Do not bump versions for unrelated edits.
- The web UI displays the release tag as `v` followed by
  `cw_replay.__version__`, including in Docker and source archives.
  Before tagging a release, verify that the tag matches this value and
  that `pyproject.toml` contains the same version without the `v` prefix.

## Evolving project instructions

- Treat AGENTS.md as a living document.
- When the user establishes a new permanent preference
  or project convention, update the relevant section.
- Remove outdated or contradictory instructions.
- Do not persist temporary or task-specific preferences.
- Inform the user whenever AGENTS.md is modified.
- Keep this document concise and up to date.
