# 猿助力 · 求职助手

面向程序员的 AI 求职教练：把简历和岗位 JD 建成档案，就能反复进行「只考你这份简历和这个岗位」的模拟面试，并在每场之后拿到可执行的复盘结论。

## 现在有什么

- `docs/PRD-猿助力.md` — 产品需求文档（v1.1，需求事实源）
- `docs/agents/` — 工程技能的仓库约定（issue tracker / triage 标签 / 领域文档）
- `backend/` — FastAPI 后端：邮箱验证码登录、JWT + 刷新令牌轮换、简历档案（上限 3 / 软删除 / 默认档案）、Alembic 迁移、健康检查
- `frontend/` — Vue 3 + Vite + Element Plus：登录页、工作台、简历档案页、路由守卫与静默续期
- `.scratch/` — 本地 issue 与 spec（已完成工单见 `issues/01-auth-token.md`、`issues/02-resume-profiles.md` 的勾选与 Comments）

## 快速开始

```bash
# 后端 → http://127.0.0.1:8000/docs
cd backend
uv venv
uv pip install -e ".[dev]"
uvicorn app.main:app --reload --workers 1

# 前端 → http://127.0.0.1:5173
cd frontend
npm install
npm run dev
```

首次启动会自动执行 `alembic upgrade head`（也可手动 `cd backend && alembic upgrade head`），数据库落在 `data/app.db`。把 `backend/.env.example` 复制成 `backend/.env` 再填 `MASTER_KEY` 与模型 API Key。

开发环境不接邮件服务也能登录：`DEBUG=true` 且 `EMAIL_BACKEND=log` 时，验证码会写进服务端日志，同时以 `debug_code` 回显在登录页上（5 分钟有效）。

## 测试

```bash
cd backend
.venv/Scripts/python -m pytest        # Windows
# .venv/bin/python -m pytest          # macOS / Linux
```


## 技术栈

| 层 | 选型 |
| --- | --- |
| 前端 | Vue 3.5 + TypeScript + Vite 6 + Pinia + Vue Router + Element Plus |
| 后端 | Python 3.11+ + FastAPI + SQLAlchemy 2.0 + Alembic |
| 数据库 | SQLite3（WAL 模式，单进程部署） |
| 大模型 | OpenAI 兼容协议，DeepSeek / 通义 / 豆包可切换 |
| 流式 | SSE（`text/event-stream`） |

## 三条不能破的规矩

1. uvicorn 只能单 worker（SQLite + APScheduler）。
2. 所有模型调用走 `app/services/llm.py` 单一出口，出站前必须脱敏。
3. 敏感字段落库前必须加密（`app/security/crypto.py`）。
