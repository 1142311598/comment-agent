from __future__ import annotations

from app.models.domain import GeneratedComment, NormalizedArticle, PostAnalysis, RedditLearningResult
from app.services.providers import LLMProvider


class CommentGenerationService:
    def __init__(self, provider: LLMProvider) -> None:
        self.provider = provider

    async def generate(
        self,
        article: NormalizedArticle,
        analysis: PostAnalysis,
        reddit_result: RedditLearningResult,
        styles: list[str],
        max_candidates: int,
    ) -> list[GeneratedComment]:
        comments = await self.provider.generate_comments(
            article,
            analysis,
            reddit_result,
            styles,
            max_candidates,
        )
        deduped: list[GeneratedComment] = []
        seen: set[str] = set()
        for comment in comments:
            key = "".join(comment.text.lower().split())
            if key in seen:
                continue
            seen.add(key)
            deduped.append(comment)
        if len(deduped) >= 3:
            return deduped[:max_candidates]
        return deduped
