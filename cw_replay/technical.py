"""Technical Stereo dashboard with inferred receive/transmit indicators."""

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw

from .dashboard import COLORS, MUTED, WHITE, Dashboard
from .dxlog import format_utc
from .models import Clip, Contest
from .routing import Route, display_route, infer_routing, route_at


class TechnicalStereo(Dashboard):
    """Render side-by-side radios, a shared log and inferred RX/TX lights.

    Parameters
    ----------
    contest : Contest
        Complete DXLog contest.
    audio : numpy.ndarray
        Stereo headphone PCM at 8 kHz.
    clip : Clip
        UTC excerpt matching audio.
    width : int, optional
        Output resolution width.
    valid_only : bool, optional
        Exclude invalid contacts from rate statistics.
    title : str or None, optional
        Custom dashboard title.
    assume_rx : bool, optional
        Show RX1 and RX2 when routing is uncertain, labelled as assumed.
    """

    def __init__(
        self, contest: Contest, audio: NDArray[np.float32], clip: Clip,
        width: int = 1920, valid_only: bool = False, title: str | None = None,
        *, assume_rx: bool = False,
    ) -> None:
        super().__init__(contest, audio, clip, width, valid_only, title)
        self.routes = infer_routing(audio)
        self.assume_rx = assume_rx

    def _draw_static(self, valid_only: bool) -> None:
        """Draw the fixed panels, headers and labels.

        Parameters
        ----------
        valid_only : bool
            Whether rates count valid contacts only.
        """
        self._rect(0, 0, 1279, 719, "#0c151b")
        size = 26
        while size > 10 and self.draw.textlength(
            self.title, font=self._font(size, True)
        ) > self._px(680):
            size -= 1
        self._text(32, 22, self.title, size, bold=True)
        self._text(34, 57, "2BSIQ  /  STEREO RX  /  HEADPHONES RECOMMENDED", 13, MUTED)
        self._text(1245, 57, "LOG TIMESTAMP  /  UTC", 12, MUTED, anchor="ra")
        self._rect(32, 87, 1248, 88, "#34474d")

        for index, radio in enumerate(COLORS):
            x = 32 + index * 616
            self._rect(x, 98, x + 600, 336, "#12232b", 8)
            self._rect(x, 98, x + 600, 102, COLORS[radio], 2)
            self._text(x + 18, 113, radio, 16, COLORS[radio], True)
            self._text(x + 18, 145, "NEXT QSO", 12, MUTED, True)
            self._text(x + 582, 202, "QSO/h · 10 MIN", 12, MUTED, anchor="ra")
            self._text(x + 18, 319, "−10 s", 10, MUTED)
        self._rect(32, 350, 799, 680, "#11212a", 8)
        self._text(52, 362, "LIVE LOG", 18, bold=True)
        self._text(780, 367, "BOTH RADIOS · NEWEST FIRST", 11, MUTED, True, "ra")
        for x, label in (
            (52, "UTC"), (170, "RADIO"), (242, "CALLSIGN"), (452, "BAND"),
            (531, "ZONE"), (598, "DXCC"), (678, "kHz"),
        ):
            self._text(x, 394, label, 11, MUTED, True)

        self._rect(815, 350, 1248, 680, "#12232b", 8)
        self._text(836, 363, "CONTEST RATE", 18, bold=True)
        self._text(1227, 369, "QSO/h", 12, MUTED, True, "ra")
        for index, label in enumerate(("1 MIN", "10 MIN", "60 MIN", "CLIP QSOs")):
            self._text(837 + index % 2 * 207, 395 + index // 2 * 86, label, 12, MUTED, True)
        self._rect(836, 568, 1227, 569, "#34474d")
        self._text(836, 579, "2BSIQ · LAST 30 SEC", 13, MUTED, True)
        for index, radio in enumerate(COLORS):
            y = 616 + index * 27
            self._text(836, y - 9, radio, 13, COLORS[radio], True)
            self._rect(877, y, 1227, y + 1, "#34474d")
        self._text(877, 659, "−30 s", 10, MUTED)
        self._text(1227, 659, "NOW", 10, MUTED, anchor="ra")
        mode = "VALID ONLY" if valid_only else "ALL LOGGED"
        self._text(36, 690, f"RATE: {mode} · RX ONLY · NO TX SIDETONE", 11, MUTED)
        self._text(1244, 690, "+ NEW MULT  × DUPE/EXCLUDED", 11, MUTED, anchor="ra")

    def _draw_lights(self, state: Route, assumed: bool = False) -> None:
        """Draw two RX and two TX lights using the estimated routing.

        Parameters
        ----------
        state : Route
            Estimated headphone routing at the current frame.
        assumed : bool, optional
            Whether both RX lights are based on the selected fallback.
        """
        active = {
            Route.RX_BOTH: ("RX1", "RX2"),
            Route.TX1: ("RX2", "TX1"),
            Route.TX2: ("RX1", "TX2"),
        }.get(state, ())
        for index, label in enumerate(("RX1", "RX2", "TX1", "TX2")):
            x = 748 + index % 2 * 84
            y = 14 + index // 2 * 28
            is_on = label in active
            fill = ("#278551" if label.startswith("RX") else "#c43842") if is_on else "#22313a"
            self._rect(x, y, x + 78, y + 24, fill, 5)
            self._text(x + 39, y + 3, label, 15, WHITE if is_on else MUTED, True, "ma")
        caption = {
            Route.TX_UNKNOWN: "TX ? · MONO RX",
            Route.UNKNOWN: "ROUTE UNKNOWN",
        }.get(state, "RX/TX INFERRED")
        if assumed:
            caption = "RX1 + RX2 ASSUMED"
        self._text(829, 72, caption, 10, MUTED, True, "ma")

    def _draw_panels(self, image: Image.Image, time: float, elapsed: float, state: Route) -> None:
        """Draw next QSOs, per-radio rates and the two ear spectra.

        Parameters
        ----------
        image : PIL.Image.Image
            Current video frame.
        time : float
            UTC timestamp.
        elapsed : float
            Seconds from the clip start.
        state : Route
            Estimated routing used to label the current ear signals.
        """
        ears = {
            Route.RX_BOTH: ("R1", "R2"),
            Route.TX1: ("R2", "R2"),
            Route.TX2: ("R1", "R1"),
        }.get(state, ("?", "?"))
        for index, radio in enumerate(COLORS):
            x = 32 + index * 616
            color = COLORS[radio]
            recent = self.stats.recent(time, radio, 1)
            frequency = f"{recent[0].band}m · {recent[0].freq:.2f} kHz" if recent else "—"
            self._text(x + 582, 114, frequency, 16, MUTED, True, "ra")
            upcoming = self.stats.next_qso(time, radio)
            call = upcoming.call if upcoming else "—"
            size = 44
            while size > 12 and self.draw.textlength(
                call, font=self._font(size, True)
            ) > self._px(420):
                size -= 1
            self._text(x + 18, 161, call, size, color, True)
            self._text(x + 582, 156, self.stats.rate(time, 600, radio), 38, color, True, "ra")
            self._draw_spectrum(image, elapsed, index, 10, (x + 18, 228, 564, 88))
            ear = "LEFT" if index == 0 else "RIGHT"
            self._text(
                x + 582, 319, f"NOW · {ear} EAR: {ears[index]}", 10, MUTED, anchor="ra"
            )

    def _draw_log(self, time: float) -> None:
        """Draw the nine most recent logged QSOs across both radios.

        Parameters
        ----------
        time : float
            Current UTC timestamp, excluding any future QSO.
        """
        contacts = sorted(
            (q for radio in COLORS for q in self.stats.recent(time, radio, 9)),
            key=lambda q: (q.t, q.id), reverse=True,
        )[:9]
        for index, qso in enumerate(contacts):
            y = 420 + index * 28
            color = COLORS[qso.radio]
            if index % 2 == 0:
                self._rect(43, y - 3, 788, y + 22, "#1a3039", 3)
            self._rect(43, y, 46, y + 18, color)
            mark = " ×" if not qso.valid else (" +" if qso.mult else "")
            self._text(52, y, format_utc(qso.t, "%H:%M:%S"), 15, MUTED)
            self._text(170, y, qso.radio, 15, color, True)
            self._text(242, y - 2, qso.call + mark, 18, color, True)
            self._text(452, y, qso.band + "m", 15)
            self._text(531, y, qso.zone, 15)
            self._text(598, y, qso.dxcc, 15)
            self._text(678, y, f"{qso.freq:.2f}", 15)

    def _draw_statistics(self, time: float, elapsed: float) -> None:
        """Draw global rates, QSO marks and the video progress.

        Parameters
        ----------
        time : float
            Current UTC timestamp.
        elapsed : float
            Seconds from the clip start.
        """
        values = [self.stats.rate(time, window) for window in (60, 600, 3600)]
        values.append(self.stats.clip_count(time, self.clip.start))
        for index, value in enumerate(values):
            self._text(837 + index % 2 * 207, 414 + index // 2 * 86, value, 39, bold=True)
        for index, radio in enumerate(COLORS):
            y = 616 + index * 27
            for event in self.stats.events(time, radio):
                x = 877 + (event - time + 30) / 30 * 350
                self._rect(x - 2, y - 5, x + 2, y + 5, COLORS[radio], 2)
        self._rect(32, 710, 1248, 714, "#304056", 2)
        self._rect(32, 710, 32 + 1216 * min(1, elapsed / self.clip.duration), 714, WHITE, 2)

    def frame(self, elapsed: float) -> Image.Image:
        """Render a Technical Stereo frame.

        Parameters
        ----------
        elapsed : float
            Seconds from the start of the clip.

        Returns
        -------
        PIL.Image.Image
            RGB video frame at the configured resolution.
        """
        image = self.base.copy()
        self.draw = ImageDraw.Draw(image)
        time = self.clip.start + elapsed
        self._text(1245, 25, format_utc(time) + " UTC", 23, bold=True, anchor="ra")
        state, assumed = display_route(route_at(self.routes, elapsed), self.assume_rx)
        self._draw_lights(state, assumed)
        self._draw_panels(image, time, elapsed, state)
        self._draw_log(time)
        self._draw_statistics(time, elapsed)
        return image
