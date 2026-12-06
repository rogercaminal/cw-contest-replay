# Validation — v0.3.0

- 9 automated unit/regression tests passed (UTC decoding, selection, rates,
  gap/overlap handling, clock correction, stereo samples and spectra).
- Python compile and AST checks: no syntax errors, missing function
  docstrings/parameter sections, obvious unused imports or >100-character
  lines in the library modules.
- JavaScript: Node syntax check passed.
- Real data: DXN parsed 9,522 contacts. MP3 0002 start:
  2026-11-27 23:57:21.991704 UTC. N3AM (QSO ID 3) at MP3 time 239.605 s;
  LY6O (ID 4) at 258.168 s. No manual offset was applied.
- Real-data video: 30-second preview (960×540, 15 FPS) and 4-second
  full-resolution export (1920×1080, 30 FPS); FFprobe confirmed H.264,
  AAC stereo and exact requested durations.
- Real-data HTTP integration: file scan, inspect, best-window selection,
  coverage planning, background render, MP4 byte-range streaming passed.
- Best 10-minute window for all registered contacts: IDs 188–256, 69 QSOs,
  36 R1 / 33 R2 (regardless of audio coverage).

Not run in this environment: Docker build/start (Docker unavailable),
Ruff (not installed, package installation unavailable), full browser test
(Chromium executable unavailable). These are pending on a Mac or a
development machine. This MVP does not claim validation of the other
four MP3 recordings or all possible DXLog schema versions.

## v0.3.1 — Next QSO

- 11 unit and regression tests passed (9 existing, 2 added).
- The new lookup returns the first strictly future timestamp for each physical
  radio; includes duplicate/excluded QSOs, regardless of the rate filter.
- Real-data check: just before LY6O is logged, R1 shows LY6O and R2 DG0BGZ.
  At the timestamp, LY6O moves into R1 history, R1 advances to 4O3A and R2
  remains DG0BGZ.
- Generated and visually inspected a real-data frame; a six-second H.264
  preview retains AAC stereo and the requested duration.
- JavaScript syntax and Python compilation passed. Docker, Ruff and the full
  browser workflow were not rerun.

## v0.4.0 — Technical Stereo and routing

- 17 tests passed, including six synthetic routing tests (separate RX,
  mono TX1/TX2 with mute anchors, unknown/ambiguous mono, silence, swapping).
- The real 600-second sample from MP3 second 2500 yielded 31.13% RX_BOTH,
  28.85% TX1, 31.63% TX2, 3.97% TX_UNKNOWN, 4.43% UNKNOWN.
  These are classifier outputs, not measured PTT accuracy.
- Rendered and inspected all three identifiable visual states, and verified
  a 15-second Technical Stereo and 2-second Classic H.264/AAC stereo export.
- Python compilation and JavaScript syntax checked. Docker and full browser
  tests and Ruff remain unverified in this environment.
- Final 1080p Technical Stereo smoke test also produced a four-second
  H.264 video at 30 FPS with AAC stereo.

## v0.4.1 — Display fallback

- 19 tests passed, including both unknown states and preservation of all
  known routing states under either display policy.
- Synthetic WAV with independent RX followed by unanchored mono: both
  Technical Stereo modes rendered H.264/AAC stereo, with correct light
  colors checked directly in the generated frames. Audio hashes match.
- Default remains unchanged; the new option changes display only.
- Python compilation and JS syntax checked. Original contest MP3 was
  not available in the restored workspace, so this release was tested
  with synthetic audio rather than rerunning the real-data smoke test.
  Docker, full browser and Ruff remain unverified.
