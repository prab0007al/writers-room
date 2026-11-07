import pytest
from fastapi.testclient import TestClient

from app import store
from app import main

ADMIN_HEADERS = {"X-Admin-Key": "test-key"}
SYNOPSIS = "A bride discovers her husband's first wife is still alive."


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("MONGODB_URI", "mongomock")
    monkeypatch.setenv("MONGODB_DB", "writers_room_api_test")
    store.db.cache_clear()
    store.reset_for_tests()
    monkeypatch.setattr(main, "ADMIN_KEY", "test-key")
    monkeypatch.setattr(main, "DAILY_CAP", 50)

    def fake_generate(series_id, episode_id):
        episode = store.get_episode(episode_id)
        assert episode is not None
        series = store.get_series(series_id)
        if series is not None and not series.get("bible"):
            store.save_bible(series_id, {"title": "Test series"})
        store.update_episode(
            episode_id,
            status="review",
            stage="done",
            beats={"hook": "A door opens.", "cliffhanger": "A secret appears."},
            final_script="Test episode script.",
            final_round=0,
            rounds=[
                {
                    "round": 0,
                    "words": 350,
                    "draft": "Test episode script.",
                    "hook": {},
                    "continuity": {"issues": []},
                }
            ],
            summary={"summary": "A secret appears.", "facts": []},
        )

    monkeypatch.setattr(main, "generate", fake_generate)
    with TestClient(main.app) as test_client:
        yield test_client
    store.reset_for_tests()
    store.db.cache_clear()


def create_series(client):
    response = client.post(
        "/api/series",
        headers=ADMIN_HEADERS,
        json={"synopsis": SYNOPSIS, "language": "hinglish"},
    )
    assert response.status_code == 202
    return response.json()


def test_health_and_reads_do_not_require_admin_key(client):
    assert client.get("/api/health").json() == {"ok": True}
    assert client.get("/api/series").status_code == 200
    assert client.get("/api/series").json() == []


def test_browser_pages_and_shared_javascript_are_served(client):
    ids = create_series(client)
    assert client.get("/").status_code == 200
    assert client.get(f"/series/{ids['series_id']}").status_code == 200
    episode_page = client.get(f"/episodes/{ids['episode_id']}")
    assert episode_page.status_code == 200
    assert episode_page.text.index("/static/app.js") < episode_page.text.index(
        "const EID"
    )
    assert "app.js\" defer" not in episode_page.text
    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "document.createTextNode" in script.text


def test_writes_require_admin_key_and_validate_input(client):
    assert (
        client.post("/api/series", json={"synopsis": SYNOPSIS}).status_code
        == 401
    )
    response = client.post(
        "/api/series",
        headers=ADMIN_HEADERS,
        json={"synopsis": "too short"},
    )
    assert response.status_code == 422


def test_series_creation_episode_review_and_approval_gate(client):
    ids = create_series(client)
    sid, eid = ids["series_id"], ids["episode_id"]

    episode = client.get(f"/api/episodes/{eid}")
    assert episode.status_code == 200
    assert episode.json()["status"] == "review"
    assert episode.json()["series_title"] == "Test series"

    series = client.get(f"/api/series/{sid}")
    assert series.status_code == 200
    assert len(series.json()["episodes"]) == 1
    assert "final_script" not in series.json()["episodes"][0]

    assert client.post(
        f"/api/series/{sid}/episodes", headers=ADMIN_HEADERS
    ).status_code == 409
    assert (
        client.post(f"/api/episodes/{eid}/approve", headers=ADMIN_HEADERS).status_code
        == 200
    )
    assert (
        client.post(f"/api/episodes/{eid}/approve", headers=ADMIN_HEADERS).status_code
        == 409
    )

    response = client.post(
        f"/api/series/{sid}/episodes", headers=ADMIN_HEADERS
    )
    assert response.status_code == 202
    next_ep = client.get(f"/api/episodes/{response.json()['episode_id']}")
    assert next_ep.json()["number"] == 2
    assert next_ep.json()["status"] == "review"


def test_reject_creates_new_attempt_with_reviewer_note(client):
    ids = create_series(client)
    rejected = client.post(
        f"/api/episodes/{ids['episode_id']}/reject",
        headers=ADMIN_HEADERS,
        json={"note": "Keep the first wife alive."},
    )
    assert rejected.status_code == 202
    assert (
        client.get(f"/api/episodes/{ids['episode_id']}").json()["status"]
        == "rejected"
    )
    new_episode = client.get(
        f"/api/episodes/{rejected.json()['episode_id']}"
    ).json()
    assert new_episode["attempt"] == 2
    assert new_episode["note"] == "Keep the first wife alive."
    assert new_episode["status"] == "review"


def test_retry_is_limited_to_failed_episode(client):
    ids = create_series(client)
    eid = ids["episode_id"]
    assert (
        client.post(f"/api/episodes/{eid}/retry", headers=ADMIN_HEADERS).status_code
        == 409
    )
    store.update_episode(eid, status="failed", note="Keep the visitor alive.")

    response = client.post(f"/api/episodes/{eid}/retry", headers=ADMIN_HEADERS)
    assert response.status_code == 202
    retry_episode = client.get(
        f"/api/episodes/{response.json()['episode_id']}"
    ).json()
    assert retry_episode["attempt"] == 2
    assert retry_episode["note"] == "Keep the visitor alive."
    assert retry_episode["status"] == "review"


def test_daily_generation_cap_applies_to_writes(client, monkeypatch):
    ids = create_series(client)
    assert (
        client.post(
            f"/api/episodes/{ids['episode_id']}/approve", headers=ADMIN_HEADERS
        ).status_code
        == 200
    )
    monkeypatch.setattr(main, "DAILY_CAP", 1)

    response = client.post(
        f"/api/series/{ids['series_id']}/episodes", headers=ADMIN_HEADERS
    )
    assert response.status_code == 429
    assert "Daily generation limit" in response.json()["detail"]


def test_missing_series_and_episode_return_404(client):
    assert client.get("/api/series/not-found").status_code == 404
    assert client.get("/api/episodes/not-found").status_code == 404
    assert (
        client.post(
            "/api/series/not-found/episodes", headers=ADMIN_HEADERS
        ).status_code
        == 404
    )


def test_restart_marks_queued_and_running_jobs_failed(client):
    series = store.create_series(SYNOPSIS, "english")
    queued = store.create_episode(series["id"], 1)
    running = store.create_episode(series["id"], 2)
    store.update_episode(running["id"], status="running")

    assert store.recover_stale_jobs() == 2
    for episode_id in (queued["id"], running["id"]):
        episode = store.get_episode(episode_id)
        assert episode is not None
        assert episode["status"] == "failed"
        assert episode["stage"] == "failed"
        assert "Server restarted" in episode["error"]
