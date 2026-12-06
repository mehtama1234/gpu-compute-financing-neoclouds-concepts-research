def test_schedule_and_receivables(client):
    base = "/api/v1"
    d = client.post(
        base + "/deals",
        json={
            "name": "New deployment",
            "principal": 80000000,
            "annual_revenue": 48000000,
            "rate": 0.095,
            "tenor_months": 36,
        },
    ).json()
    radar = base + "/radar/" + d["id"]
    plan = {
        "start": "2026-01-01",
        "outside_delivery_cutoff_date": "2026-05-31",
        "days": [90, 30, 25, 20],
        "standby_usd_per_day": 14000,
    }
    p = client.post(radar + "/critical-path", json=plan)
    assert (
        p.status_code == 200
        and p.json()["late"]
        and p.json()["daily_carry"] == 34821.92
    )
    assert client.get(radar + "/critical-path").json() == p.json()
    for month in (1, 2, 3):
        invoice = {
            "reference": f"order-{month}",
            "invoiced_on": f"2026-0{month}-01",
            "paid_on": f"2026-0{month}-{month + 10}",
            "paid_usd": 1000,
        }
        saved = client.post(radar + "/invoices", json=invoice)
        assert saved.status_code == 201
        assert client.post(radar + "/invoices", json=invoice).json() == saved.json()
    assert next(
        signal["status"]
        for signal in client.get(radar + "/alerts").json()["signals"]
        if signal["name"] == "Days-to-pay drift"
    ) == "BLOCKER"
