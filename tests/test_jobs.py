import json

import pytest

from app import jobs, llm, store


@pytest.fixture
def mongo(monkeypatch):
    monkeypatch.setenv("MONGODB_URI", "mongomock")
    monkeypatch.setenv("MONGODB_DB", "writers_room_test")
    store.db.cache_clear()
    store.reset_for_tests()
    yield
    store.reset_for_tests()
    store.db.cache_clear()


def test_generate_uses_approved_memory_and_saves_review_result(mongo, monkeypatch):
    series = store.create_series("A test synopsis for a serialized drama.", "english")
    first = store.create_episode(series["id"], 1)
    store.update_episode(
        first["id"],
        status="approved",
        beats={"cliffhanger": "A door opens."},
        summary={"summary": "Someone arrives.", "facts": ["A door opens."]},
    )
    rejected_attempt = store.create_episode(series["id"], 1, attempt=2)
    store.update_episode(rejected_attempt["id"], status="rejected")
    episode = store.create_episode(series["id"], 2, note="Keep the visitor alive.")

    class FakeBible:
        def model_dump(self):
            return {"title": "Test series"}

    monkeypatch.setattr(jobs, "showrunner_bible", lambda *args: FakeBible())
    calls = {}

    def fake_run(series_data, number, run_id, note="", progress=None):
        calls.update(
            series=series_data,
            number=number,
            run_id=run_id,
            note=note,
        )
        progress("writing the first draft")
        return {
            "number": number,
            "run_id": run_id,
            "final_script": "A generated script.",
            "rounds": [],
            "summary": {"summary": "The visitor arrives.", "facts": []},
        }

    monkeypatch.setattr(jobs, "run_episode", fake_run)
    jobs.generate(series["id"], episode["id"])

    result = store.get_episode(episode["id"])
    assert result is not None
    assert result["status"] == "review"
    assert result["stage"] == "done"
    assert result["final_script"] == "A generated script."
    assert result["note"] == "Keep the visitor alive."
    assert calls["number"] == 2
    assert calls["run_id"] == episode["id"]
    assert calls["note"] == "Keep the visitor alive."
    assert [item["id"] for item in calls["series"]["episodes"]] == [first["id"]]
    assert calls["series"]["bible"] == {"title": "Test series"}


def test_generate_records_pipeline_failure(mongo, monkeypatch):
    series = store.create_series("A test synopsis for a serialized drama.", "english")
    store.save_bible(series["id"], {"title": "Test series"})
    episode = store.create_episode(series["id"], 1)

    def fail(*args, **kwargs):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(jobs, "run_episode", fail)
    jobs.generate(series["id"], episode["id"])

    result = store.get_episode(episode["id"])
    assert result is not None
    assert result["status"] == "failed"
    assert result["stage"] == "failed"
    assert "model unavailable" in result["error"]


def test_llm_log_writes_jsonl_and_mongodb(mongo, monkeypatch, tmp_path):
    log_path = tmp_path / "runs.jsonl"
    monkeypatch.setattr(llm, "LOG", log_path)
    row = {"run_id": "episode-1", "agent": "writer", "input_tokens": 10}

    llm._log(row)

    assert json.loads(log_path.read_text(encoding="utf-8")) == row
    assert store.db().agent_calls.find_one({"run_id": "episode-1"})["agent"] == "writer"


def test_llm_mongodb_log_failure_does_not_break_jsonl(mongo, monkeypatch, tmp_path, capsys):
    log_path = tmp_path / "runs.jsonl"
    monkeypatch.setattr(llm, "LOG", log_path)

    def fail(_row):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(store, "log_call", fail)
    llm._log({"run_id": "episode-1"})

    assert json.loads(log_path.read_text(encoding="utf-8")) == {
        "run_id": "episode-1"
    }
    assert "MongoDB logging failed (RuntimeError)" in capsys.readouterr().err
