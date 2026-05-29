from __future__ import annotations

from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from app.core.config import Settings
from app.core.errors import ServiceError
from app.models.domain import ImageInput, NormalizedArticle, RawArticleInput


class ArticleFetcher:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def normalize(
        self,
        article_url: str | None,
        article: RawArticleInput | None,
    ) -> NormalizedArticle:
        if article is not None:
            return self._normalize_from_raw(article, article_url)
        if article_url is None:
            raise ServiceError(
                "missing_article_input",
                "缺少新闻 URL 或原始新闻内容",
                status_code=422,
            )
        return await self._normalize_from_url(article_url)

    def _normalize_from_raw(
        self,
        article: RawArticleInput,
        article_url: str | None,
    ) -> NormalizedArticle:
        title = (article.title or "未命名新闻").strip()
        summary = (article.summary or title).strip()
        body = (article.body or article.summary or title).strip()
        return NormalizedArticle(
            title=title,
            summary=summary,
            body=body,
            source_url=article_url,
            images=article.images,
        )

    async def _normalize_from_url(self, article_url: str) -> NormalizedArticle:
        headers = {
            "User-Agent": "Mozilla/5.0 (compatible; NewsCommentAgent/0.1)",
            "Accept-Language": "en-US,en;q=0.9",
        }
        try:
            async with httpx.AsyncClient(timeout=self.settings.request_timeout_seconds) as client:
                response = await client.get(article_url, headers=headers, follow_redirects=True)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ServiceError(
                "article_fetch_failed",
                f"抓取新闻失败: {exc}",
                status_code=502,
                details={"url": article_url},
            ) from exc

        soup = BeautifulSoup(response.text, "html.parser")
        title = self._extract_title(soup) or "未命名新闻"
        summary = self._extract_summary(soup) or title
        body = self._extract_body(soup) or summary
        images = self._extract_images(soup, article_url)

        return NormalizedArticle(
            title=title,
            summary=summary,
            body=body,
            source_url=str(response.url),
            images=images,
        )

    @staticmethod
    def _extract_title(soup: BeautifulSoup) -> str | None:
        if meta := soup.find("meta", property="og:title"):
            return meta.get("content")
        if title := soup.find("title"):
            return title.get_text(" ", strip=True)
        if h1 := soup.find("h1"):
            return h1.get_text(" ", strip=True)
        return None

    @staticmethod
    def _extract_summary(soup: BeautifulSoup) -> str | None:
        selectors = [
            {"name": "meta", "attrs": {"property": "og:description"}},
            {"name": "meta", "attrs": {"name": "description"}},
        ]
        for selector in selectors:
            tag = soup.find(selector["name"], selector["attrs"])
            if tag and tag.get("content"):
                return tag["content"].strip()
        return None

    def _extract_body(self, soup: BeautifulSoup) -> str | None:
        paragraphs: list[str] = []
        candidate_roots = [soup.find("article"), soup.find("main"), soup.body]
        for root in candidate_roots:
            if root is None:
                continue
            for tag in root.find_all(["p", "li"]):
                text = tag.get_text(" ", strip=True)
                if len(text) >= 40:
                    paragraphs.append(text)
            if paragraphs:
                break
        if not paragraphs:
            return None
        return "\n\n".join(paragraphs[: self.settings.max_article_paragraphs])

    def _extract_images(self, soup: BeautifulSoup, base_url: str) -> list[ImageInput]:
        images: list[ImageInput] = []
        for image_tag in soup.find_all("img"):
            src = image_tag.get("src") or image_tag.get("data-src")
            if not src:
                continue
            url = urljoin(base_url, src)
            if url.startswith("data:"):
                continue
            images.append(
                ImageInput(
                    url=url,
                    alt_text=image_tag.get("alt"),
                    caption=image_tag.get("title"),
                )
            )
            if len(images) >= self.settings.max_images:
                break
        return images
