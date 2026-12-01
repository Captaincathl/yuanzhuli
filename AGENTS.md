# 猿助力 · 求职助手

面向程序员的 AI 求职教练：建立简历与岗位档案，进行针对性多轮模拟面试，产出可执行的复盘报告。

- **需求事实源：** `docs/PRD-猿助力.md`（改需求先改它，再改代码）
- **前端：** `frontend/` — Vue 3 + Vite + TypeScript + Element Plus
- **后端：** `backend/` — FastAPI + SQLAlchemy + SQLite
- **跑起来：**

```bash
# 后端 (http://127.0.0.1:8000)
cd backend
uv venv && uv pip install -e ".[dev]"
uvicorn app.main:app --reload --workers 1

# 前端 (http://127.0.0.1:5173)
cd frontend
npm install
npm run dev
```

## 铁律（改代码前先看）

1. **uvicorn 只能单 worker。** SQLite（WAL）与 APScheduler 都依赖单进程；生产用 `--workers 1`。
2. **所有大模型调用必须走 `backend/app/services/llm.py` 的单一出口。** 业务代码禁止直连 SDK——脱敏的兜底点只有这一处。
3. **敏感字段落库前必须加密。** 统一用 `backend/app/security/crypto.py`（AES-256-GCM），主密钥仅来自环境变量。
4. **建档上限写常量。** 简历 ≤ 3、岗位 ≤ 10，定义在 `app/config.py`，禁止散落魔法数字。

## Agent skills

### Issue tracker

本地 Markdown：issue 写在 `.scratch/<feature-slug>/` 下，一 feature 一目录。见 `docs/agents/issue-tracker.md`。

### Triage labels

默认五个角色标签：`needs-triage` / `needs-info` / `ready-for-agent` / `ready-for-human` / `wontfix`。见 `docs/agents/triage-labels.md`。

### Domain docs

Single-context：根目录 `GLOSSARY.md` + `docs/adr/`。见 `docs/agents/domain.md`。
