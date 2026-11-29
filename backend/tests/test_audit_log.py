import sqlite3
import pytest
from app.audit import audit_log as al


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(al, "DB_PATH", str(tmp_path / "audit.db"))


def _log(n=3):
    for i in range(n):
        al.log_event(question=f"What is the target A1C? {i}", status="success", user_id=i, user_role="doctor",
                     sources=["dc26s006 p.4"], retrieval_scores=[0.9], grounded=True,
                     model_version="gpt-oss-120b", pipeline_version="rerank-minilm-v1", response_time_ms=1200)


def test_chain_ok():
    _log()
    assert al.verify_chain() == (True, 3, None)


def test_scrubs_identifiers_but_keeps_clinical_numbers():
    s = al.scrub("My email is a.b@x.com, call +92 300 1234567, MRN 12345678, glucose 650, A1C 6.5")
    assert "a.b@x.com" not in s and "1234567" not in s and "12345678" not in s
    assert "650" in s and "6.5" in s


def test_update_and_delete_blocked():
    _log(1)
    c = sqlite3.connect(al.DB_PATH)
    with pytest.raises(sqlite3.DatabaseError):
        c.execute("UPDATE audit_log SET user_id='x'")
    with pytest.raises(sqlite3.DatabaseError):
        c.execute("DELETE FROM audit_log")


def test_tampering_is_detected():
    _log(4)
    c = sqlite3.connect(al.DB_PATH)
    c.execute("DROP TRIGGER audit_no_update")  # an attacker with raw DB access
    c.execute("UPDATE audit_log SET risk_level='normal' WHERE id=2")
    c.commit()
    ok, n, bad = al.verify_chain()
    assert not ok and bad == 2


def test_bad_status_does_not_raise(capsys):
    al.log_event(question="q", status="nonsense")
    assert "FAILED" in capsys.readouterr().err
