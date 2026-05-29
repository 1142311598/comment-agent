from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import Settings
from app.models.domain import PublishResult


class DryRunPublisher:
    async def publish(self, target_url: str, comment_text: str) -> PublishResult:
        return PublishResult(
            mode="dry_run",
            target_url=target_url,
            comment_text=comment_text,
            status="preview",
        )


class MockPublisher:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def publish(self, target_url: str, comment_text: str) -> PublishResult:
        result = PublishResult(
            mode="mock",
            target_url=target_url,
            comment_text=comment_text,
            status="published",
            record_path=self.settings.mock_reply_log_path,
        )
        path = Path(self.settings.mock_reply_log_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "publish_id": result.publish_id,
            "target_url": target_url,
            "comment_text": comment_text,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(payload, ensure_ascii=False) + "\n")
        return result


class PublisherService:
    def __init__(self, settings: Settings) -> None:
        self.publishers = {
            "dry_run": DryRunPublisher(),
            "mock": MockPublisher(settings),
        }

    async def publish(self, mode: str, target_url: str, comment_text: str) -> PublishResult:
        publisher = self.publishers[mode]
        return await publisher.publish(target_url, comment_text)
