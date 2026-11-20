"""Business explanations have stable thresholds and ordering."""

from optivoyage.optimize.reasons import reason_codes


def test_reason_thresholds() -> None:
    values = {
        "p50": 120.0,
        "last_year": 100.0,
        "sold_out_last_year": True,
        "cost": 85.0,
        "market_rate": 100.0,
        "price": 120.0,
        "event_intensity": 0.3,
        "refund_share": 0.5,
    }
    reasons = reason_codes(**values)
    assert [r.code for r in reasons] == [
        "DEMAND_SURGE",
        "SELLOUT_HISTORY",
        "RATE_BELOW_CURVE",
        "EVENT",
        "SAFE_SALVAGE",
        "HIGH_MARGIN",
    ]
    assert reasons[2].label == "Supplier rate 15% below market"
    assert reasons == reason_codes(**values)
    assert (
        reason_codes(
            p50=10,
            last_year=100,
            sold_out_last_year=False,
            cost=100,
            market_rate=100,
            price=110,
            event_intensity=0,
            refund_share=0,
        )
        == ()
    )
