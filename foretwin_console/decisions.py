"""Decision and reason codes of the ledger, and the per-block rule that produces them.

Confident blocks are updated or retained by their change probability. The rest are deferred, and a
deferred block accumulates log-odds evidence over successive observations until it crosses a bound.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

import numpy as np
import numpy.typing as npt

Array = npt.NDArray[np.float32]


class Decision(IntEnum):
    RETAIN = 0
    UPDATE = 1
    DEFER = 2


class Reason(IntEnum):
    CONFIDENT_CHANGE = 0
    CONFIDENT_STABLE = 1
    LOW_QUALITY = 2
    UNCERTAIN = 3
    EVIDENCE_CHANGE = 4
    EVIDENCE_STABLE = 5
    RULE = 6  # baselines without uncertainty handling


@dataclass(frozen=True)
class SyncConfig:
    v_min: float = 0.4  # below this valid fraction a block is deferred
    c_min: float = 0.35
    tau_update: float = 0.6
    tau_retain: float = 0.35
    evidence_bound: float = 2.0
    evidence_decay: float = 0.85


@dataclass
class SyncResult:
    decision: npt.NDArray[np.int8]
    reason: npt.NDArray[np.int8]
    confidence: Array
    evidence: Array


def _logit(p: Array) -> Array:
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p)).astype(np.float32)


def decide(
    p: Array, valid_frac: Array, unc_norm: Array, evidence: Array, cfg: SyncConfig
) -> SyncResult:
    """UPDATE, RETAIN or DEFER for every block (all arrays are per block).

    Uncertainty does not hold back an update, but it does block a RETAIN: a block cannot be declared
    unchanged while its reconstruction is uncertain.
    """
    c = (valid_frac * (1.0 - np.clip(unc_norm, 0.0, 1.0))).astype(np.float32)
    decision = np.full(p.shape, Decision.DEFER, dtype=np.int8)
    reason = np.full(p.shape, Reason.UNCERTAIN, dtype=np.int8)
    low_q = valid_frac < cfg.v_min
    up = ~low_q & (p >= cfg.tau_update)
    keep = ~low_q & (p <= cfg.tau_retain) & (c >= cfg.c_min)
    decision[up], reason[up] = Decision.UPDATE, Reason.CONFIDENT_CHANGE
    decision[keep], reason[keep] = Decision.RETAIN, Reason.CONFIDENT_STABLE
    reason[low_q] = Reason.LOW_QUALITY

    new_ev = evidence.copy()
    new_ev[up | keep] = 0.0
    acc = ~low_q & (decision == Decision.DEFER)
    lo = _logit(p[acc])
    weight = np.where(lo > 0, valid_frac[acc], c[acc])
    new_ev[acc] = cfg.evidence_decay * evidence[acc] + weight * lo
    to_up = acc & (new_ev > cfg.evidence_bound)
    to_keep = acc & (new_ev < -cfg.evidence_bound)
    decision[to_up], reason[to_up] = Decision.UPDATE, Reason.EVIDENCE_CHANGE
    decision[to_keep], reason[to_keep] = Decision.RETAIN, Reason.EVIDENCE_STABLE
    new_ev[to_up | to_keep] = 0.0
    return SyncResult(decision, reason, c, new_ev.astype(np.float32))
