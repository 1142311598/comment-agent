from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator


class ImageInput(BaseModel):
    url: str
    alt_text: str | None = None
    caption: str | None = None


class RawArticleInput(BaseModel):
    title: str | None = None
    summary: str | None = None
    body: str | None = None
    images: list[ImageInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_text(self) -> "RawArticleInput":
        if not (self.title or self.body):
            raise ValueError("article.title 或 article.body 至少需要提供一个")
        return self


class NormalizedArticle(BaseModel):
    title: str
    summary: str
    body: str
    source_url: str | None = None
    images: list[ImageInput] = Field(default_factory=list)
    extracted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ImageObservation(BaseModel):
    image_url: str
    observation: str
    analysis_mode: Literal["vision", "fallback"]
    reason: str | None = None


class PostAnalysis(BaseModel):
    summary: str
    humor_points: list[str] = Field(default_factory=list)
    gripe_points: list[str] = Field(default_factory=list)
    core_points: list[str] = Field(default_factory=list)
    controversies: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    image_observations: list[ImageObservation] = Field(default_factory=list)
    analysis_mode: str = "mock"


class RedditPost(BaseModel):
    title: str
    url: str
    subreddit: str
    score: int = 0
    num_comments: int = 0


class ReferenceComment(BaseModel):
    text: str
    ups: int = 0
    score: float = 0.0
    subreddit: str = ""
    source_url: str = ""
    pattern_tags: list[str] = Field(default_factory=list)


class RedditLearningResult(BaseModel):
    retrieval_status: Literal["ok", "degraded", "skipped"]
    query: str
    message: str
    related_posts: list[RedditPost] = Field(default_factory=list)
    reference_comments: list[ReferenceComment] = Field(default_factory=list)
    pattern_summary: list[str] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"] = "low"


class GeneratedComment(BaseModel):
    style: str
    text: str
    rationale: str
    image_idea: str | None = None
    derived_from: list[str] = Field(default_factory=list)


class StepStatus(BaseModel):
    name: str
    status: Literal["ok", "degraded", "error", "skipped"]
    message: str


class PublishResult(BaseModel):
    mode: Literal["dry_run", "mock"]
    target_url: str
    comment_text: str
    status: Literal["preview", "published"]
    publish_id: str = Field(default_factory=lambda: uuid4().hex)
    record_path: str | None = None


class GenerateCommentsRequest(BaseModel):
    article_url: str | None = None
    article: RawArticleInput | None = None
    styles: list[str] | None = None
    max_reference_comments: int = Field(default=5, ge=1, le=10)
    max_candidates: int = Field(default=4, ge=3, le=6)
    enable_reddit_search: bool = True

    @model_validator(mode="after")
    def validate_input(self) -> "GenerateCommentsRequest":
        if not (self.article_url or self.article):
            raise ValueError("article_url 或 article 至少需要提供一个")
        return self


class GenerateCommentsResponse(BaseModel):
    request_id: str = Field(default_factory=lambda: uuid4().hex)
    article: NormalizedArticle
    analysis: PostAnalysis
    reddit: RedditLearningResult
    comments: list[GeneratedComment]
    step_status: list[StepStatus] = Field(default_factory=list)


class ReplyRequest(BaseModel):
    target_url: str
    comment_text: str = Field(min_length=1)
    mode: Literal["dry_run", "mock"] = "dry_run"


class ReplyResponse(BaseModel):
    result: PublishResult


class ErrorEnvelope(BaseModel):
    error: dict
