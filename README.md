# News Comment Agent

一个基于 **Python 3 + FastAPI** 的新闻评论 Agent：输入新闻 URL 或原始新闻内容，自动完成 **新闻理解 → Reddit 高互动评论学习 → 原创“神评论”生成 → mock 回复执行** 的完整链路。

## 功能概览

- **看懂帖子**：支持标题、摘要、正文、图片列表输入；可抓取新闻 URL，也可直接传入原始内容。
- **学习“神评论”**：检索 Reddit 相关讨论，抽取高互动评论，提炼高频表达套路。
- **自己写“神评论”**：生成不少于 3 条不同风格的原创评论，附带生成理由与可选配图创意。
- **实现回复**：提供 `dry_run` / `mock` 回复接口，便于演示评论发布流程。
- **完整交付**：仓库自带示例输入、示例输出、系统设计说明和测试。

## 项目结构

```text
app/
  core/          配置与统一错误
  models/        Pydantic 数据模型
  services/      抓取、分析、Reddit 学习、评论生成、发布、流水线
examples/        示例输入与输出
scripts/         生成示例结果脚本
tests/           基础测试
```

## 快速开始

### 1) 安装依赖

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
cp .env.example .env  # 可选：填写真实模型配置
```

### 2) 启动服务

```bash
uvicorn app.main:app --reload
```

访问：`http://127.0.0.1:8000/docs`

### 3) 生成评论

```bash
curl -X POST http://127.0.0.1:8000/api/v1/comments/generate \
  -H 'Content-Type: application/json' \
  -d @examples/article_input.json
```

### 4) 执行 mock 回复

```bash
curl -X POST http://127.0.0.1:8000/api/v1/comments/reply \
  -H 'Content-Type: application/json' \
  -d '{
    "target_url": "https://example.com/posts/42",
    "comment_text": "市场最兴奋的不是投资额，而是默认投资能换到政策VIP通道。",
    "mode": "mock"
  }'
```

## API 设计

### `POST /api/v1/comments/generate`

请求体支持两种方式：

1. 传新闻 URL：
```json
{
  "article_url": "https://news.example.com/post/1"
}
```

2. 直接传原始内容：
```json
{
  "article": {
    "title": "...",
    "summary": "...",
    "body": "...",
    "images": [{"url": "https://...", "alt_text": "..."}]
  }
}
```

响应包含：
- `article`：归一化后的新闻内容
- `analysis`：摘要、笑点、槽点、核心观点、争议点、图片观察
- `reddit`：相关帖子、参考评论、套路总结、可信度
- `comments`：多风格原创评论
- `step_status`：每一步的执行状态（成功/降级/跳过）

### `POST /api/v1/comments/reply`

支持两种模式：
- `dry_run`：只返回将发送的评论预览
- `mock`：把评论写入 `data/mock_replies.jsonl`，模拟一次成功发布

## 系统设计思路

### 整体架构

服务采用五段式流水线：

1. **抓取/归一化**：把 URL 页面或原始文本统一成 `NormalizedArticle`
2. **新闻理解**：调用 LLM/视觉 Provider，输出结构化新闻理解结果
3. **Reddit 学习**：检索 Reddit 相关帖子、抓取评论、按互动和相关性排序
4. **评论生成**：结合新闻理解与参考套路，生成多条原创评论
5. **回复执行**：通过发布适配器执行 `dry_run` 或 `mock` 发布

### 关键决策

- **Provider 抽象**：统一封装真实 LLM 与本地 Mock，保证无 API Key 时也能演示。
- **Reddit 优雅降级**：实时检索失败时不会中断生成流程，而是返回 `degraded` 状态并继续生成。
- **步骤状态可观测**：接口不只返回最终评论，还返回每一步状态，便于调试和文档展示。
- **回复适配器化**：默认不做真实平台发帖，而是提供稳定接口与 mock 实现，方便后续扩展。

## AI 使用方式

### 使用场景

1. **新闻理解**：从标题、正文和图片观察中提取摘要、笑点、槽点、核心观点、潜在争议点。
2. **Reddit 模式总结**：从高互动评论中总结哪些表达方式更容易激发互动。
3. **评论生成**：输出多风格原创评论，包含玩笑、总结、引战、提问等方向。

### Prompt 设计

如果配置了 OpenAI 兼容接口：
- **新闻理解 Prompt**：要求模型以 JSON 输出 `summary / humor_points / gripe_points / core_points / controversies / keywords`
- **套路总结 Prompt**：要求模型从参考评论中总结高频互动模式与可信度
- **评论生成 Prompt**：要求模型根据新闻理解和参考套路，生成不同风格、不能直接抄袭参考评论的原创内容

如果未配置模型密钥：
- 系统自动回退到 `MockLLMProvider`
- 通过启发式模板生成结构化分析和评论，保证演示链路可跑通

### 错误处理

- **文章抓取失败**：返回 `article_fetch_failed`，并提示直接使用原始内容输入
- **图片分析失败**：保留文本分析，图片部分标记为 `fallback`
- **Reddit 检索失败**：返回 `retrieval_status=degraded`，继续生成评论
- **模型调用失败**：真实 Provider 调用失败时自动回退到 Mock Provider
- **参数缺失**：统一返回 `validation_error`

## 核心流程说明

```text
输入新闻(URL/原文)
  -> ArticleFetcher 归一化
  -> PostUnderstandingService 输出结构化理解
  -> RedditLearningService 抓取 + 排序 + 套路总结
  -> CommentGenerationService 生成多风格评论并去重
  -> PublisherService dry_run/mock 回复
```

## 示例输出

- 输入示例：`examples/article_input.json`
- 输出示例：`examples/generated_comment_example.json`

示例基于题目中给出的 Apple/关税新闻主题构造，覆盖：
- 结构化新闻理解
- Reddit 参考评论与套路总结
- 多风格“神评论”结果

## 可选环境变量

```bash
OPENAI_API_KEY=
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_TEXT_MODEL=gpt-4.1-mini
OPENAI_VISION_MODEL=gpt-4.1-mini
REDDIT_USER_AGENT=news-comment-agent/0.1
```

> 未设置 `OPENAI_API_KEY` 时，系统默认使用内置 Mock Provider。

## 运行测试

```bash
pytest
```
