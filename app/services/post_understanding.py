from __future__ import annotations

from app.models.domain import NormalizedArticle, PostAnalysis
from app.services.providers import LLMProvider


class PostUnderstandingService:
    def __init__(self, provider: LLMProvider) -> None:
        self.provider = provider

    async def analyze(self, article: NormalizedArticle) -> PostAnalysis:
        image_observations = await self.provider.describe_images(article.images)
        return await self.provider.analyze_post(article, image_observations)
