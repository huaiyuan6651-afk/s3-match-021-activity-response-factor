# -*- coding: utf-8 -*-
"""Deterministic mock adapter implementing the S3-MATCH-021 interfaces.

Stands in for S3-TRK (activity tracking) and S2-CRM (connection
requests). All data is fictional and deterministic so tests are stable.
Integration points to swap in the real services are noted in README.md.
"""

from __future__ import annotations

from package.data_adapter import ActivitySnapshot, ResponseRecord

# Fictional candidate pool: 10 companies with distinct behaviour shapes.
# _ACT: company_id -> (active_days, checkins, interactions) over 90 days.
_ACT: dict[str, tuple[int, int, int]] = {
    "C-001": (78, 12, 41),
    "C-002": (64, 9, 33),
    "C-003": (55, 7, 25),
    "C-004": (47, 5, 19),
    "C-005": (38, 4, 14),
    "C-006": (30, 3, 10),
    "C-007": (21, 2, 7),
    "C-008": (14, 1, 4),
    "C-009": (8, 0, 2),
    "C-010": (3, 0, 1),
}

# _RESP: company_id -> list of (request_id, responded_in_7d) over 180 days.
_RESP: dict[str, list[tuple[str, bool]]] = {
    "C-001": [("R-%03d" % i, True) for i in range(1, 21)],           # 20/20
    "C-002": [("R-%03d" % i, i % 5 != 0) for i in range(1, 21)],     # 16/20
    "C-003": [("R-%03d" % i, i <= 14) for i in range(1, 21)],        # 14/20
    "C-004": [("R-%03d" % i, i <= 11) for i in range(1, 21)],        # 11/20
    "C-005": [("R-%03d" % i, i <= 8) for i in range(1, 21)],         # 8/20
    "C-006": [("R-%03d" % i, i <= 5) for i in range(1, 21)],         # 5/20
    "C-007": [("R-%03d" % i, i <= 3) for i in range(1, 21)],         # 3/20
    "C-008": [("R-%03d" % i, i <= 2) for i in range(1, 21)],         # 2/20
    "C-009": [("R-901", True), ("R-902", False)],                    # 2 samples -> below threshold
    "C-010": [],                                                     # 0 samples -> below threshold
}


class MockActivityReader:
    """In-memory ActivityReader over fictional 90-day counters."""

    def get_activity(self, company_id: str) -> ActivitySnapshot:
        d, c, i = _ACT[company_id]
        return ActivitySnapshot(active_days=d, checkin_count=c, interaction_count=i)

    def pool_company_ids(self) -> list[str]:
        return sorted(_ACT.keys())


class MockResponseReader:
    """In-memory ResponseReader over fictional 180-day requests."""

    def get_response_records(self, company_id: str) -> list[ResponseRecord]:
        return [ResponseRecord(rid, ok) for rid, ok in _RESP.get(company_id, [])]
