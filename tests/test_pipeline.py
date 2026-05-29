from pathlib import Path

import pytest

from app.core.config import Settings
from app.models.domain import GenerateCommentsRequest, RawArticleInput, ImageInput
from app.services.pipeline import build_service
from app.services.reddit_learning import FixtureRedditClient

FIXTURES = {
    "posts": [
        {
            "title": "Big Tech finds a tariff workaround",
            "url": "https://www.reddit.com/r/investing/comments/example1/big_tech_finds_a_tariff_workaround/",
            "subreddit": "investing",
            "score": 950,
            "num_comments": 120,
        }
    ],
    "comments": {
        "https://www.reddit.com/r/investing/comments/example1/big_tech_finds_a_tariff_workaround/": [
            {
                "kind": "t1",
                "data": {
                    "body": "Turns out the free market now comes with a VIP lane for anyone who can prepay enough capex.",
                    "ups": 811,
                },
            },
            {
                "kind": "t1",
                "data": {
                    "body": "This isn't reshoring, it's tariff insurance with a press release attached.",
                    "ups": 702,
                },
            },
        ]
    },
}


@pytest.mark.asyncio
async def test_pipeline_generates_comments_and_patterns(tmp_path: Path) -> None:
    settings = Settings(mock_reply_log_path=str(tmp_path / "mock_replies.jsonl"))
    reddit_client = FixtureRedditClient(settings, FIXTURES)
    service = build_service(settings, reddit_client=reddit_client)

    request = GenerateCommentsRequest(
        article=RawArticleInput(
            title="Apple's $100 billion investment sparks tariff carveout hopes",
            summary="Investors rallied after Apple announced a major US manufacturing push.",
            body=(
                "Apple said it would invest $100 billion into US manufacturing and supply chain expansion. "
                "Markets interpreted the move as a sign the Trump tariff regime could exempt companies that invest domestically."
            ),
            images=[ImageInput(url="https://example.com/apple-factory.jpg", alt_text="Tim Cook at a White House event")],
        )
    )

    response = await service.generate(request)

    assert response.analysis.summary
    assert len(response.comments) >= 3
    assert response.reddit.reference_comments
    assert any("套路" in item for item in response.reddit.pattern_summary)
    assert response.step_status[2].status == "ok"
