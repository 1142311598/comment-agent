from __future__ import annotations

import asyncio
import json
from pathlib import Path

from app.core.config import Settings
from app.models.domain import GenerateCommentsRequest, ImageInput, RawArticleInput
from app.services.pipeline import build_service
from app.services.reddit_learning import FixtureRedditClient

FIXTURES = {
    "posts": [
        {
            "title": "Apple may have just bought itself a tariff exception",
            "url": "https://www.reddit.com/r/stocks/comments/example2/apple_may_have_just_bought_itself_a_tariff_exception/",
            "subreddit": "stocks",
            "score": 1200,
            "num_comments": 240,
        },
        {
            "title": "Corporate capex as policy leverage",
            "url": "https://www.reddit.com/r/economics/comments/example3/corporate_capex_as_policy_leverage/",
            "subreddit": "economics",
            "score": 875,
            "num_comments": 98,
        },
    ],
    "comments": {
        "https://www.reddit.com/r/stocks/comments/example2/apple_may_have_just_bought_itself_a_tariff_exception/": [
            {
                "kind": "t1",
                "data": {
                    "body": "Turns out industrial policy is just a loyalty program for companies with nine-figure budgets.",
                    "ups": 884,
                },
            },
            {
                "kind": "t1",
                "data": {
                    "body": "This reads less like reshoring and more like tariff insurance with better branding.",
                    "ups": 721,
                },
            },
        ],
        "https://www.reddit.com/r/economics/comments/example3/corporate_capex_as_policy_leverage/": [
            {
                "kind": "t1",
                "data": {
                    "body": "If the exemption is real, the policy takeaway is simple: pay to play.",
                    "ups": 533,
                },
            }
        ],
    },
}

ARTICLE_INPUT = {
    "title": "Apple's $100 billion U.S. investment sparks market rally and tariff carveout debate",
    "summary": "A large domestic manufacturing commitment from Apple lifted suppliers and fueled expectations of tariff exemptions for firms that invest in the U.S.",
    "body": (
        "Apple announced a $100 billion commitment to expand U.S. manufacturing and its supply chain footprint. "
        "Investors interpreted the move as a signal that the Trump administration could exempt heavy domestic investors from new tariff pressure, "
        "especially after Apple executives appeared with President Trump and highlighted chip, glass, and component partnerships inside the U.S. "
        "The rally spread to suppliers such as Corning, GlobalFoundries, Amkor, Broadcom, Applied Materials, and Texas Instruments. "
        "Supporters see the plan as proof that policy can redirect industrial investment, while critics question whether this creates a pay-to-play system for tariff relief."
    ),
    "images": [
        {
            "url": "https://example.com/apple-white-house.jpg",
            "alt_text": "Tim Cook and President Trump at a White House investment announcement",
            "caption": "White House investment event",
        }
    ],
}


async def main() -> None:
    root = Path(__file__).resolve().parents[1]
    examples_dir = root / "examples"
    examples_dir.mkdir(parents=True, exist_ok=True)

    with (examples_dir / "article_input.json").open("w", encoding="utf-8") as file:
        json.dump(ARTICLE_INPUT, file, ensure_ascii=False, indent=2)

    settings = Settings(mock_reply_log_path=str(root / "data" / "mock_replies.jsonl"))
    service = build_service(settings, reddit_client=FixtureRedditClient(settings, FIXTURES))
    response = await service.generate(
        GenerateCommentsRequest(
            article=RawArticleInput(
                title=ARTICLE_INPUT["title"],
                summary=ARTICLE_INPUT["summary"],
                body=ARTICLE_INPUT["body"],
                images=[ImageInput.model_validate(item) for item in ARTICLE_INPUT["images"]],
            )
        )
    )
    with (examples_dir / "generated_comment_example.json").open("w", encoding="utf-8") as file:
        json.dump(response.model_dump(mode="json"), file, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    asyncio.run(main())
