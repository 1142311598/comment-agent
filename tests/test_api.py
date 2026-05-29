from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.pipeline import build_service
from app.services.reddit_learning import FixtureRedditClient

FIXTURES = {
    "posts": [],
    "comments": {},
}


def build_test_client(tmp_path: Path) -> TestClient:
    settings = Settings(mock_reply_log_path=str(tmp_path / "mock_replies.jsonl"))
    service = build_service(settings, reddit_client=FixtureRedditClient(settings, FIXTURES))
    app = create_app(settings=settings, service=service)
    return TestClient(app)


def test_generate_endpoint_returns_structured_payload(tmp_path: Path) -> None:
    client = build_test_client(tmp_path)
    response = client.post(
        "/api/v1/comments/generate",
        json={
            "article": {
                "title": "Sample title",
                "summary": "Sample summary",
                "body": "A longer body that gives the agent enough detail to produce comments.",
                "images": [{"url": "https://example.com/image.png", "alt_text": "sample image"}],
            },
            "enable_reddit_search": False,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["analysis"]["summary"]
    assert len(payload["comments"]) >= 3
    assert payload["reddit"]["retrieval_status"] == "skipped"


def test_generate_endpoint_validates_missing_input(tmp_path: Path) -> None:
    client = build_test_client(tmp_path)
    response = client.post("/api/v1/comments/generate", json={})
    assert response.status_code == 422
    payload = response.json()
    assert payload["error"]["code"] == "validation_error"


def test_reply_endpoint_supports_mock_mode(tmp_path: Path) -> None:
    client = build_test_client(tmp_path)
    response = client.post(
        "/api/v1/comments/reply",
        json={
            "target_url": "https://example.com/post/1",
            "comment_text": "This is a mock comment.",
            "mode": "mock",
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["result"]["status"] == "published"
    assert (tmp_path / "mock_replies.jsonl").exists()
