# LLM Gateway

多厂商 LLM API 聚合网关，支持 **API 密钥管理、多租户、速率限制、配额控制和管理后台** — 开箱即用的团队级 API 中转站。

## 功能特性

- **多厂商聚合** — OpenAI、Anthropic、Google Gemini、DeepSeek、Groq、OpenRouter、Together、Mistral、Ollama
- **OpenAI 兼容 API** — 直接替换 `api.openai.com`，客户端零改动
- **协议适配** — OpenAI、Anthropic Messages、Gemini API 之间自动格式转换
- **API 密钥认证** — 网关签发密钥，SHA-256 哈希存储
- **多租户** — 用户、角色（管理员/普通用户）、每用户独立密钥
- **模型权限** — 每个密钥可配置模型白名单
- **速率限制** — 每密钥滑动窗口 RPM 限制
- **配额管理** — 每密钥 Token 配额，自动扣减与重置
- **负载均衡** — 优先级 + 加权随机路由，自动故障转移
- **SSE 流式传输** — 逐块代理实时响应
- **自动模型刷新** — 定期从上游 API 拉取模型列表
- **用量日志** — 基于 SQLite 的请求日志，记录 request_id、Provider、Token 和延迟
- **管理后台** — 单页应用，含统计面板、用户/密钥管理、用量图表
- **42 个单元测试** — 覆盖适配器、路由、模型获取、请求日志和应用启动

## 快速开始

```bash
# 0. 准备 Python 3.11+
python3.11 --version

# 1. 创建虚拟环境并安装
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e .

# 2. 设置上游 API 密钥（按需设置，至少一个真实 key 才能转发请求）
cp .env.example .env
# 编辑 .env 后加载到当前 shell
set -a
source .env
set +a

# 3. 启动
python -m uvicorn src.main:app --reload
```

未设置的上游密钥会被视为空渠道，服务仍可启动；对应渠道不会参与请求路由。

首次启动时，**管理员 API 密钥**会打印在控制台中。请妥善保存 — 仅显示一次。

```
============================================================
  首次启动 — 管理员 API 密钥已创建
  Key: gw-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
  请妥善保管此密钥 — 之后不再显示！
============================================================
```

打开 `http://localhost:8000` 进入管理后台。

## 使用方式

### 作为 OpenAI 兼容接口

```bash
# 查看模型列表
curl http://localhost:8000/v1/models

# 对话补全（流式）
curl http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer $GATEWAY_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gpt-4o",
    "messages": [{"role": "user", "content": "你好！"}],
    "stream": true
  }'
```

### 管理 API

```bash
ADMIN_KEY="gw-xxx"

# 创建用户
curl -X POST http://localhost:8000/admin/users \
  -H "Authorization: Bearer $ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"username": "alice"}'

# 创建 API 密钥（仅限 gpt-4o，10 RPM，10万 Token 配额）
curl -X POST http://localhost:8000/admin/keys \
  -H "Authorization: Bearer $ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "user_id": 2,
    "name": "alice-key",
    "model_allowlist": ["gpt-4o"],
    "rate_limit_rpm": 10,
    "quota_limit": 100000
  }'

# 查看密钥 / 用量 / 禁用密钥
curl http://localhost:8000/admin/keys -H "Authorization: Bearer $ADMIN_KEY"
curl http://localhost:8000/admin/usage -H "Authorization: Bearer $ADMIN_KEY"
curl -X PATCH http://localhost:8000/admin/keys/2 \
  -H "Authorization: Bearer $ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"is_active": false}'
```

## 配置说明

编辑 `config.yaml` 添加厂商和渠道：

```yaml
providers:
  - name: openai
    base_url: https://api.openai.com/v1
    channels:
      - key: ${OPENAI_API_KEY}
        weight: 10
        priority: 1
        models: [gpt-4o, gpt-4o-mini]

  # OpenAI 兼容厂商 — 只需添加配置即可，无需写代码：
  - name: groq
    base_url: https://api.groq.com/openai/v1
    channels:
      - key: ${GROQ_API_KEY}
        weight: 10
        models: [llama-4-maverick]

routing:
  retry_count: 3           # 故障转移重试次数
  cooldown_seconds: 30     # 渠道故障后冷却时间
  auto_fetch_models: true  # 自动从上游拉取模型列表
  model_refresh_interval: 3600
```

## 架构设计

```
客户端 (OpenAI SDK / HTTP)
       │
       ▼
┌──────────────────┐
│  认证中间件        │  API 密钥校验，速率限制
└──────┬───────────┘
       ▼
┌──────────────────┐
│  路由引擎          │  优先级 + 加权随机 + 故障转移
└──────┬───────────┘
       ▼
┌──────────────────┐
│  协议适配器        │  OpenAI ↔ Anthropic ↔ Gemini
└──────┬───────────┘
       ▼
┌──────────────────┐
│  上游 LLM API     │  OpenAI / Anthropic / Gemini / DeepSeek / ...
└──────────────────┘
```

## 项目结构

```
llm-gateway/
├── .env.example             # 环境变量示例
├── .github/workflows/ci.yml # GitHub Actions 测试流水线
├── config.yaml              # 厂商、渠道、路由规则配置
├── pyproject.toml           # 项目依赖
├── src/
│   ├── main.py              # FastAPI 应用、路由、中间件
│   ├── auth.py              # API 密钥认证中间件
│   ├── admin.py             # 管理后台 CRUD API (/admin/*)
│   ├── rate_limiter.py      # 滑动窗口速率限制器
│   ├── proxy.py             # 上游请求代理（流式 + 非流式）
│   ├── channel_manager.py   # 渠道健康追踪与冷却
│   ├── routing_engine.py    # 优先级 + 加权随机路由
│   ├── model_fetcher.py     # 后台模型列表刷新
│   ├── config.py            # YAML 配置加载与校验
│   ├── models.py            # OpenAI 兼容 Pydantic 模型
│   ├── store.py             # SQLite：用户、密钥、配额、请求日志
│   ├── adapters/
│   │   ├── base.py          # 抽象适配器接口
│   │   ├── openai_adapter.py
│   │   ├── anthropic_adapter.py
│   │   └── gemini_adapter.py
│   └── templates/
│       └── admin.html       # 管理后台 SPA
└── tests/                   # 42 个单元测试
```

## 添加新厂商

1. 如果是 **OpenAI 兼容接口**（Groq、Together、Mistral、Ollama、OpenRouter、DeepSeek 等）：只需在 `config.yaml` 中添加配置即可，无需写代码。

2. 如果是 **自定义 API 格式**：在 `src/adapters/` 中创建适配器，实现 `translate_request`、`translate_response`、`translate_stream_chunk`、`prepare_request`、`parse_stream_line` 方法。在 `src/adapters/__init__.py` 中注册即可。

## 开源协议

MIT
