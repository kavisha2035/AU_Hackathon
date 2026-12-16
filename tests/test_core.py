from decimal import Decimal as D
import pytest
from app.calc.engine import safe_div, utilisation_headroom
from app.core.verify import citation_ok, fill_placeholders, number_guard
from app.core.models import CheckStatus as S
from app.policy import engine as pe


def test_div_zero_and_missing():
    assert safe_div("m", D(1), D(0), "f", "x").exception == "division by zero"
    assert safe_div("m", None, D(1), "f", "x").exception == "input missing"
    assert safe_div("m", D(1), D(-1), "f", "x").exception == "negative denominator"
    assert safe_div("m", D(1), D(3), "f", "x").result == D(1) / D(3)  # unrounded


def test_headroom():
    u, h = utilisation_headroom(D(30), D(10), D(50))
    assert u == D("0.8") and h == D(10)


def test_citation():
    assert citation_ok(D("57282100"), "post issue 5,72,82,100 shares")
    assert citation_ok(D("255.36"), "Anchor amount ₹ 255.36 crore")
    assert citation_ok(D("2553600000"), "Anchor amount ₹ 255.36 crore")
    assert not citation_ok(D("999"), "Anchor amount ₹ 255.36 crore")


def test_number_guard():
    t = fill_placeholders("Revenue was {r} crore", {"r": "100"})
    assert number_guard(t, {D(100)}) == []
    assert number_guard("Revenue was 101 crore", {D(100)}) == [D(101)]
    with pytest.raises(ValueError):
        fill_placeholders("{x}", {})


def test_mcap_conditional_and_missing():
    assert pe.min_mcap(D(650), D(700), D(57282100)).status in (S.FAIL, S.CONDITIONAL, S.PASS)
    assert pe.min_mcap(D(600), D(800), D(30_000_000)).status == S.CONDITIONAL
    assert pe.min_mcap(None, D(1), D(1)).status == S.MANUAL_REVIEW


def test_stop_loss_monitoring():
    r = pe.stop_loss(D(700))
    assert r.status == S.MONITORING and r.actual == "665.00"


def test_policy_lock():
    with pytest.raises(pe.PolicyBlocked):
        pe.assert_policy_ok("a", "b", [])
    with pytest.raises(pe.PolicyBlocked):
        pe.assert_policy_ok("a", "a", [{"rule_id": "X", "verified": False}])
