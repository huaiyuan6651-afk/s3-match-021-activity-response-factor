# -*- coding: utf-8 -*-
"""S3-MATCH-021: activity & responsiveness scoring factors.

Two factors for candidate companies in the member-space matching engine:

1. Activity factor (activity): normalized mean of three sub-metrics over
   the last 90 days - mini-program active days, event check-ins, and
   effective interactions. Each sub-metric is normalized by the P90 of
   the current pool (capped at 1.0), then the three are averaged.

2. Responsiveness factor (responsiveness): Bayesian-smoothed rate of
   accepting connection requests within 7 days over the last 180 days.
   Prior mean 0.5, prior strength 5 (pseudo counts: 2.5 accepted,
   2.5 total). Requires at least MIN_RESPONSE_SAMPLES observed requests,
   otherwise the factor is None and no evidence text is generated.

Final factor value = 0.6 * activity + 0.4 * responsiveness.

All data access goes through a read adapter (see data_adapter.py) so the
factor functions depend on interfaces, not storage. A mock adapter with
deterministic fictional data is provided (data_adapter_mock.py).

Evidence texts are generated strictly from underlying field values. When
response samples are below the threshold, the responsiveness evidence
text is the fixed notice "响应数据不足" and no reason for the
responsiveness part is generated.

Only fictional test data is used. No real persons or companies.
"""
