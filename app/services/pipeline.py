from __future__ import annotations

from typing import Sequence

from app.core.config import Settings
from app.models.domain import (
    GenerateCommentsRequest,
    GenerateCommentsResponse,
    ReplyRequest,
    ReplyResponse,
    StepStatus,
)
from app.services.article_fetcher import ArticleFetcher
from app.services.comment_generation import CommentGenerationService
from app.services.post_understanding import PostUnderstandingService
from app.services.publishers import PublisherService
from app.services.providers import build_provider
from app.services.reddit_learning import RedditLearningService, RedditClient


class CommentAgentService:
    def __init__(
        self,
        settings: Settings,
        *,
        article_fetcher: ArticleFetcher | None = None,
        post_understanding_service: PostUnderstandingService | None = None,
        reddit_learning_service: RedditLearningService | None = None,
        comment_generation_service: CommentGenerationService | None = None,
        publisher_service: PublisherService | None = None,
    ) -> None:
        provider = build_provider(settings)
        self.settings = settings
        self.article_fetcher = article_fetcher or ArticleFetcher(settings)
        self.post_understanding_service = post_understanding_service or PostUnderstandingService(provider)
        self.reddit_learning_service = reddit_learning_service or RedditLearningService(settings, provider)
        self.comment_generation_service = comment_generation_service or CommentGenerationService(provider)
        self.publisher_service = publisher_service or PublisherService(settings)

    async def generate(self, request: GenerateCommentsRequest) -> GenerateCommentsResponse:
        step_status: list[StepStatus] = []
        article = await self.article_fetcher.normalize(request.article_url, request.article)
        step_status.append(
            StepStatus(
                name="normalize_article",
                status="ok",
                message="已完成新闻内容归一化。",
            )
        )

        analysis = await self.post_understanding_service.analyze(article)
        image_degraded = any(observation.analysis_mode == "fallback" for observation in analysis.image_observations)
        step_status.append(
            StepStatus(
                name="analyze_post",
                status="degraded" if image_degraded else "ok",
                message=(
                    "已完成新闻与图片理解。"
                    if not image_degraded
                    else "已完成新闻理解，图片分析使用降级模式。"
                ),
            )
        )

        reddit = await self.reddit_learning_service.learn(
            article,
            analysis,
            enabled=request.enable_reddit_search,
            max_reference_comments=request.max_reference_comments,
        )
        step_status.append(
            StepStatus(
                name="learn_reddit_patterns",
                status=reddit.retrieval_status,
                message=reddit.message,
            )
        )

        styles = request.styles or list(self.settings.default_styles)
        comments = await self.comment_generation_service.generate(
            article,
            analysis,
            reddit,
            styles,
            request.max_candidates,
        )
        step_status.append(
            StepStatus(
                name="generate_comments",
                status="ok",
                message=f"已生成 {len(comments)} 条原创评论候选。",
            )
        )

        return GenerateCommentsResponse(
            article=article,
            analysis=analysis,
            reddit=reddit,
            comments=comments,
            step_status=step_status,
        )

    async def reply(self, request: ReplyRequest) -> ReplyResponse:
        result = await self.publisher_service.publish(
            request.mode,
            request.target_url,
            request.comment_text,
        )
        return ReplyResponse(result=result)


def build_service(settings: Settings, reddit_client: RedditClient | None = None) -> CommentAgentService:
    provider = build_provider(settings)
    return CommentAgentService(
        settings,
        article_fetcher=ArticleFetcher(settings),
        post_understanding_service=PostUnderstandingService(provider),
        reddit_learning_service=RedditLearningService(settings, provider, reddit_client=reddit_client),
        comment_generation_service=CommentGenerationService(provider),
        publisher_service=PublisherService(settings),
    )
