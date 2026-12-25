"""Terminal operator console for a twin repository (``foretwin-console terminal``).

A read-only, full-screen text interface for the machine that runs the pipeline: it shows the
block map of any version, the version timeline, the ledger rows of the selected version, and the
complete decision history of one block. It reads the repository only through ``TwinQuery``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import numpy.typing as npt
from rich.style import Style
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.reactive import reactive
from textual.theme import Theme
from textual.widget import Widget
from textual.widgets import DataTable, Footer, Static

from foretwin_console.query import DECISION_LABEL, REASON_LABEL, TwinQuery, records, rgb

DECISION_RGB = {0: (157, 185, 211), 1: (227, 105, 43), 2: (242, 193, 78), -1: (200, 200, 200)}
LAYERS = ("decision", "p_change", "age", "twin")
LAYER_TITLE = {
    "decision": "decision D_k",
    "p_change": "change probability p_k",
    "age": "versions since last write",
    "twin": "twin state (true color, block mean)",
}

LIGHT = Theme(
    name="foretwin-light",
    primary="#1F1F1F",
    secondary="#4D4D4D",
    accent="#E3692B",
    foreground="#111111",
    background="#FFFFFF",
    surface="#FFFFFF",
    panel="#F2F2F2",
    boost="#DADADA",
    warning="#B8860B",
    error="#A93226",
    success="#2E7D32",
    dark=False,
)
DARK = Theme(
    name="foretwin-dark",
    primary="#D9D9D9",
    secondary="#A6A6A6",
    accent="#E3692B",
    foreground="#E6E6E6",
    background="#16181A",
    surface="#16181A",
    panel="#22262A",
    boost="#3A4047",
    warning="#F2C14E",
    error="#E06C5A",
    success="#7FB77E",
    dark=True,
)


def _grey(v: float) -> tuple[int, int, int]:
    """Light (0) to dark (1) grey ramp."""
    g = round(245 - 175 * min(max(v, 0.0), 1.0))
    return (g, g, g)


def _mb(n: float) -> str:
    return f"{n / 1e6:.1f}"


class BlockMap(Widget, can_focus=True):
    """The ``n x n`` block grid drawn with half-block characters (one cell per block, square)."""

    DEFAULT_CSS = """
    BlockMap { width: auto; height: auto; }
    """

    def __init__(self, n: int, **kw: Any) -> None:
        super().__init__(**kw)
        self.n = n
        self.cells: npt.NDArray[np.uint8] = np.full((n, n, 3), 200, np.uint8)
        self.sel = (0, 0)

    def set_colors(self, colors: npt.NDArray[np.uint8], cursor: tuple[int, int]) -> None:
        self.cells, self.sel = colors, cursor
        self.refresh()

    def get_content_width(self, container: Any, viewport: Any) -> int:
        return self.n

    def get_content_height(self, container: Any, viewport: Any, width: int) -> int:
        return (self.n + 1) // 2

    def render(self) -> Text:
        n, (cr, cc) = self.n, self.sel
        out = Text(no_wrap=True)
        for y in range(0, n, 2):
            for x in range(n):
                top = tuple(int(v) for v in self.cells[y, x])
                bot = tuple(int(v) for v in self.cells[y + 1, x]) if y + 1 < n else top
                if (y, x) == (cr, cc):
                    top = (0, 0, 0) if not self.app.current_theme.dark else (255, 255, 255)
                if (y + 1, x) == (cr, cc):
                    bot = (0, 0, 0) if not self.app.current_theme.dark else (255, 255, 255)
                out.append("▀", Style(color=f"rgb{top}", bgcolor=f"rgb{bot}"))
            out.append("\n")
        out.rstrip()
        return out


class Panel(Vertical):
    DEFAULT_CSS = """
    Panel { border: round $secondary 60%; border-title-color: $foreground;
            border-title-style: bold; padding: 0 1; height: auto; }
    """


class TwinConsole(App[None]):
    """Full-screen console. Keys are listed in the footer."""

    TITLE = "foretwin twin console"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    Screen { layout: vertical; }
    #bar { height: 1; padding: 0 1; background: $panel; color: $foreground; }
    #body { height: 1fr; }
    #left { width: 58; }
    #right { width: 1fr; }
    #mappanel { height: auto; }
    #legend, #where, #summary { height: auto; }
    #versions { height: 15; }
    #history { height: 1fr; }
    DataTable { background: $surface; }
    DataTable > .datatable--header { text-style: bold; background: $panel; }
    DataTable > .datatable--cursor { background: $boost; color: $foreground;
                                     text-style: bold; }
    Footer { background: $panel; }
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("comma", "version(-1)", "prev version"),
        Binding("full_stop", "version(1)", "next version"),
        Binding("up", "move(-1, 0)", "block", show=False),
        Binding("down", "move(1, 0)", "block", show=False),
        Binding("left", "move(0, -1)", "block", show=False),
        Binding("right", "move(0, 1)", "block", show=False),
        Binding("m", "layer", "map layer"),
        Binding("e", "export", "export ledger"),
        Binding("t", "toggle_theme", "theme"),
        Binding("q", "quit", "quit"),
    ]

    version: reactive[int] = reactive(0, init=False)
    block: reactive[int] = reactive(0, init=False)
    layer: reactive[str] = reactive("decision", init=False)

    def __init__(
        self,
        query: TwinQuery,
        version: int | None = None,
        block: int = 0,
        light: bool = False,
        export_dir: Path = Path("exports"),
    ) -> None:
        super().__init__()
        self.q = query
        self.export_dir = export_dir
        self._start = (query.n_versions if version is None else version, block)
        self._light = light
        self._twin_cache: dict[int, npt.NDArray[np.uint8]] = {}
        self._live = False

    # ------------------------------------------------------------------ layout
    def compose(self) -> ComposeResult:
        st = self.q.status()
        yield Static(
            f"[b]foretwin[/b] twin console  │  {st.root}  │  strategy {st.strategy}  │  "
            f"config {st.config_hash}  │  {st.n_versions} versions  │  "
            f"{st.ledger_rows:,} ledger rows  │  {_mb(st.storage_bytes)} MB",
            id="bar",
        )
        with Horizontal(id="body"):
            with Vertical(id="left"):
                with Panel(id="mappanel") as p:
                    p.border_title = "Block map"
                    yield BlockMap(self.q.n_side, id="map")
                    yield Static(id="legend")
                with Panel(id="wherepanel") as p:
                    p.border_title = "Selected block"
                    yield Static(id="where")
                with Panel(id="sumpanel") as p:
                    p.border_title = "Selected version"
                    yield Static(id="summary")
            with Vertical(id="right"):
                with Panel(id="verpanel") as p:
                    p.border_title = "Versions (repository timeline)"
                    yield DataTable(id="versions", cursor_type="row", zebra_stripes=False)
                with Panel(id="histpanel") as p:
                    p.border_title = "Decision history of the selected block (ledger)"
                    yield DataTable(id="history", cursor_type="row")
        yield Footer()

    def on_mount(self) -> None:
        self.register_theme(LIGHT)
        self.register_theme(DARK)
        self.theme = LIGHT.name if self._light else DARK.name
        vt = self.query_one("#versions", DataTable)
        vt.can_focus = False
        vt.add_columns(
            "v", "date (UTC)", "UPDATE", "RETAIN", "DEFER", "written", "delta MB", "mean p"
        )
        tl = self.q.timeline()
        for r in records(tl):
            vt.add_row(
                f"{r.version:>2}",
                r.time.strftime("%Y-%m-%d %H:%M"),
                f"{100 * r.update_frac:5.1f}%",
                f"{100 * r.retain_frac:5.1f}%",
                f"{100 * r.defer_frac:5.1f}%",
                f"{r.UPDATE:>5}",
                f"{r.delta_bytes / 1e6:6.2f}",
                f"{r.mean_p_change:.3f}",
                key=str(r.version),
            )
        ht = self.query_one("#history", DataTable)
        ht.can_focus = False
        ht.add_columns("v", "date", "decision", "reason", "p_k", "c_k", "L_k")
        self.query_one("#map", BlockMap).focus()
        self._live = True
        self.version, self.block = self._start
        self._redraw()

    # ------------------------------------------------------------------ actions
    def action_version(self, step: int) -> None:
        self.version = int(np.clip(self.version + step, 0, self.q.n_versions))

    def action_move(self, dr: int, dc: int) -> None:
        r, c = self.q.block_rc(self.block)
        r, c = (
            int(np.clip(r + dr, 0, self.q.n_side - 1)),
            int(np.clip(c + dc, 0, self.q.n_side - 1)),
        )
        self.block = r * self.q.n_side + c

    def action_layer(self) -> None:
        self.layer = LAYERS[(LAYERS.index(self.layer) + 1) % len(LAYERS)]

    def action_toggle_theme(self) -> None:
        self.theme = DARK.name if self.theme == LIGHT.name else LIGHT.name
        self._redraw()

    def action_export(self) -> None:
        self.export_dir.mkdir(parents=True, exist_ok=True)
        path = self.export_dir / f"ledger_v{self.version:04d}.csv"
        self.q.ledger(self.version).to_csv(path, index=False)
        self.notify(f"wrote {path}", timeout=4)

    def watch_version(self) -> None:
        self._redraw()

    def watch_block(self) -> None:
        self._redraw()

    def watch_layer(self) -> None:
        self._redraw()

    # ------------------------------------------------------------------ drawing
    def _colors(self) -> npt.NDArray[np.uint8]:
        n, v = self.q.n_side, self.version
        if self.layer == "twin":
            if v not in self._twin_cache:
                img = rgb(self.q.as_of(v)).astype(np.float32)
                b = self.q.block_px
                self._twin_cache[v] = img.reshape(n, b, n, b, 3).mean(axis=(1, 3)).astype(np.uint8)
            return self._twin_cache[v]
        out = np.zeros((n, n, 3), np.uint8)
        if self.layer == "decision":
            g = self.q.grid(v, "decision") if v else np.full((n, n), -1, np.int8)
            for code, col in DECISION_RGB.items():
                out[g == code] = col
        elif self.layer == "p_change":
            g = self.q.grid(v, "p_change") if v else np.zeros((n, n), np.float32)
            for (r, c), val in np.ndenumerate(np.nan_to_num(g)):
                out[r, c] = _grey(float(val))
        else:
            age = v - self.q.last_write(v).astype(np.int32)
            for (r, c), val in np.ndenumerate(age):
                out[r, c] = _grey(1.0 - min(int(val), 10) / 10.0)
        return out

    def _legend(self) -> Text:
        t = Text()
        t.append(f"layer: {LAYER_TITLE[self.layer]}\n", style="bold")
        if self.layer == "decision":
            for code in (1, 0, 2):
                t.append("██", Style(color=f"rgb{DECISION_RGB[code]}"))
                t.append(f" {DECISION_LABEL[code]}   ")
        elif self.layer in ("p_change", "age"):
            lo, hi = ("0", "1") if self.layer == "p_change" else ("≥10", "0")
            t.append(f"{lo} ")
            for i in range(12):
                t.append("█", Style(color=f"rgb{_grey(i / 11)}"))
            t.append(f" {hi}")
        else:
            t.append("B4, B3, B2 with a fixed percentile stretch")
        t.append("\n240 m blocks, north up, 12 x 12 km", style="dim")
        return t

    def _redraw(self) -> None:
        if not self._live:
            return
        q, v, k = self.q, self.version, self.block
        r, c = q.block_rc(k)
        self.query_one("#map", BlockMap).set_colors(self._colors(), (r, c))
        self.query_one("#legend", Static).update(self._legend())
        b_km = q.block_px * 10 / 1000
        hist = q.block_history(k)
        last = hist[(hist["decision"] == 1) & (hist["version"] <= v)]
        lw = int(last["version"].iloc[-1]) if len(last) else 0
        self.query_one("#where", Static).update(
            f"block [b]{k}[/b]   row {r}, col {c}\n"
            f"x {c * b_km:.2f} to {(c + 1) * b_km:.2f} km E,  y {12 - (r + 1) * b_km:.2f} to "
            f"{12 - r * b_km:.2f} km N\n"
            f"last written: {'base state' if lw == 0 else f'version {lw}'}"
        )
        if v == 0:
            self.query_one("#summary", Static).update(
                f"version [b]0[/b] (base state)   {q.base_time:%Y-%m-%d %H:%M} UTC"
            )
        else:
            s = q.summary(v)
            n = s["n_blocks"]
            self.query_one("#summary", Static).update(
                f"version [b]{v}[/b] of {q.n_versions}   {s['time']:%Y-%m-%d %H:%M} UTC\n"
                f"UPDATE {s['UPDATE']:>5} {100 * s['UPDATE'] / n:5.1f} %    "
                f"delta       {s['delta_bytes'] / 1e6:6.2f} MB\n"
                f"RETAIN {s['RETAIN']:>5} {100 * s['RETAIN'] / n:5.1f} %    "
                f"cumulative  {s['cumulative_delta_bytes'] / 1e6:6.1f} MB\n"
                f"DEFER  {s['DEFER']:>5} {100 * s['DEFER'] / n:5.1f} %    "
                f"mean p_k    {s['mean_p_change']:6.3f}"
            )
        vt = self.query_one("#versions", DataTable)
        if v:
            vt.move_cursor(row=v - 1, scroll=True)
        ht = self.query_one("#history", DataTable)
        ht.clear()
        for row in records(hist):
            style = "bold" if row.version == v else ("dim" if row.version > v else "")
            ht.add_row(
                *(
                    Text(x, style=style)
                    for x in (
                        f"{row.version:>2}",
                        f"{row.time:%Y-%m-%d}",
                        f"{row.decision_label}",
                        f"{row.reason_label}",
                        f"{row.p_change:.3f}",
                        f"{row.confidence:.3f}",
                        f"{row.evidence:+.2f}",
                    )
                )
            )
        if v:
            ht.move_cursor(row=min(v, len(hist)) - 1, scroll=True)


def run_console(
    root: Path, version: int | None = None, block: int = 0, light: bool = False, block_px: int = 24
) -> None:  # pragma: no cover - interactive
    TwinConsole(TwinQuery(root, block_px), version, block, light).run()


async def screenshot(
    root: Path,
    out: Path,
    version: int | None = None,
    block: int = 0,
    light: bool = True,
    size: tuple[int, int] = (150, 44),
    layer: str = "decision",
    block_px: int = 24,
) -> Path:
    """Render the console headless and save an SVG screenshot."""
    app = TwinConsole(TwinQuery(root, block_px), version, block, light)
    async with app.run_test(size=size) as pilot:
        app.layer = layer
        await pilot.pause()
        out.parent.mkdir(parents=True, exist_ok=True)
        app.save_screenshot(filename=out.name, path=str(out.parent))
    out.write_text(plain_svg(out.read_text(encoding="utf-8")), encoding="utf-8")
    return out


def plain_svg(svg: str) -> str:
    """Neutral window frame for print: grey title bar, no colored buttons, local fonts only."""
    import re

    svg = re.sub(r"<circle [^>]*/>", "", svg)
    svg = re.sub(r"@font-face\s*\{[^}]*\}", "", svg)
    svg = svg.replace(
        "font-family: Fira Code, monospace;",
        'font-family: "Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace;',
    )
    svg = svg.replace(
        '<rect fill="#292929" stroke="rgba(255,255,255,0.35)"',
        '<rect fill="#E6E6E6" stroke="#8C8C8C"',
    )
    return re.sub(r'(class="terminal-\d+-title" fill=)"#c5c8c6"', r'\1"#222222"', svg)


__all__ = ["REASON_LABEL", "TwinConsole", "run_console", "screenshot"]
