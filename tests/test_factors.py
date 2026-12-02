# -*- coding: utf-8 -*-
"""Tests for S3-MATCH-021 factor engine.

Covers the four acceptance criteria verbatim:
1. quantile normalization & P90 cap have tests
2. Bayesian smoothing correct at 0 / 3 / 20 samples (tests)
3. evidence text generated from field values and consistent with them (tests)
4. no responsiveness reason when samples < 3 (tests)

Plus boundary cases. Run:  python -m pytest tests/ -v
"""

from __future__ import annotations

import math

import pytest

from package.data_adapter import ActivitySnapshot, ResponseRecord
from package.data_adapter_mock import MockActivityReader, MockResponseReader
from package.factors import (
    ACTIVITY_WEIGHT,
    INSUFFICIENT_RESPONSE_TEXT,
    MIN_RESPONSE_SAMPLES,
    PRIOR_MEAN,
    PRIOR_STRENGTH,
    RESPONSE_WEIGHT,
    activity_evidence_text,
    activity_factor,
    compute_factor,
    compute_pool_p90s,
    p90,
    quantile_normalize,
    responsiveness_factor,
)

# ---------------------------------------------------------------
# helpers: configurable fake readers for edge-case control
# ---------------------------------------------------------------


class FakeActivityReader:
    """Activity reader with caller-provided snapshots."""

    def __init__(self, snapshots: dict[str, ActivitySnapshot]):
        self._s = snapshots

    def get_activity(self, company_id: str) -> ActivitySnapshot:
        return self._s[company_id]

    def pool_company_ids(self) -> list[str]:
        return sorted(self._s.keys())


class FakeResponseReader:
    """Response reader with caller-provided record lists."""

    def __init__(self, records: dict[str, list[ResponseRecord]]):
        self._r = records

    def get_response_records(self, company_id: str) -> list[ResponseRecord]:
        return self._r.get(company_id, [])


# ---------------------------------------------------------------
# 1. quantile normalization & P90 cap
# ---------------------------------------------------------------


class TestP90AndNormalization:
    def test_p90_nearest_rank_basic(self):
        # 10 values -> rank ceil(9)=9 -> 9th smallest
        assert p90([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]) == 9.0

    def test_p90_single_value(self):
        assert p90([7]) == 7.0

    def test_p90_is_member_of_input(self):
        vals = [3, 1, 4, 1, 5, 9, 2, 6, 5, 3, 5]
        assert p90(vals) in vals

    def test_p90_empty_raises(self):
        with pytest.raises(ValueError):
            p90([])

    def test_normalize_below_p90_is_ratio(self):
        assert quantile_normalize(45, 90) == pytest.approx(0.5)

    def test_normalize_above_p90_caps_at_one(self):
        assert quantile_normalize(120, 90) == 1.0

    def test_normalize_at_p90_is_exactly_one(self):
        assert quantile_normalize(90, 90) == 1.0

    def test_normalize_zero_pool_p90_is_zero(self):
        assert quantile_normalize(50, 0) == 0.0

    def test_activity_factor_caps_outlier(self):
        # C-010 has tiny values; give one company values far above pool P90
        snaps = {
            "A": ActivitySnapshot(100, 0, 0),
            "B": ActivitySnapshot(10, 0, 0),
            "C": ActivitySnapshot(5, 0, 0),
            "D": ActivitySnapshot(5, 0, 0),
            "E": ActivitySnapshot(5, 0, 0),
            "F": ActivitySnapshot(5, 0, 0),
            "G": ActivitySnapshot(5, 0, 0),
            "H": ActivitySnapshot(5, 0, 0),
            "I": ActivitySnapshot(5, 0, 0),
            "J": ActivitySnapshot(5, 0, 0),
        }
        reader = FakeActivityReader(snaps)
        res = activity_factor(reader, "A")
        # P90 of 10 values = 9th smallest = 5 -> A normalized = min(100/5,1)=1.0
        assert res.normalized[0] == 1.0
        assert res.factor == pytest.approx((1.0 + 0.0 + 0.0) / 3.0)

    def test_activity_factor_is_mean_of_three_normalized(self):
        reader = MockActivityReader()
        p90d, p90c, p90i = compute_pool_p90s(reader)
        snap = reader.get_activity("C-002")
        expect = (
            min(snap.active_days / p90d, 1.0)
            + min(snap.checkin_count / p90c, 1.0)
            + min(snap.interaction_count / p90i, 1.0)
        ) / 3.0
        assert activity_factor(reader, "C-002").factor == pytest.approx(expect)

    def test_pool_p90_matches_manual_nearest_rank(self):
        reader = MockActivityReader()
        days = sorted(reader.get_activity(c).active_days for c in reader.pool_company_ids())
        assert compute_pool_p90s(reader)[0] == float(days[math.ceil(0.9 * len(days)) - 1])


