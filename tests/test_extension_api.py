"""The extension's routes in local mode, where, like every route, they need no key."""
from src.api.models import get_or_create_profile


def test_local_fill_data_needs_no_key(client, session):
    profile = get_or_create_profile(session)
    profile.name, profile.email = "Ada Lovelace", "ada@example.com"
    session.add(profile)
    session.commit()

    data = client.get("/extension/fill-data").json()
    assert data["contact"]["name"] == "Ada Lovelace" and data["contact"]["email"] == "ada@example.com"
    assert set(data["recurring_answers"]) >= {"work_authorization", "sponsorship_required"}
    assert data["learned"] == {} and data["has_cv"] is False


def test_local_answers_saved_by_the_extension_reach_the_local_agent(client):
    assert client.post("/extension/learned-answers", json={"items": [{"question": "Notice period?", "answer": "Two weeks"}]}).json() == {"saved": 1}
    assert [row["answer"] for row in client.get("/learned-answers").json()] == ["Two weeks"]
    # The same answer again changes nothing.
    assert client.post("/extension/learned-answers", json={"items": [{"question": "notice   period?", "answer": "Two weeks"}]}).json() == {"saved": 0}


def test_local_cv_download_without_a_cv_is_a_clear_404(client):
    response = client.get("/extension/cv")
    assert response.status_code == 404 and "Upload one" in response.json()["detail"]


def test_learned_answers_payload_is_bounded(client):
    too_many = [{"question": f"Question {i}", "answer": "x"} for i in range(201)]
    assert client.post("/extension/learned-answers", json={"items": too_many}).status_code == 422
