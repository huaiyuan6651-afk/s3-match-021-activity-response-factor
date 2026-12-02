# -*- coding: utf-8 -*-
"""Demo: compute factors for the whole fictional mock pool.

Run from the repo root:  python demo.py
"""

from package.data_adapter_mock import MockActivityReader, MockResponseReader
from package.factors import compute_factor


def main() -> None:
    act, resp = MockActivityReader(), MockResponseReader()
    print("%-7s %10s %14s %16s  %s" % ("company", "factor", "activity", "responsiveness", "evidence"))
    for cid in act.pool_company_ids():
        r = compute_factor(act, resp, cid)
        f = "None" if r.factor is None else "%.4f" % r.factor
        rf = "None" if r.responsiveness_factor is None else "%.4f" % r.responsiveness_factor
        print("%-7s %10s %14.4f %16s  %s | %s" % (
            cid, f, r.activity_factor, rf,
            r.activity_evidence_text, r.responsiveness_evidence_text))


if __name__ == "__main__":
    main()
