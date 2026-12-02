import json
import pytest


@pytest.mark.parametrize(
    "trigger,product",
    [
        ("hardware_damage", "EDP equipment damage"),
        ("offtaker_default", "Compute Default Protection"),
    ],
)
def test_claim_branch(client, monkeypatch, trigger, product):
    monkeypatch.setenv("CUSTODIANS", json.dumps({"reviewer": "test-reviewer"}))
    deal = client.get("/api/v1/deals").json()[0]["id"]
    key = client.post(
        f"/api/v1/recovery/{deal}/trigger", json={"trigger": trigger}
    ).json()["case_id"]
    for step in range(4):
        response = client.post(
            f"/api/v1/recovery/{key}/advance-step",
            headers={"Authorization": "Bearer test-reviewer"},
            json={"expected_step": step, "evidence": "fixture receipt"},
        )
        assert response.status_code == 200
    case = client.get(f"/api/v1/recovery/{key}").json()
    assert case["step"] == 4 and case["packet"]["claim_type"] == product
