from __future__ import annotations

from collections import Counter
from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import Settings
from app.models.domain import (
    NormalizedArticle,
    PostAnalysis,
    ReferenceComment,
    RedditLearningResult,
    RedditPost,
)
from app.services.providers import LLMProvider, score_reference_comment


class RedditClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def search_posts(self, query: str) -> list[RedditPost]:
        url = (
            f"{self.settings.reddit_base_url.rstrip('/')}"
            f"/search.json?q={quote(query)}&sort=relevance&limit={self.settings.max_related_posts}&type=link"
        )
        headers = {"User-Agent": self.settings.reddit_user_agent}
        async with httpx.AsyncClient(timeout=self.settings.request_timeout_seconds) as client:
            response = await client.get(url, headers=headers, follow_redirects=True)
            response.raise_for_status()
        data = response.json()
        posts: list[RedditPost] = []
        for child in data.get("data", {}).get("children", []):
            raw = child.get("data", {})
            permalink = raw.get("permalink") or ""
            posts.append(
                RedditPost(
                    title=raw.get("title", ""),
                    url=f"{self.settings.reddit_base_url.rstrip('/')}{permalink}" if permalink else raw.get("url", ""),
                    subreddit=raw.get("subreddit", "unknown"),
                    score=int(raw.get("score") or 0),
                    num_comments=int(raw.get("num_comments") or 0),
                )
            )
        return posts

    async def fetch_comments(self, post_url: str) -> list[dict[str, Any]]:
        comments_url = post_url.rstrip("/") + ".json?sort=top&limit=" + str(self.settings.max_comments_per_post)
        headers = {"User-Agent": self.settings.reddit_user_agent}
        async with httpx.AsyncClient(timeout=self.settings.request_timeout_seconds) as client:
            response = await client.get(comments_url, headers=headers, follow_redirects=True)
            response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list) or len(payload) < 2:
            return []
        return payload[1].get("data", {}).get("children", [])


class RedditLearningService:
    def __init__(
        self,
        settings: Settings,
        provider: LLMProvider,
        reddit_client: RedditClient | None = None,
    ) -> None:
        self.settings = settings
        self.provider = provider
        self.reddit_client = reddit_client or RedditClient(settings)

    async def learn(
        self,
        article: NormalizedArticle,
        analysis: PostAnalysis,
        *,
        enabled: bool,
        max_reference_comments: int,
    ) -> RedditLearningResult:
        query = self._build_query(article, analysis)
        if not enabled:
            return RedditLearningResult(
                retrieval_status="skipped",
                query=query,
                message="本次请求关闭了 Reddit 实时检索，使用纯新闻理解模式。",
                confidence="low",
            )

        try:
            related_posts = await self.reddit_client.search_posts(query)
            if not related_posts:
                return RedditLearningResult(
                    retrieval_status="degraded",
                    query=query,
                    message="未检索到相关 Reddit 讨论，已降级继续生成评论。",
                    confidence="low",
                )

            reference_comments: list[ReferenceComment] = []
            for post in related_posts:
                raw_comments = await self.reddit_client.fetch_comments(post.url)
                reference_comments.extend(
                    self._rank_comments(raw_comments, post, analysis.keywords)
                )
            reference_comments = sorted(
                reference_comments,
                key=lambda item: item.score,
                reverse=True,
            )[:max_reference_comments]

            pattern_payload = await self.provider.summarize_patterns(
                article,
                analysis,
                reference_comments,
            )
            message = (
                f"已检索 {len(related_posts)} 个 Reddit 帖子，提炼 {len(reference_comments)} 条参考评论。"
                if reference_comments
                else "找到相关帖子，但高互动评论不足，已降低参考可信度。"
            )
            return RedditLearningResult(
                retrieval_status="ok" if reference_comments else "degraded",
                query=query,
                message=message,
                related_posts=related_posts,
                reference_comments=reference_comments,
                pattern_summary=pattern_payload.pattern_summary,
                confidence=(
                    pattern_payload.confidence
                    if reference_comments
                    else "low"
                ),
            )
        except Exception as exc:
            return RedditLearningResult(
                retrieval_status="degraded",
                query=query,
                message=f"Reddit 检索失败，已降级继续生成评论：{exc}",
                confidence="low",
            )

    def _build_query(self, article: NormalizedArticle, analysis: PostAnalysis) -> str:
        seeds = [article.title, *analysis.keywords[:3]]
        return " ".join(seed for seed in seeds if seed).strip()

    def _rank_comments(
        self,
        raw_comments: list[dict[str, Any]],
        post: RedditPost,
        keywords: list[str],
    ) -> list[ReferenceComment]:
        ranked: list[ReferenceComment] = []
        for child in raw_comments:
            if child.get("kind") != "t1":
                continue
            data = child.get("data", {})
            text = (data.get("body") or "").strip()
            if len(text) < 25:
                continue
            ups = int(data.get("ups") or 0)
            ranked.append(
                ReferenceComment(
                    text=text,
                    ups=ups,
                    score=score_reference_comment(text, ups, keywords),
                    subreddit=post.subreddit,
                    source_url=post.url,
                    pattern_tags=self._detect_pattern_tags(text),
                )
            )
        return ranked

    def _detect_pattern_tags(self, text: str) -> list[str]:
        lowered = text.lower()
        tags: list[str] = []
        if "?" in text:
            tags.append("追问式反转")
        if any(word in lowered for word in ["actually", "real", "really", "truth"]):
            tags.append("反直觉开场")
        if any(word in lowered for word in ["lol", "lmao", "joke", "funny", "meme"]):
            tags.append("玩笑梗")
        if len(text) <= 90:
            tags.append("短句一击")
        if not tags:
            tags.append("一句话点题")
        return list(dict.fromkeys(tags))


class FixtureRedditClient(RedditClient):
    def __init__(self, settings: Settings, fixtures: dict[str, Any]) -> None:
        super().__init__(settings)
        self.fixtures = fixtures

    async def search_posts(self, query: str) -> list[RedditPost]:
        return [RedditPost.model_validate(item) for item in self.fixtures.get("posts", [])]

    async def fetch_comments(self, post_url: str) -> list[dict[str, Any]]:
        comments_map = self.fixtures.get("comments", {})
        return comments_map.get(post_url, [])