# ---------------------------------------------------------------
# 2. Bayesian smoothing at 0 / 3 / 20 samples
# ---------------------------------------------------------------


class TestBayesianSmoothing:
    def recs(self, n: int, accepted: int) -> list[ResponseRecord]:
        return [ResponseRecord("R%03d" % i, i < accepted) for i in range(n)]

    def test_zero_samples_returns_none(self):
        reader = FakeResponseReader({"X": self.recs(0, 0)})
        res = responsiveness_factor(reader, "X")
        assert res.factor is None
        assert res.evidence.total_requests == 0
        assert res.evidence.accepted_7d == 0

    def test_three_samples_prior_dominates(self):
        # 3 requests, 3 accepted: (3 + 0.5*5) / (3 + 5) = 5.5/8 = 0.6875
        reader = FakeResponseReader({"X": self.recs(3, 3)})
        res = responsiveness_factor(reader, "X")
        assert res.factor == pytest.approx((3 + PRIOR_MEAN * PRIOR_STRENGTH) / (3 + PRIOR_STRENGTH))
        assert res.factor == pytest.approx(0.6875)

    def test_three_samples_all_rejected(self):
        # (0 + 2.5) / 8 = 0.3125
        reader = FakeResponseReader({"X": self.recs(3, 0)})
        assert responsiveness_factor(reader, "X").factor == pytest.approx(0.3125)

    def test_twenty_samples_all_accepted(self):
        # (20 + 2.5) / 25 = 0.9
        reader = FakeResponseReader({"X": self.recs(20, 20)})
        assert responsiveness_factor(reader, "X").factor == pytest.approx(0.9)

    def test_twenty_samples_none_accepted(self):
        # (0 + 2.5) / 25 = 0.1
        reader = FakeResponseReader({"X": self.recs(20, 0)})
        assert responsiveness_factor(reader, "X").factor == pytest.approx(0.1)

    def test_twenty_samples_half_accepted(self):
        # (10 + 2.5) / 25 = 0.5
        reader = FakeResponseReader({"X": self.recs(20, 10)})
        assert responsiveness_factor(reader, "X").factor == pytest.approx(0.5)

    def test_threshold_boundary_two_vs_three(self):
        two = FakeResponseReader({"X": self.recs(2, 2)})
        three = FakeResponseReader({"Y": self.recs(3, 2)})
        assert responsiveness_factor(two, "X").factor is None
        assert responsiveness_factor(three, "Y").factor is not None

    def test_smoothing_pulls_toward_prior(self):
        # With 3/3 accepted the smoothed value must be below the raw 1.0.
        reader = FakeResponseReader({"X": self.recs(3, 3)})
        assert responsiveness_factor(reader, "X").factor < 1.0

    def test_mock_pool_full_range(self):
        reader = MockResponseReader()
        assert responsiveness_factor(reader, "C-001").factor == pytest.approx((20 + 2.5) / 25)
        assert responsiveness_factor(reader, "C-009").factor is None
        assert responsiveness_factor(reader, "C-010").factor is None


# ---------------------------------------------------------------
# 3. evidence text generated from field values & consistent
# ---------------------------------------------------------------


