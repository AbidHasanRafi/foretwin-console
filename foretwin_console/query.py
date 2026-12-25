"""Read-only query layer over a twin repository (base state, block deltas, decision ledger).

Both consoles read the twin only through :class:`TwinQuery`. Nothing here writes to the repository,
so opening a console never changes its contents.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd

from foretwin_console.decisions import Decision, Reason
from foretwin_console.state import _unpack
from foretwin_console.timeutil import ensure_utc

Array = npt.NDArray[np.float32]

DECISION_LABEL = {int(d): d.name for d in Decision}
REASON_LABEL = {
    int(Reason.CONFIDENT_CHANGE): "confident change",
    int(Reason.CONFIDENT_STABLE): "confident stability",
    int(Reason.LOW_QUALITY): "low observation quality",
    int(Reason.UNCERTAIN): "uncertain",
    int(Reason.EVIDENCE_CHANGE): "accumulated change",
    int(Reason.EVIDENCE_STABLE): "accumulated stability",
    int(Reason.RULE): "fixed rule",
}
LEDGER_COLUMNS = [
    "version",
    "time",
    "block",
    "decision",
    "reason",
    "p_change",
    "confidence",
    "evidence",
]


@dataclass(frozen=True)
class RepoStatus:
    root: str
    strategy: str
    config_hash: str
    base_time: datetime
    n_versions: int
    first_time: datetime | None
    last_time: datetime | None
    n_blocks: int
    block_px: int
    grid_px: int
    ledger_rows: int
    storage_bytes: int
    full_snapshot_bytes: int


class TwinQuery:
    """Queries a repository written by :class:`foretwin_console.state.TwinRepository`.

    Versions are numbered from 1; version 0 denotes the base state. ``as_of`` accepts either a
    version number or a time and returns the twin exactly as it was known then.
    """

    def __init__(self, root: Path, block_px: int = 24, cache_size: int = 8) -> None:
        self.root = Path(root)
        if not (self.root / "base.npz").exists():
            raise FileNotFoundError(f"no twin repository at {self.root}")
        self.block_px = block_px
        self.meta: dict[str, Any] = json.loads((self.root / "meta.json").read_text("utf-8"))
        vpath = self.root / "versions.parquet"
        self.versions = (
            pd.read_parquet(vpath).sort_values("version").reset_index(drop=True)
            if vpath.exists()
            else pd.DataFrame(
                columns=["version", "time", "sensor", "n_updated_blocks", "delta_bytes"]
            )
        )
        lpath = self.root / "ledger.parquet"
        self._ledger = (
            pd.read_parquet(lpath) if lpath.exists() else pd.DataFrame(columns=LEDGER_COLUMNS)
        )
        with np.load(self.root / "base.npz") as d:
            self._base = _unpack(d["twin"])
        self.grid_px = int(self._base.shape[-1])
        self.n_side = self.grid_px // block_px
        self._as_of_version = lru_cache(maxsize=cache_size)(self._materialize)

    # ------------------------------------------------------------------ versions
    @property
    def n_versions(self) -> int:
        return len(self.versions)

    @property
    def base_time(self) -> datetime:
        return ensure_utc(datetime.fromisoformat(self.meta["base_time"]))

    def version_at(self, time: datetime) -> int:
        """Latest version committed at or before ``time`` (0 = base state)."""
        t = pd.Timestamp(ensure_utc(time))
        hit = self.versions[self.versions["time"] <= t]
        return int(hit["version"].max()) if len(hit) else 0

    def version_time(self, version: int) -> datetime:
        if version == 0:
            return self.base_time
        row = self.versions[self.versions["version"] == version]
        if row.empty:
            raise KeyError(f"version {version} not in repository")
        return pd.Timestamp(row["time"].iloc[0]).to_pydatetime()

    def _check(self, version: int) -> int:
        if not 0 <= version <= self.n_versions:
            raise KeyError(f"version {version} outside 0..{self.n_versions}")
        return version

    # ------------------------------------------------------------------ state
    def as_of(self, when: int | np.integer[Any] | datetime) -> Array:
        """The twin (bands x H x W) as known at a version number or a time."""
        version = int(when) if isinstance(when, int | np.integer) else self.version_at(when)
        return self._as_of_version(self._check(version)).copy()

    def _materialize(self, version: int) -> Array:
        if version == 0:
            return self._base.copy()
        prev = self._as_of_version(version - 1).copy()
        b = self.block_px
        with np.load(self.root / "deltas" / f"v{version:04d}.npz") as d:
            if "patches" in d.files:
                for i, patch in zip(d["idx"], _unpack(d["patches"]), strict=True):
                    by, bx = divmod(int(i), self.n_side)
                    prev[:, by * b : (by + 1) * b, bx * b : (bx + 1) * b] = patch
        return prev

    def delta_blocks(self, version: int) -> npt.NDArray[np.int32]:
        """Indices of the blocks written by ``version``."""
        if self._check(version) == 0:
            return np.zeros(0, np.int32)
        with np.load(self.root / "deltas" / f"v{version:04d}.npz") as d:
            idx: npt.NDArray[np.int32] = np.asarray(d["idx"], dtype=np.int32)
        return idx

    # ------------------------------------------------------------------ ledger
    def ledger(self, version: int | None = None) -> pd.DataFrame:
        led = (
            self._ledger
            if version is None
            else self._ledger[self._ledger["version"] == self._check(version)]
        )
        return led.sort_values(["version", "block"]).reset_index(drop=True)

    def grid(self, version: int, field: str = "decision") -> npt.NDArray[Any]:
        """A ledger field of one version as an ``n_side x n_side`` block grid."""
        led = self.ledger(version)
        fill: float = -1 if field in ("decision", "reason") else np.nan
        out = np.full(self.n_side * self.n_side, fill, dtype=np.float32)
        out[led["block"].to_numpy()] = led[field].to_numpy(np.float32)
        grid = out.reshape(self.n_side, self.n_side)
        return grid.astype(np.int8) if field in ("decision", "reason") else grid

    def last_write(self, version: int) -> npt.NDArray[np.int16]:
        """For each block, the latest version up to ``version`` that wrote it (0 = base)."""
        out = np.zeros(self.n_side * self.n_side, np.int16)
        for v in range(1, self._check(version) + 1):
            out[self.delta_blocks(v)] = v
        return out.reshape(self.n_side, self.n_side)

    def block_history(self, block: int) -> pd.DataFrame:
        """Every ledger row of one block, in time order, with readable labels."""
        if not 0 <= block < self.n_side * self.n_side:
            raise KeyError(f"block {block} outside 0..{self.n_side * self.n_side - 1}")
        h = self._ledger[self._ledger["block"] == block].sort_values("version").copy()
        h["decision_label"] = h["decision"].map(DECISION_LABEL)
        h["reason_label"] = h["reason"].map(REASON_LABEL)
        return h.reset_index(drop=True)

    def block_rc(self, block: int) -> tuple[int, int]:
        return divmod(block, self.n_side)

    # ------------------------------------------------------------------ summaries
    def summary(self, version: int) -> dict[str, Any]:
        """Decision counts and storage for one version."""
        self._check(version)
        led = self.ledger(version)
        counts = {
            name: int((led["decision"] == code).sum()) for code, name in DECISION_LABEL.items()
        }
        row = self.versions[self.versions["version"] == version]
        delta = int(row["delta_bytes"].iloc[0]) if len(row) else 0
        cum = int(self.versions.loc[self.versions["version"] <= version, "delta_bytes"].sum())
        return {
            "version": version,
            "time": self.version_time(version),
            "n_blocks": self.n_side * self.n_side,
            **counts,
            "delta_bytes": delta,
            "cumulative_delta_bytes": cum,
            "mean_p_change": float(led["p_change"].mean()) if len(led) else float("nan"),
        }

    def timeline(self) -> pd.DataFrame:
        """One row per version: time, decision shares and storage."""
        rows = [self.summary(int(v)) for v in self.versions["version"]]
        df = pd.DataFrame(rows)
        if len(df):
            for name in DECISION_LABEL.values():
                df[f"{name.lower()}_frac"] = df[name] / df["n_blocks"]
        return df

    def status(self) -> RepoStatus:
        storage = sum(p.stat().st_size for p in self.root.rglob("*.npz"))
        base_bytes = (self.root / "base.npz").stat().st_size
        times = self.versions["time"]
        return RepoStatus(
            root=str(self.root),
            strategy=str(self.meta.get("strategy", "")),
            config_hash=str(self.meta.get("config", "")),
            base_time=self.base_time,
            n_versions=self.n_versions,
            first_time=pd.Timestamp(times.min()).to_pydatetime() if len(times) else None,
            last_time=pd.Timestamp(times.max()).to_pydatetime() if len(times) else None,
            n_blocks=self.n_side * self.n_side,
            block_px=self.block_px,
            grid_px=self.grid_px,
            ledger_rows=len(self._ledger),
            storage_bytes=storage,
            full_snapshot_bytes=base_bytes * (self.n_versions + 1),
        )


def rgb(
    twin: Array, lo: float = 1.0, hi: float = 99.0, gamma: float = 1.25
) -> npt.NDArray[np.uint8]:
    """True-colour 8-bit rendering (B4, B3, B2) with a percentile stretch."""
    x = twin[[2, 1, 0]].astype(np.float32)
    p0 = np.percentile(x, lo, axis=(1, 2), keepdims=True)
    p1 = np.percentile(x, hi, axis=(1, 2), keepdims=True)
    y = np.clip((x - p0) / (p1 - p0 + 1e-9), 0, 1) ** (1 / gamma)
    return (y.transpose(1, 2, 0) * 255 + 0.5).astype(np.uint8)


def records(df: pd.DataFrame) -> list[SimpleNamespace]:
    """Rows of a frame as attribute records (typed row access for the consoles)."""
    return [SimpleNamespace(**{str(k): v for k, v in r.items()}) for r in df.to_dict("records")]
