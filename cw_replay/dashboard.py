"""Build the 2BSIQ visual layout from log history, next contacts and RX audio."""

from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw, ImageFont

from .audio import spectrogram
from .dxlog import format_utc
from .models import Clip, Contest, Radio
from .statistics import Statistics

COLORS = {"R1": "#49c7ff", "R2": "#ffbd65"}
BACKGROUND = "#0a101b"
PANEL = "#131e2d"
MUTED = "#95a7bc"
WHITE = "#f0f5fa"
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
BASE_WIDTH = 1280


class Dashboard:
    """Render a video frame with completed contact history and next-QSO labels.

    Parameters
    ----------
    contest : Contest
        Complete contest log.
    audio : numpy.ndarray
        Selected stereo PCM, R1 left and R2 right.
    clip : Clip
        UTC interval corresponding to the audio.
    width : int, optional
        Video width; height is derived from a 16:9 aspect ratio.
    valid_only : bool, optional
        Count only valid QSOs in rates.
    title : str or None, optional
        Custom title, or a generic contest title.
    """

    def __init__(
        self,
        contest: Contest,
        audio: NDArray[np.float32],
        clip: Clip,
        width: int = 1920,
        valid_only: bool = False,
        title: str | None = None,
    ) -> None:
        self.clip = clip
        self.stats = Statistics(contest.qsos, valid_only)
        self.spec = spectrogram(audio)
        self.width = width
        self.height = width * 9 // 16
        self.scale = width / BASE_WIDTH
        self.fonts: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}
        self.title = title or f"{contest.call} / CW CONTEST REPLAY"
        self.base = Image.new("RGB", (self.width, self.height), BACKGROUND)
        self.draw = ImageDraw.Draw(self.base)
        self._draw_static(valid_only)

    def _px(self, value: float) -> int:
        """Scale a logical layout coordinate to the output resolution.

        Parameters
        ----------
        value : float
            Pixel coordinate at the 1280-pixel reference width.

        Returns
        -------
        int
            Scaled pixel coordinate.
        """
        return round(value * self.scale)

    def _font(self, size: int, bold: bool) -> ImageFont.FreeTypeFont:
        """Get a cached DejaVu Sans font.

        Parameters
        ----------
        size : int
            Logical font height in pixels.
        bold : bool
            Choose the bold typeface.

        Returns
        -------
        PIL.ImageFont.FreeTypeFont
            Font for the current output resolution.
        """
        key = (size, bold)
        if key not in self.fonts:
            name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
            self.fonts[key] = ImageFont.truetype(
                str(FONT_DIR / name), max(1, self._px(size))
            )
        return self.fonts[key]

    def _text(
        self, x: float, y: float, value: object, size: int = 16,
        color: str = WHITE, bold: bool = False, anchor: str = "la",
    ) -> None:
        """Draw text at a logical layout position.

        Parameters
        ----------
        x, y : float
            Coordinates in the reference layout.
        value : object
            Text or number to display.
        size : int, optional
            Logical font size.
        color : str, optional
            Fill color.
        bold : bool, optional
            Whether to use bold type.
        anchor : str, optional
            Pillow text anchor.
        """
        self.draw.text(
            (self._px(x), self._px(y)), str(value),
            font=self._font(size, bold), fill=color, anchor=anchor,
        )

    def _rect(
        self, x: float, y: float, x2: float, y2: float,
        color: str, radius: int = 0,
    ) -> None:
        """Draw a rectangle at logical coordinates.

        Parameters
        ----------
        x, y, x2, y2 : float
            Bounding coordinates of the rectangle.
        color : str
            Fill color.
        radius : int, optional
            Corner radius in logical pixels.
        """
        bounds = tuple(self._px(v) for v in (x, y, x2, y2))
        if radius:
            self.draw.rounded_rectangle(bounds, radius=self._px(radius), fill=color)
        else:
            self.draw.rectangle(bounds, fill=color)

    def _draw_static(self, valid_only: bool) -> None:
        """Draw immutable labels and panels.

        Parameters
        ----------
        valid_only : bool
            Whether the exported rates exclude invalid contacts.
        """
        size = 26
        while size > 12:
            if self.draw.textlength(self.title, font=self._font(size, True)) <= self._px(850):
                break
            size -= 1
        self._text(32, 22, self.title, size, bold=True)
        self._text(
            34, 58, "2BSIQ  •  STEREO RX AUDIO  •  HEADPHONES RECOMMENDED", 13, MUTED
        )
        for index, radio in enumerate(COLORS):
            x = 32 + index * 616
            color = COLORS[radio]
            self._rect(x, 92, x + 600, 500, PANEL, 12)
            self._rect(x + 1, 92, x + 599, 96, color, 2)
            channel = "LEFT" if index == 0 else "RIGHT"
            self._text(x + 20, 111, f"{radio}  /  {channel}", 18, color, True)
            self._text(x + 260, 115, "NEXT QSO", 12, MUTED, True)
            self._text(x + 20, 165, "RX SPECTROGRAM  /  5 SEC", 12, MUTED)
            self._text(x + 20, 263, "1250–250 Hz", 10, MUTED)
            self._text(x + 580, 263, "NOW", 10, MUTED, anchor="ra")
            for column, label in (
                (20, "UTC"), (140, "CALLSIGN"), (350, "BAND"),
                (435, "ZONE"), (500, "DXCC"),
            ):
                self._text(x + column, 292, label, 12, MUTED, True)

        self._rect(32, 515, 1248, 646, PANEL, 12)
        for x, label in (
            (52, "RATE  /  1 MIN"), (235, "RATE  /  10 MIN"),
            (420, "RATE  /  60 MIN"), (605, "CLIP QSOs"),
            (815, "2BSIQ  /  LAST 30 SEC"),
        ):
            self._text(x, 533, label, 13, MUTED, True)
        self._text(850, 618, "−30 s", 10, MUTED)
        self._text(1225, 618, "NOW", 10, MUTED, anchor="ra")
        mode = "VALID CONTACTS ONLY" if valid_only else "ALL LOGGED CONTACTS"
        self._text(35, 670, f"RATE: {mode}  ·  + NEW MULT  × DUPE/EXCLUDED", 12, MUTED)
        self._text(1245, 670, "RX ONLY  ·  NO TX SIDETONE", 12, MUTED, anchor="ra")

    def _draw_spectrum(
        self, image: Image.Image, elapsed: float, channel: int,
        seconds: int = 5, box: tuple[int, int, int, int] | None = None,
    ) -> None:
        """Draw a scrolling spectrum of measured headphone audio.

        Parameters
        ----------
        image : PIL.Image.Image
            Current output frame.
        elapsed : float
            Seconds from the start of the video.
        channel : int
            Stereo channel index (0 = left, 1 = right).
        seconds : int, optional
            Duration of the scrolling view.
        box : tuple of int or None, optional
            Logical x, y, width and height; None uses the classic layout.
        """
        index = min(len(self.spec), max(0, int(elapsed * 50) + 1))
        bins = seconds * 50
        values = self.spec[max(0, index - bins):index, :, channel]
        raster = np.zeros((self.spec.shape[1], bins), np.uint8)
        if len(values):
            raster[:, -len(values):] = values.T[::-1]
        intensity = (raster.astype(np.float32) / 255) ** 1.3
        hue = np.array([73, 199, 255] if channel == 0 else [255, 189, 101])
        pixels = np.clip(
            np.array([4, 9, 17]) + intensity[:, :, None] * hue, 0, 255
        ).astype(np.uint8)
        x, y, width, height = box or (52 + channel * 616, 179, 560, 82)
        spectrum = Image.fromarray(pixels).resize(
            (self._px(width), self._px(height)), Image.Resampling.BILINEAR
        )
        image.paste(spectrum, (self._px(x), self._px(y)))

    def _draw_radio(
        self, image: Image.Image, time: float, elapsed: float, radio: Radio, index: int
    ) -> None:
        """Draw one radio's next contact, spectrum, history and current rate.

        Parameters
        ----------
        image : PIL.Image.Image
            Current output frame.
        time : float
            Unix UTC timestamp of the current video frame.
        elapsed : float
            Video time in seconds.
        radio : Radio
            Radio identifier.
        index : int
            Corresponding stereo channel index.
        """
        x = 32 + index * 616
        color = COLORS[radio]
        upcoming = self.stats.next_qso(time, radio)
        callsign = upcoming.call if upcoming else "—"
        size = 21
        while size > 10 and self.draw.textlength(
            callsign, font=self._font(size, True)
        ) > self._px(225):
            size -= 1
        self._text(x + 580, 109, callsign, size, color, True, "ra")
        recent = self.stats.recent(time, radio)
        frequency = "—"
        if recent:
            last = recent[0]
            frequency = f"{last.band} m  •  {last.freq:.2f} kHz"
        self._text(x + 20, 135, frequency, 21, bold=True)
        self._text(
            x + 580, 135, f"{self.stats.rate(time, 600, radio)} QSO/h",
            21, color, True, "ra",
        )
        self._draw_spectrum(image, elapsed, index)
        for row, qso in enumerate(recent):
            y = 318 + row * 33
            if row == 0:
                highlight = "#20364a" if index == 0 else "#3c3024"
                self._rect(x + 10, y - 3, x + 590, y + 28, highlight, 5)
            mark = " ×" if not qso.valid else (" +" if qso.mult else "")
            self._text(x + 20, y, format_utc(qso.t, "%H:%M:%S"), 15, MUTED)
            self._text(x + 140, y, qso.call + mark, 18, color if row == 0 else WHITE, True)
            self._text(x + 350, y, qso.band + "m", 15)
            self._text(x + 435, y, qso.zone, 15)
            self._text(x + 500, y, qso.dxcc, 15)

    def _draw_statistics(self, time: float, elapsed: float) -> None:
        """Draw rolling rates, clip count and the per-radio QSO timeline.

        Parameters
        ----------
        time : float
            Current Unix UTC timestamp.
        elapsed : float
            Seconds from clip start.
        """
        for x, window in ((52, 60), (235, 600), (420, 3600)):
            self._text(x, 557, self.stats.rate(time, window), 40, bold=True)
            self._text(x, 609, "QSO/h", 12, MUTED)
        self._text(605, 557, self.stats.clip_count(time, self.clip.start), 40, bold=True)
        self._text(605, 609, "IN THIS CLIP", 12, MUTED)
        for index, radio in enumerate(COLORS):
            y = 570 + 29 * index
            self._text(815, y - 8, radio, 12, COLORS[radio], True)
            self._rect(850, y, 1225, y + 1, "#39495c")
            for event in self.stats.events(time, radio):
                x = 850 + (event - time + 30) / 30 * 375
                self._rect(x - 2, y - 7, x + 2, y + 7, COLORS[radio], 2)
        self._rect(32, 694, 1248, 699, "#304056", 2)
        progress = min(1.0, elapsed / self.clip.duration)
        self._rect(32, 694, 32 + 1216 * progress, 699, "#d9e5f1", 2)

    def frame(self, elapsed: float) -> Image.Image:
        """Render the dashboard at the requested clip time.

        Parameters
        ----------
        elapsed : float
            Time from the beginning of the clip, in seconds.

        Returns
        -------
        PIL.Image.Image
            RGB video frame at the configured resolution.
        """
        image = self.base.copy()
        self.draw = ImageDraw.Draw(image)
        time = self.clip.start + elapsed
        self._text(1245, 25, format_utc(time) + " UTC", 23, bold=True, anchor="ra")
        self._text(1245, 59, "LOG TIMESTAMP  /  UTC", 12, MUTED, anchor="ra")
        for index, radio in enumerate(COLORS):
            self._draw_radio(image, time, elapsed, radio, index)
        self._draw_statistics(time, elapsed)
        return image
