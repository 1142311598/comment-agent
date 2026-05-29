from __future__ import annotations

import json
import math
import re
from collections import Counter
from typing import Protocol, TypeVar
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel

from app.core.config import Settings
from app.models.domain import (
    GeneratedComment,
    ImageInput,
    ImageObservation,
    NormalizedArticle,
    PostAnalysis,
    ReferenceComment,
    RedditLearningResult,
)

T = TypeVar("T", bound=BaseModel)
STOPWORDS = {
    "the",
    "and",
    "that",
    "with",
    "from",
    "this",
    "have",
    "into",
    "their",
    "will",
    "about",
    "after",
    "could",
    "would",
    "there",
    "they",
    "while",
    "where",
    "which",
    "what",
    "when",
    "been",
    "more",
    "than",
    "just",
    "also",
    "such",
    "market",
    "apple",
    "news",
    "article",
    "comment",
    "us",
}


class AnalysisPayload(BaseModel):
    summary: str
    humor_points: list[str]
    gripe_points: list[str]
    core_points: list[str]
    controversies: list[str]
    keywords: list[str]


class PatternPayload(BaseModel):
    pattern_summary: list[str]
    confidence: str


class CommentPayload(BaseModel):
    comments: list[GeneratedComment]


class LLMProvider(Protocol):
    supports_vision: bool

    async def describe_images(self, images: list[ImageInput]) -> list[ImageObservation]: ...

    async def analyze_post(
        self,
        article: NormalizedArticle,
        image_observations: list[ImageObservation],
    ) -> PostAnalysis: ...

    async def summarize_patterns(
        self,
        article: NormalizedArticle,
        analysis: PostAnalysis,
        reference_comments: list[ReferenceComment],
    ) -> PatternPayload: ...

    async def generate_comments(
        self,
        article: NormalizedArticle,
        analysis: PostAnalysis,
        reddit_result: RedditLearningResult,
        styles: list[str],
        max_candidates: int,
    ) -> list[GeneratedComment]: ...


class MockLLMProvider:
    supports_vision = False

    async def describe_images(self, images: list[ImageInput]) -> list[ImageObservation]:
        observations: list[ImageObservation] = []
        for image in images:
            label = image.alt_text or image.caption or _filename_hint(image.url) or "新闻配图"
            observations.append(
                ImageObservation(
                    image_url=image.url,
                    observation=f"图片可能展示：{label}",
                    analysis_mode="fallback",
                    reason="未配置视觉模型，使用图片元数据降级分析",
                )
            )
        return observations

    async def analyze_post(
        self,
        article: NormalizedArticle,
        image_observations: list[ImageObservation],
    ) -> PostAnalysis:
        sentences = _split_sentences(". ".join([article.title, article.summary, article.body]))
        summary = " ".join(sentences[:2]) if sentences else article.title
        keywords = _extract_keywords(article.title + " " + article.body)
        core_points = _pick_distinct(
            [article.title, article.summary, *sentences],
            limit=3,
        )
        humor_seed = keywords[0] if keywords else "新闻"
        tension_seed = keywords[1] if len(keywords) > 1 else humor_seed
        humor_points = _pick_distinct(
            [
                f"“{humor_seed}”与“{tension_seed}”并列出现，自带戏剧反差。",
                "资本动作和政策预期同时推动情绪，容易形成调侃空间。",
            ],
            limit=2,
        )
        gripe_points = _pick_distinct(
            [
                "市场可能把投资承诺过度解读为确定性的政策红利。",
                "新闻叙事强调利好，但落地节奏和成本回收仍存在不确定性。",
            ],
            limit=2,
        )
        controversies = _pick_distinct(
            [
                f"是否形成对大公司的政策倾斜（关键词：{humor_seed}）。",
                "投资承诺与实际本土制造落地之间是否存在叙事落差。",
                "关税豁免逻辑是否会扭曲市场竞争。",
            ],
            limit=3,
        )
        return PostAnalysis(
            summary=summary,
            humor_points=humor_points,
            gripe_points=gripe_points,
            core_points=core_points,
            controversies=controversies,
            keywords=keywords,
            image_observations=image_observations,
            analysis_mode="mock-fallback" if image_observations else "mock",
        )

    async def summarize_patterns(
        self,
        article: NormalizedArticle,
        analysis: PostAnalysis,
        reference_comments: list[ReferenceComment],
    ) -> PatternPayload:
        tags = [tag for comment in reference_comments for tag in comment.pattern_tags]
        counts = Counter(tags)
        if counts:
            pattern_summary = [f"高互动评论常使用“{tag}”套路" for tag, _ in counts.most_common(3)]
            confidence = "high" if len(reference_comments) >= 3 else "medium"
        else:
            pattern_summary = [
                "优先用一句话把利益逻辑翻译成人话。",
                "把政策、资本和普通用户感受放到同一句里，容易激发互动。",
                "适度保留反问或反差，更容易引出二次评论。",
            ]
            confidence = "low"
        return PatternPayload(pattern_summary=pattern_summary, confidence=confidence)

    async def generate_comments(
        self,
        article: NormalizedArticle,
        analysis: PostAnalysis,
        reddit_result: RedditLearningResult,
        styles: list[str],
        max_candidates: int,
    ) -> list[GeneratedComment]:
        core = analysis.core_points[0] if analysis.core_points else article.summary
        controversy = analysis.controversies[0] if analysis.controversies else article.title
        pattern = reddit_result.pattern_summary[0] if reddit_result.pattern_summary else "一句话点破利益关系"
        templates = {
            "contrarian": (
                f"市场最兴奋的未必是投资额本身，而是大家都在默认“投得够多，就能拿到政策 VIP 通道”。",
                f"抓住争议点：{controversy}",
            ),
            "summary": (
                f"一句话总结：{core}，资本开支在这条新闻里不仅是成本，更像是换取确定性的入场券。",
                f"借鉴了{pattern}的表达方式，先总结再下判断。",
            ),
            "joke": (
                f"以前拼供应链效率，现在拼谁先把“关税豁免申请书”写成百亿预算。",
                "把政策语言翻译成日常吐槽，制造反差笑点。",
            ),
            "question": (
                f"如果大公司靠巨额投资就能获得豁免，那小公司参与的到底是自由市场，还是门槛越来越高的会员制？",
                "用追问把争议抛给评论区。",
            ),
        }
        comments: list[GeneratedComment] = []
        for style in styles[:max_candidates]:
            text, rationale = templates.get(
                style,
                (
                    f"{core}——这条新闻最值得评论的不是表面的利好，而是谁真正拿到了确定性。",
                    "基于新闻主旨生成泛化评论。",
                ),
            )
            comments.append(
                GeneratedComment(
                    style=style,
                    text=text,
                    rationale=rationale,
                    image_idea=f"配图创意：用讽刺插画表现“{controversy}”。",
                    derived_from=[*analysis.keywords[:2], *reddit_result.pattern_summary[:1]],
                )
            )
        return comments


