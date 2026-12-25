"""Synthetic demo repository, so the consoles can be tried without satellite data.

The landscape (field parcels, a river, one dry-season crop cycle, passing clouds) is generated from
a fixed random seed. It is not real imagery and holds no results from the paper; only the per-block
decision rule is the real one.
"""

from __future__ import annotations

import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pandas as pd

from foretwin_console.decisions import Decision, SyncConfig, decide
from foretwin_console.state import TwinRepository

Array = npt.NDArray[np.float32]

SIZE = 1200  # 12 km at 10 m
BLOCK = 24  # 240 m blocks
N = SIZE // BLOCK
T0 = datetime(2025, 11, 5, 4, 30, tzinfo=UTC)
STEP_DAYS = (6, 13, 20, 28, 35, 45, 52, 60, 70, 77, 85, 95, 102, 112, 120, 130, 140, 150, 162, 175)

# Blue, green, red, near-infrared reflectance of the surface types.
SOIL = np.array([0.080, 0.105, 0.130, 0.210], np.float32)
WATER = np.array([0.034, 0.045, 0.040, 0.035], np.float32)
CROP = np.array([0.030, 0.075, 0.035, 0.420], np.float32)


def _smooth(rng: np.random.Generator, cells: int) -> Array:
    """Smooth random field in 0..1: a coarse random grid, bilinearly interpolated."""
    g = rng.random((cells + 1, cells + 1)).astype(np.float32)
    x = np.linspace(0, cells, SIZE, endpoint=False, dtype=np.float32)
    i = x.astype(int)
    f = x - i
    rows = g[i] * (1 - f)[:, None] + g[i + 1] * f[:, None]
    out: Array = rows[:, i] * (1 - f)[None] + rows[:, i + 1] * f[None]
    return out


def _parcels(rng: np.random.Generator) -> npt.NDArray[np.int32]:
    """Irregular field parcels, about 170 m wide: nearest of a jittered grid of centres."""
    side = SIZE // 17
    pitch = SIZE / side
    cy, cx = (np.indices((side, side)) + rng.uniform(0.1, 0.9, (2, side, side))) * pitch
    yy, xx = np.indices((SIZE, SIZE), dtype=np.float32)
    gy, gx = (yy / pitch).astype(int), (xx / pitch).astype(int)
    best = np.full((SIZE, SIZE), np.inf, np.float32)
    label = np.zeros((SIZE, SIZE), np.int32)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            j, i = np.clip(gy + dy, 0, side - 1), np.clip(gx + dx, 0, side - 1)
            d = (yy - cy[j, i]) ** 2 + (xx - cx[j, i]) ** 2
            near = d < best
            best[near] = d[near]
            label[near] = (j * side + i)[near]
    return label


class _Landscape:
    def __init__(self, rng: np.random.Generator) -> None:
        self.label = _parcels(rng)
        k = int(self.label.max()) + 1
        region = _smooth(rng, 4)
        first = np.zeros(k, np.float32)
        first[self.label.ravel()] = region.ravel()
        self.start = 35 + 45 * first + rng.normal(0, 5, k)  # transplanting day
        self.length = rng.normal(105, 6, k)  # days from transplanting to harvest
        self.fallow = rng.random(k) < 0.15
        self.shade = rng.normal(1.0, 0.07, k).astype(np.float32)
        x = np.arange(SIZE, dtype=np.float32)
        centre = 520 + 170 * np.sin(x / 260) + 60 * np.sin(x / 95 + 1)
        self.river = np.abs(x[:, None] - centre[None]) < 16
        self.texture = 1 + 0.05 * (_smooth(rng, 150) - 0.5)

    def at(self, day: float) -> Array:
        """Reflectance (4 x H x W) on a day of the season."""
        age = day - self.start
        grow = np.clip((age - 12) / 40, 0, 1) * np.clip((self.length - age) / 18, 0, 1)
        flood = ((age > -12) & (age <= 14)).astype(np.float64)
        grow, flood = np.where(self.fallow, 0.0, grow), np.where(self.fallow, 0.0, flood)
        spec = SOIL * (1 - grow)[:, None] + CROP * grow[:, None]
        spec = spec * (1 - 0.8 * flood)[:, None] + WATER * (0.8 * flood)[:, None]
        img = (spec * self.shade[:, None]).astype(np.float32)[self.label] * self.texture[..., None]
        img[self.river] = WATER
        return img.transpose(2, 0, 1).astype(np.float32)


def _per_block(x: Array) -> Array:
    out: Array = x.reshape(N, BLOCK, N, BLOCK).mean(axis=(1, 3)).ravel().astype(np.float32)
    return out


def build_demo(root: Path, seed: int = 7) -> Path:
    """Write the demo repository to ``root`` (which must not exist yet)."""
    if root.exists():
        raise FileExistsError(f"{root} already exists")
    # Built next to the target and renamed at the end, so an interrupted run leaves no half demo.
    tmp = root.with_name(root.name + ".partial")
    if tmp.exists():
        shutil.rmtree(tmp)
    rng = np.random.default_rng(seed)
    land = _Landscape(rng)
    cfg = SyncConfig()
    twin = land.at(0)
    repo = TwinRepository(tmp, BLOCK)
    repo.init(twin, T0, {"strategy": "selective, synthetic demo", "config": "demo"})
    evidence = np.zeros(N * N, np.float32)
    for day in STEP_DAYS:
        truth = land.at(day)
        cover = rng.choice([0.0, 0.1, 0.35], p=[0.5, 0.3, 0.2])
        cloud = _smooth(rng, 7) * 0.8 + _smooth(rng, 30) * 0.2
        clear = cloud >= np.quantile(cloud, cover)
        valid = _per_block(clear.astype(np.float32))
        rms = np.sqrt(_per_block(((truth - twin) ** 2).mean(axis=0)))
        score = (rms - 0.022) / 0.006 + rng.normal(0, 0.6, N * N)
        p = (1 / (1 + np.exp(-np.clip(score, -4, 6)))).astype(np.float32)
        unc = np.clip(0.15 + 5 * rms + rng.normal(0, 0.08, N * N), 0, 1).astype(np.float32)
        res = decide(p, valid, unc, evidence, cfg)
        evidence = res.evidence
        write = (res.decision == Decision.UPDATE).reshape(N, N)
        mask = np.kron(write, np.ones((BLOCK, BLOCK), bool)) & clear
        twin = np.where(mask, truth, twin)
        ledger = pd.DataFrame(
            {
                "block": np.arange(N * N, dtype=np.int32),
                "sensor": "synthetic",
                "decision": res.decision,
                "reason": res.reason,
                "p_change": p,
                "confidence": res.confidence,
                "evidence": res.evidence,
            }
        )
        repo.commit(twin, res.decision, T0 + timedelta(days=day), "synthetic", ledger)
    repo.flush()
    tmp.rename(root)
    return root
