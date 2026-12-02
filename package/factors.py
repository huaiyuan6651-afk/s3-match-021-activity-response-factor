# -*- coding: utf-8 -*-
"""Factor engine for S3-MATCH-021: activity & responsiveness.

Implements exactly the spec in the work order:

- Quantile normalization with P90 cap: each 90-day sub-metric (active
  days, check-ins, interactions) is divided by the P90 of the current
  pool and capped at 1.0. The activity factor is the plain mean of the
  three normalized sub-metrics.
- Bayesian smoothing for responsiveness: over the last 180 days,
  r = (accepted + PRIOR_MEAN * PRIOR_STRENGTH) / (total + PRIOR_STRENGTH)
  with PRIOR_MEAN = 0.5 and PRIOR_STRENGTH = 5. If total observed
  requests < MIN_RESPONSE_SAMPLES (3), responsiveness is None.
- Final factor: 0.6 * activity + 0.4 * responsiveness (None if
  responsiveness is None).
- Evidence text is generated strictly from the underlying field values;
  when samples are below the threshold the responsiveness line is
  replaced by a fixed insufficient-data notice and NO reason for the
  responsiveness part is generated.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from package.data_adapter import ActivityReader, ActivitySnapshot, ResponseReader

# ---- spec constants (do not change without changing the work order) ----

ACTIVITY_WEIGHT = 0.6
RESPONSE_WEIGHT = 0.4

PRIOR_MEAN = 0.5
PRIOR_STRENGTH = 5

MIN_RESPONSE_SAMPLES = 3

ACTIVITY_WINDOW_DAYS = 90
RESPONSE_WINDOW_DAYS = 180
RESPONSE_SLA_DAYS = 7

INSUFFICIENT_RESPONSE_TEXT = "响应数据不足"


# ----------------------------- helpers ---------------------------------


def p90(values: Sequence[float]) -> float:
    """Nearest-rank P90 of a non-empty sequence of numbers.

    Uses the ceil(0.9 * n)-th smallest value (1-based), the standard
    nearest-rank definition, so the result is always an element of the
    input (no interpolation) and is stable for small pools.
    """
    if not values:
        raise ValueError("p90 requires a non-empty sequence")
    s = sorted(values)
    import math

    rank = math.ceil(0.9 * len(s))  # 1-based nearest rank
    return float(s[rank - 1])


def quantile_normalize(value: float, pool_p90: float) -> float:
    """Divide by pool P90 and cap at 1.0. P90 <= 0 yields 0.0."""
    if pool_p90 <= 0:
        return 0.0
    return min(value / pool_p90, 1.0)


# --------------------------- activity factor ----------------------------


@dataclass(frozen=True)
class ActivityEvidence:
    """Field values backing the activity sub-scores (kept for tests)."""

    active_days: int
    checkin_count: int
    interaction_count: int
    p90_active_days: float
    p90_checkin: float
    p90_interaction: float


@dataclass(frozen=True)
class ActivityResult:
    factor: float
    normalized: tuple[float, float, float]
    evidence: ActivityEvidence


def compute_pool_p90s(reader: ActivityReader) -> tuple[float, float, float]:
    """P90 of each sub-metric across the whole candidate pool."""
    snaps = [reader.get_activity(cid) for cid in reader.pool_company_ids()]
    p90_days = p90([s.active_days for s in snaps])
    p90_check = p90([s.checkin_count for s in snaps])
    p90_inter = p90([s.interaction_count for s in snaps])
    return p90_days, p90_check, p90_inter


def activity_factor(reader: ActivityReader, company_id: str) -> ActivityResult:
    """0.6/0.4-free activity factor: mean of three P90-normalized metrics."""
    snap: ActivitySnapshot = reader.get_activity(company_id)
    p90_days, p90_check, p90_inter = compute_pool_p90s(reader)

    n_days = quantile_normalize(snap.active_days, p90_days)
    n_check = quantile_normalize(snap.checkin_count, p90_check)
    n_inter = quantile_normalize(snap.interaction_count, p90_inter)

    factor = (n_days + n_check + n_inter) / 3.0
    ev = ActivityEvidence(
        active_days=snap.active_days,
        checkin_count=snap.checkin_count,
        interaction_count=snap.interaction_count,
        p90_active_days=p90_days,
        p90_checkin=p90_check,
        p90_interaction=p90_inter,
    )
    return ActivityResult(factor=factor, normalized=(n_days, n_check, n_inter), evidence=ev)


# ------------------------- responsiveness factor ------------------------


@dataclass(frozen=True)
class ResponseEvidence:
    """Raw counts behind the responsiveness factor (kept for tests)."""

    total_requests: int
    accepted_7d: int


@dataclass(frozen=True)
class ResponseResult:
    factor: float | None
    evidence: ResponseEvidence


def responsiveness_factor(reader: ResponseReader, company_id: str) -> ResponseResult:
    """Bayesian-smoothed 7-day response rate over 180-day requests.

    Returns factor=None when the company has fewer than
    MIN_RESPONSE_SAMPLES observed requests in the window.
    """
    records = reader.get_response_records(company_id)
    total = len(records)
    accepted = sum(1 for r in records if r.responded_in_7d)
    ev = ResponseEvidence(total_requests=total, accepted_7d=accepted)

    if total < MIN_RESPONSE_SAMPLES:
        return ResponseResult(factor=None, evidence=ev)

    smoothed = (accepted + PRIOR_MEAN * PRIOR_STRENGTH) / (total + PRIOR_STRENGTH)
    return ResponseResult(factor=smoothed, evidence=ev)


# ---------------------------- final factor ------------------------------


@dataclass(frozen=True)
class FactorReport:
    """Full per-company report: factor value, parts, and evidence texts."""

    company_id: str
    factor: float | None
    activity_factor: float
    responsiveness_factor: float | None
    activity_evidence_text: str
    responsiveness_evidence_text: str
    has_response_reason: bool


def activity_evidence_text(ev: ActivityEvidence) -> str:
    """Human-readable evidence built only from field values.

    Source is labeled 活动签到 for the check-in portion, matching the
    work-order example style ("来源：活动签到"); active days and
    interactions come from the member daily-summary feed.
    """
    return (
        f"近90天小程序活跃{ev.active_days}天、活动签到{ev.checkin_count}次、"
        f"有效互动{ev.interaction_count}次"
        f"（来源：会员活跃日汇总、活动签到）"
    )


def responsiveness_evidence_text(ev: ResponseEvidence) -> str:
    """Evidence text for responsiveness; insufficient-data notice below threshold."""
    if ev.total_requests < MIN_RESPONSE_SAMPLES:
        return INSUFFICIENT_RESPONSE_TEXT
    return (
        f"近180天收到对接{ev.total_requests}次，"
        f"{RESPONSE_SLA_DAYS}天内确认{ev.accepted_7d}次"
        f"（来源：商机记录）"
    )


def compute_factor(
    activity_reader: ActivityReader,
    response_reader: ResponseReader,
    company_id: str,
) -> FactorReport:
    """Full factor report for one candidate company."""
    act = activity_factor(activity_reader, company_id)
    resp = responsiveness_factor(response_reader, company_id)

    act_text = activity_evidence_text(act.evidence)
    resp_text = responsiveness_evidence_text(resp.evidence)
    has_reason = resp.factor is not None

    if resp.factor is None:
        final = None
    else:
        final = ACTIVITY_WEIGHT * act.factor + RESPONSE_WEIGHT * resp.factor

    return FactorReport(
        company_id=company_id,
        factor=final,
        activity_factor=act.factor,
        responsiveness_factor=resp.factor,
        activity_evidence_text=act_text,
        responsiveness_evidence_text=resp_text,
        has_response_reason=has_reason,
    )
