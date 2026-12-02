# -*- coding: utf-8 -*-
"""Read adapter interfaces for S3-MATCH-021.

The factor engine only depends on these three callables, so it can run
against the real S3-TRK / S2-CRM services later or against mocks now.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ActivitySnapshot:
    """90-day activity counters for one candidate company.

    Fields (all integers, all fictional in tests):
        active_days      - mini-program active days in the window
        checkin_count    - event check-in count in the window
        interaction_count- effective interaction count in the window
    """

    active_days: int
    checkin_count: int
    interaction_count: int


class ActivityReader(Protocol):
    """Reads 90-day activity snapshots (S3-TRK daily summary API)."""

    def get_activity(self, company_id: str) -> ActivitySnapshot:
        """Return the activity snapshot for one company."""
        ...

    def pool_company_ids(self) -> list[str]:
        """Return ids of all candidate companies in the current pool."""
        ...


@dataclass(frozen=True)
class ResponseRecord:
    """One connection request received by the candidate (S2-CRM data).

    Fields:
        request_id      - unique id of the connection request
        responded_in_7d - True if the candidate confirmed willingness
                          within 7 days
    """

    request_id: str
    responded_in_7d: bool


class ResponseReader(Protocol):
    """Reads 180-day connection-request history (S2-CRM records)."""

    def get_response_records(self, company_id: str) -> list[ResponseRecord]:
        """Return all connection requests received by one company."""
        ...