class OpenAICompatibleProvider:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.supports_vision = bool(settings.openai_vision_model or settings.openai_text_model)

    async def describe_images(self, images: list[ImageInput]) -> list[ImageObservation]:
        if not images:
            return []
        prompt = {
            "task": "Describe each image in 1 short sentence for news-comment generation.",
            "images": [image.model_dump() for image in images],
        }
        payload = await self._chat_json(
            system_prompt=(
                "You analyze news images for downstream comment writing. "
                "Return concise JSON with observations per image."
            ),
            user_payload=prompt,
            response_model=ImageObservationBatch,
            model=self.settings.openai_vision_model or self.settings.openai_text_model,
            image_urls=[image.url for image in images],
        )
        return payload.observations

    async def analyze_post(
        self,
        article: NormalizedArticle,
        image_observations: list[ImageObservation],
    ) -> PostAnalysis:
        payload = await self._chat_json(
            system_prompt=(
                "You are a sharp social commentator. Analyze the news and return JSON only."
            ),
            user_payload={
                "title": article.title,
                "summary": article.summary,
                "body": article.body,
                "image_observations": [obs.model_dump() for obs in image_observations],
            },
            response_model=AnalysisPayload,
            model=self.settings.openai_text_model,
        )
        return PostAnalysis(
            **payload.model_dump(),
            image_observations=image_observations,
            analysis_mode="vision" if image_observations else "text",
        )

    async def summarize_patterns(
        self,
        article: NormalizedArticle,
        analysis: PostAnalysis,
        reference_comments: list[ReferenceComment],
    ) -> PatternPayload:
        payload = await self._chat_json(
            system_prompt=(
                "Summarize how high-engagement Reddit comments work. Return JSON only."
            ),
            user_payload={
                "article_title": article.title,
                "analysis": analysis.model_dump(),
                "reference_comments": [comment.model_dump() for comment in reference_comments],
            },
            response_model=PatternPayload,
            model=self.settings.openai_text_model,
        )
        return payload

    async def generate_comments(
        self,
        article: NormalizedArticle,
        analysis: PostAnalysis,
        reddit_result: RedditLearningResult,
        styles: list[str],
        max_candidates: int,
    ) -> list[GeneratedComment]:
        payload = await self._chat_json(
            system_prompt=(
                "Write original social comments in different styles. Return JSON only. "
                "Each comment must be concise, punchy, and not a copy of the references."
            ),
            user_payload={
                "article_title": article.title,
                "analysis": analysis.model_dump(),
                "reddit_result": reddit_result.model_dump(),
                "styles": styles[:max_candidates],
                "max_candidates": max_candidates,
            },
            response_model=CommentPayload,
            model=self.settings.openai_text_model,
        )
        return payload.comments

    async def _chat_json(
        self,
        *,
        system_prompt: str,
        user_payload: dict,
        response_model: type[T],
        model: str,
        image_urls: list[str] | None = None,
    ) -> T:
        if not self.settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY 未配置")

        content: list[dict] = [{"type": "text", "text": json.dumps(user_payload, ensure_ascii=False)}]
        for image_url in image_urls or []:
            content.append({"type": "image_url", "image_url": {"url": image_url}})

        request_payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": content if image_urls else json.dumps(user_payload, ensure_ascii=False)},
            ],
            "temperature": 0.4,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self.settings.openai_api_key}",
            "Content-Type": "application/json",
        }
        url = self.settings.openai_base_url.rstrip("/") + "/chat/completions"
        async with httpx.AsyncClient(timeout=self.settings.request_timeout_seconds) as client:
            response = await client.post(url, headers=headers, json=request_payload)
            response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        if isinstance(content, list):
            text = "".join(chunk.get("text", "") for chunk in content if isinstance(chunk, dict))
        else:
            text = content
        return response_model.model_validate(json.loads(text))


