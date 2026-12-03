"""End-to-end test: Ledger-Collected ABS Remittances -> Sealed Investor Package -> Offline Rating-Agency Replay."""

from copy import deepcopy
from datetime import date, timedelta
import json
import pytest

from packages.reviewer.verify_abs import verify_abs_package
from test_credit_controls import _seed_locked_oracle_print
from test_facility import post_command, reserved_draw


def test_ledger_collected_abs_remittance_and_sealed_investor_package(
    client, monkeypatch
):
    monkeypatch.setenv("CUSTODIANS", json.dumps({"collector": "test-sensor"}))
    # 1. Two live facilities with active reserved draws
    base_1, _, url_1, _ = reserved_draw(client)
    base_2, _, url_2, _ = reserved_draw(client)
    deal_1 = base_1.split("/")[-1]
    deal_2 = base_2.split("/")[-1]

    # Book & repay on both facilities so real servicing repayments exist on the ledger
    for url, book_ref, repay_ref, repay_amt in [
        (url_1, "book-abs-1", "repay-abs-1", 1500),
        (url_2, "book-abs-2", "repay-abs-2", 2500),
    ]:
        client.post(
            url, json=post_command(client, url, "book", 4000, book_ref)
        ).raise_for_status()
        client.post(
            url, json=post_command(client, url, "repay", repay_amt, repay_ref)
        ).raise_for_status()

    # 2. Pool both facilities into an ABS structure
    pool = client.post(
        "/api/v1/portfolio/abs-pools",
        json=dict(
            reference="ComputeCredit-ABS-ClosedLoop-2026",
            deal_ids=[deal_1, deal_2],
            super_senior_pct=25.0,
            mezzanine_pct=55.0,
            equity_pct=20.0,
            rvi_floor_pct=25.0,
            stress_loss_pct=80.0,
        ),
    ).json()
    remit_base = f"/api/v1/portfolio/abs-pools/{pool['id']}/remittances"

    # 3. Period 1: Automatically collect real servicing repayments (1500 + 2500 = 4000 cents)
    p1 = client.post(
        remit_base + "/collect",
        json=dict(
            period_ref="2026-12",
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=1000,
            scheduled_mezz_principal_cents=500,
        ),
    )
    assert p1.status_code == 201, p1.text
    r1 = p1.json()
    assert r1["collected_cash_cents"] == 4000
    assert len(r1["cash_sources"]) == 2
    assert r1["rapid_amortization"] is False
    assert r1["waterfall"]["super_senior_principal_paid_cents"] == 1000
    assert r1["waterfall"]["equity_distribution_paid_cents"] == 2500

    # 4. Period 2: Record an oracle-pinned Collateral Re-Mark with LTV breach + 1500-cent RVI payout on Deal 1
    day = str(date.today() - timedelta(days=25))
    _seed_locked_oracle_print(client, "resale_ltv", "B300-ABS", day, 30.0)
    client.post(
        base_1 + "/collateral-remarks",
        json=dict(
            reference="abs-rvi-trigger-1",
            oracle_family="resale_ltv",
            sku="B300-ABS",
            oracle_day=day,
            unit_count=1,
            ltv_limit_pct=85.0,
            sale_proceeds_cents=3000,
            rvi_floor_cents=4500,
            rvi_premium_cents=0,
            oem_warranty_active=True,
            has_index_lapse_exclusion=False,
        ),
    ).raise_for_status()

    # Period 2 collects ONLY the newly arrived 1500-cent RVI payout (no double-counting of Period 1 repayments!)
    # AND automatically engages Turbo Rapid-Amortization due to Deal 1's LTV breach!
    p2 = client.post(
        remit_base + "/collect",
        json=dict(
            period_ref="2027-01",
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=100,
            scheduled_mezz_principal_cents=100,
        ),
    )
    assert p2.status_code == 201, p2.text
    r2 = p2.json()
    assert r2["collected_cash_cents"] == 1500
    assert r2["cash_sources"] == [
        dict(
            deal_id=deal_1,
            source_type="rvi_payout",
            reference="abs-rvi-trigger-1",
            amount_cents=1500,
        )
    ]
    assert r2["rapid_amortization"] is True
    assert r2["waterfall"]["equity_distribution_paid_cents"] == 0
    assert r2["waterfall"]["super_senior_principal_paid_cents"] == 1500

    # 5. Export sealed computecredit-abs-trustee/1 Investor Package & verify offline!
    pkg = client.get(remit_base + "/investor-package").json()
    summary = verify_abs_package(pkg)
    assert summary["verified"] is True
    assert summary["periods_verified"] == 2
    assert summary["receipts_reconciled"] == 3

    # Tampering with a single cent on an underlying cash receipt must fail offline replay
    tampered = deepcopy(pkg)
    tampered["record"]["remittances"][0]["cash_sources"][0]["amount_cents"] += 1
    with pytest.raises(ValueError, match="digest"):
        verify_abs_package(tampered)