class TestEvidenceText:
    def test_activity_text_contains_exact_numbers(self):
        reader = MockActivityReader()
        res = activity_factor(reader, "C-005")
        text = activity_evidence_text(res.evidence)
        assert str(res.evidence.active_days) in text
        assert str(res.evidence.checkin_count) in text
        assert str(res.evidence.interaction_count) in text

    def test_activity_text_names_sources(self):
        text = activity_evidence_text(
            activity_factor(MockActivityReader(), "C-003").evidence
        )
        assert "活跃" in text and "签到" in text and "互动" in text

    def test_activity_text_source_labels_pinned(self):
        # Source labels must match the work-order example style
        # ("来源：活动签到") and the daily-summary feed attribution.
        text = activity_evidence_text(
            activity_factor(MockActivityReader(), "C-003").evidence
        )
        assert "来源：会员活跃日汇总、活动签到" in text

    def test_response_text_matches_counts_20_samples(self):
        reader = MockResponseReader()
        res = responsiveness_factor(reader, "C-002")  # 16/20 accepted
        text_res = compute_factor(MockActivityReader(), reader, "C-002")
        assert str(res.evidence.total_requests) in text_res.responsiveness_evidence_text
        assert str(res.evidence.accepted_7d) in text_res.responsiveness_evidence_text
        assert "180" in text_res.responsiveness_evidence_text

    def test_full_report_text_consistent_with_raw_fields(self):
        report = compute_factor(MockActivityReader(), MockResponseReader(), "C-006")
        # 5/20 accepted in the mock
        assert "收到对接20次" in report.responsiveness_evidence_text
        assert "确认5次" in report.responsiveness_evidence_text
        # activity numbers straight from the mock table (30, 3, 10)
        assert "活跃30天" in report.activity_evidence_text
        assert "签到3次" in report.activity_evidence_text
        assert "互动10次" in report.activity_evidence_text

    def test_factor_value_matches_weights(self):
        report = compute_factor(MockActivityReader(), MockResponseReader(), "C-004")
        expect = ACTIVITY_WEIGHT * report.activity_factor + RESPONSE_WEIGHT * report.responsiveness_factor
        assert report.factor == pytest.approx(expect)


# ---------------------------------------------------------------
# 4. samples < 3: no responsiveness reason
# ---------------------------------------------------------------


class TestInsufficientSamples:
    def test_below_threshold_shows_fixed_notice(self):
        report = compute_factor(MockActivityReader(), MockResponseReader(), "C-009")
        assert report.responsiveness_evidence_text == INSUFFICIENT_RESPONSE_TEXT
        assert "响应数据不足" in report.responsiveness_evidence_text

    def test_below_threshold_factor_is_none(self):
        report = compute_factor(MockActivityReader(), MockResponseReader(), "C-010")
        assert report.factor is None
        assert report.responsiveness_factor is None

    def test_below_threshold_has_response_reason_false(self):
        for cid in ("C-009", "C-010"):
            report = compute_factor(MockActivityReader(), MockResponseReader(), cid)
            assert report.has_response_reason is False

    def test_below_threshold_activity_part_still_computed(self):
        report = compute_factor(MockActivityReader(), MockResponseReader(), "C-009")
        assert report.activity_factor is not None
        assert report.activity_evidence_text != INSUFFICIENT_RESPONSE_TEXT

    def test_at_threshold_reason_generated(self):
        act = FakeActivityReader({
            "X": ActivitySnapshot(active_days=10, checkin_count=2, interaction_count=5),
            "Y": ActivitySnapshot(active_days=20, checkin_count=4, interaction_count=8),
        })
        reader = FakeResponseReader({"X": [ResponseRecord("R1", True), ResponseRecord("R2", True), ResponseRecord("R3", False)]})
        report = compute_factor(act, reader, "X")
        assert report.has_response_reason is True
        assert report.responsiveness_evidence_text != INSUFFICIENT_RESPONSE_TEXT


# ---------------------------------------------------------------
# weights & constants sanity
# ---------------------------------------------------------------


class TestConstants:
    def test_weights_match_spec(self):
        assert ACTIVITY_WEIGHT == 0.6
        assert RESPONSE_WEIGHT == 0.4
        assert ACTIVITY_WEIGHT + RESPONSE_WEIGHT == pytest.approx(1.0)

    def test_prior_matches_spec(self):
        assert PRIOR_MEAN == 0.5
        assert PRIOR_STRENGTH == 5

    def test_min_samples_matches_spec(self):
        assert MIN_RESPONSE_SAMPLES == 3