class FallbackLLMProvider:
    def __init__(self, primary: LLMProvider, fallback: LLMProvider) -> None:
        self.primary = primary
        self.fallback = fallback
        self.supports_vision = primary.supports_vision or fallback.supports_vision

    async def describe_images(self, images: list[ImageInput]) -> list[ImageObservation]:
        try:
            return await self.primary.describe_images(images)
        except Exception:
            return await self.fallback.describe_images(images)

    async def analyze_post(
        self,
        article: NormalizedArticle,
        image_observations: list[ImageObservation],
    ) -> PostAnalysis:
        try:
            return await self.primary.analyze_post(article, image_observations)
        except Exception:
            return await self.fallback.analyze_post(article, image_observations)

    async def summarize_patterns(
        self,
        article: NormalizedArticle,
        analysis: PostAnalysis,
        reference_comments: list[ReferenceComment],
    ) -> PatternPayload:
        try:
            return await self.primary.summarize_patterns(article, analysis, reference_comments)
        except Exception:
            return await self.fallback.summarize_patterns(article, analysis, reference_comments)

    async def generate_comments(
        self,
        article: NormalizedArticle,
        analysis: PostAnalysis,
        reddit_result: RedditLearningResult,
        styles: list[str],
        max_candidates: int,
    ) -> list[GeneratedComment]:
        try:
            return await self.primary.generate_comments(
                article,
                analysis,
                reddit_result,
                styles,
                max_candidates,
            )
        except Exception:
            return await self.fallback.generate_comments(
                article,
                analysis,
                reddit_result,
                styles,
                max_candidates,
            )


class ImageObservationBatch(BaseModel):
    observations: list[ImageObservation]


def build_provider(settings: Settings) -> LLMProvider:
    mock = MockLLMProvider()
    if settings.openai_api_key:
        return FallbackLLMProvider(OpenAICompatibleProvider(settings), mock)
    return mock


def _split_sentences(text: str) -> list[str]:
    normalized = text.replace("U.S.", "US").replace("U.K.", "UK")
    return [segment.strip() for segment in re.split(r"(?<=[.!?。！？])\s+", normalized) if segment.strip()]


def _tokenize(text: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", text.lower())
    return [word for word in words if word not in STOPWORDS]


def _extract_keywords(text: str, limit: int = 6) -> list[str]:
    counter = Counter(_tokenize(text))
    return [word for word, _ in counter.most_common(limit)]


def _pick_distinct(items: list[str], limit: int) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for item in items:
        value = item.strip()
        key = value.lower()
        if not value or key in seen:
            continue
        seen.add(key)
        output.append(value)
        if len(output) >= limit:
            break
    return output


def _filename_hint(url: str) -> str:
    path = urlparse(url).path.rsplit("/", maxsplit=1)[-1]
    hint = re.sub(r"[-_]+", " ", path.split(".")[0]).strip()
    return hint[:60]


def score_reference_comment(text: str, ups: int, keywords: list[str]) -> float:
    overlap = len({token for token in _tokenize(text)} & set(keywords))
    return round(math.log1p(max(ups, 0) + 1) + overlap * 0.6 + min(len(text), 220) / 220, 3)
