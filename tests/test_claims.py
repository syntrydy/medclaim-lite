from medclaim import db
from medclaim.billing.history import get_statement_history
from medclaim.billing.statement import build_statement
from medclaim.claims import submit_claim, void_claim, void_claim_legacy


def test_submit_creates_active_claim(client, seed):
    cid = submit_claim("P-1042", "BCBS-001", "2024-07-01", 12_000, 0)
    ids = [l.claim_id for l in get_statement_history("P-1042")]
    assert cid in ids


def test_modern_void_hides_claim_from_history(client):
    cid = submit_claim("P-1042", "BCBS-001", "2024-07-02", 5_000, 0)
    void_claim(cid, reason="entered in error")
    ids = [l.claim_id for l in get_statement_history("P-1042")]
    assert cid not in ids


def test_modern_void_records_in_void_log(client):
    cid = submit_claim("P-1042", "BCBS-001", "2024-07-03", 5_000, 0)
    void_claim(cid, reason="dupe")
    conn = db.connect()
    try:
        row = conn.execute(
            "select method from void_log where claim_id = ?", (cid,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    assert row["method"] == "modern"


def test_legacy_void_records_in_void_log(client):
    # the legacy path still records the void in the audit log.
    cid = submit_claim("P-1042", "BCBS-001", "2024-07-04", 5_000, 0)
    void_claim_legacy(cid, reason="correction")
    conn = db.connect()
    try:
        row = conn.execute(
            "select method from void_log where claim_id = ?", (cid,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    assert row["method"] == "legacy"


def test_legacy_void_hides_claim_from_history(client):
    # T-103: the legacy path logged the void but left the claim visible.
    cid = submit_claim("P-1042", "BCBS-001", "2024-07-05", 5_000, 0)
    void_claim_legacy(cid, reason="correction")
    ids = [l.claim_id for l in get_statement_history("P-1042")]
    assert cid not in ids


def test_legacy_void_hides_only_the_voided_era1_claim(client):
    # Seeded claims have is_deleted NULL (ADR-002). Voiding one must hide it
    # without hiding the patient's other NULL claim.
    void_claim_legacy("C-1042-01", reason="correction")
    ids = [l.claim_id for l in get_statement_history("P-1042")]
    assert ids == ["C-1042-02"]


def test_legacy_void_removes_claim_from_statement_balance(client):
    # Seeded P-1042: C-1042-01 is 22_000; C-1042-02 is 9_500 less 500 adjustment.
    void_claim_legacy("C-1042-01", reason="correction")
    stmt = build_statement("P-1042")
    assert [l.claim_id for l in stmt.lines] == ["C-1042-02"]
    assert stmt.balance_cents == 9_000
