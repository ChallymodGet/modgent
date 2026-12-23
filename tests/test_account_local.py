"""The account routes in local mode: export works, delete refuses (the data is the local files), nothing is rate limited."""
from src.api import limits


def test_local_export(client):
    client.put("/profile", json={"name": "Ada Lovelace"})
    data = client.get("/account/export").json()
    assert data["profile"]["name"] == "Ada Lovelace" and data["jobs"] == []


def test_local_delete_is_refused(client):
    response = client.request("DELETE", "/account", json={"confirm": "DELETE"})
    assert response.status_code == 400 and "jobs.db" in response.json()["detail"]


def test_local_mode_is_never_rate_limited(client, session):
    for _ in range(limits.EXPORT.times + 2):
        assert client.get("/account/export").status_code == 200
