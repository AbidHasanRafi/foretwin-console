"""Twin state repository: base state, per-version block deltas, decision ledger, as-of reads.

Only blocks that change are stored for each version, so storage grows with real change, not with
the number of observations. ``as_of(t)`` rebuilds the twin exactly as it was known at time t.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd

from foretwin_console.timeutil import ensure_utc

Array = npt.NDArray[np.float32]
SCALE = 10000.0


@dataclass
class VersionInfo:
    version: int
    time: datetime
    sensor: str
    n_updated_blocks: int
    delta_bytes: int


class TwinRepository:
    def __init__(self, root: Path, block_px: int) -> None:
        self.root = Path(root)
        self.block_px = block_px
        self.versions: list[VersionInfo] = []
        self._ledger: list[pd.DataFrame] = []

    # ------------------------------------------------------------------ writing
    def init(self, twin: Array, time: datetime, meta: dict[str, Any]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "deltas").mkdir(exist_ok=True)
        np.savez_compressed(self.root / "base.npz", twin=_pack(twin))
        (self.root / "meta.json").write_text(
            json.dumps({**meta, "base_time": ensure_utc(time).isoformat()}, indent=2),
            encoding="utf-8",
        )
        self.versions = []
        self._ledger = []

    def commit(
        self,
        twin: Array,
        decision: npt.NDArray[np.int8],
        time: datetime,
        sensor: str,
        ledger: pd.DataFrame,
    ) -> VersionInfo:
        """Store the updated blocks of ``twin`` (decision == UPDATE) as a new version."""
        version = len(self.versions) + 1
        n_side = twin.shape[-1] // self.block_px
        idx = np.flatnonzero(decision == 1)
        patches = np.stack([self._block(twin, int(i), n_side) for i in idx]) if idx.size else None
        path = self.root / "deltas" / f"v{version:04d}.npz"
        if patches is None:
            np.savez_compressed(path, idx=idx.astype(np.int32))
        else:
            np.savez_compressed(path, idx=idx.astype(np.int32), patches=_pack(patches))
        info = VersionInfo(version, ensure_utc(time), sensor, int(idx.size), path.stat().st_size)
        self.versions.append(info)
        led = ledger.copy()
        led.insert(0, "version", version)
        led.insert(1, "time", ensure_utc(time))
        self._ledger.append(led)
        return info

    def flush(self) -> None:
        if self._ledger:
            pd.concat(self._ledger, ignore_index=True).to_parquet(
                self.root / "ledger.parquet", index=False
            )
        pd.DataFrame([v.__dict__ for v in self.versions]).to_parquet(
            self.root / "versions.parquet", index=False
        )

    def _block(self, twin: Array, i: int, n_side: int) -> Array:
        by, bx = divmod(i, n_side)
        b = self.block_px
        return twin[:, by * b : (by + 1) * b, bx * b : (bx + 1) * b]

    # ------------------------------------------------------------------ reading
    def as_of(self, time: datetime) -> Array:
        """The twin as known at ``time`` (base plus every version committed at or before it)."""
        t = ensure_utc(time)
        with np.load(self.root / "base.npz") as d:
            twin = _unpack(d["twin"])
        n_side = twin.shape[-1] // self.block_px
        b = self.block_px
        for info in self.versions:
            if info.time > t:
                break
            with np.load(self.root / "deltas" / f"v{info.version:04d}.npz") as d:
                if "patches" not in d.files:
                    continue
                for i, patch in zip(d["idx"], _unpack(d["patches"]), strict=True):
                    by, bx = divmod(int(i), n_side)
                    twin[:, by * b : (by + 1) * b, bx * b : (bx + 1) * b] = patch
        return twin

    def storage_bytes(self) -> int:
        return sum(p.stat().st_size for p in self.root.rglob("*.npz"))


def _pack(x: Array) -> npt.NDArray[np.uint16]:
    return np.round(np.clip(x, 0.0, 6.5) * SCALE).astype(np.uint16)


def _unpack(x: npt.NDArray[np.uint16]) -> Array:
    return (x.astype(np.float32) / SCALE).astype(np.float32)
