from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "News Comment Agent"
    environment: str = "development"
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_text_model: str = "gpt-4.1-mini"
    openai_vision_model: str | None = None
    request_timeout_seconds: int = 20
    reddit_base_url: str = "https://www.reddit.com"
    reddit_user_agent: str = "news-comment-agent/0.1"
    max_article_paragraphs: int = 12
    max_images: int = 5
    max_related_posts: int = 3
    max_comments_per_post: int = 8
    mock_reply_log_path: str = "data/mock_replies.jsonl"
    default_styles: list[str] = Field(
        default_factory=lambda: ["contrarian", "summary", "joke", "question"]
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
