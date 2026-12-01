# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

## Before exploring, read these

- **`GLOSSARY.md`** at the repo root, or
- **`GLOSSARY-MAP.md`** at the repo root if it exists: it points at one `GLOSSARY.md` per context. Read each one relevant to the topic.
- **`docs/adr/`**: read ADRs that touch the area you're about to work in. In multi-context repos, also check `src/<context>/docs/adr/` for context-scoped decisions.

If any of these files don't exist, **proceed silently**. Don't flag their absence; don't suggest creating them upfront. The `/domain-modeling` skill (reached via `/grill-with-docs` and `/improve-codebase-architecture`) creates them lazily when terms or decisions actually get resolved.

## File structure

This repo is **single-context** (no `GLOSSARY-MAP.md`):

```
/
├── AGENTS.md
├── GLOSSARY.md                 ← 目前不存在，需要时由 /domain-modeling 创建
├── docs/
│   ├── PRD-猿助力.md           ← 需求事实源
│   ├── agents/                 ← 本目录：技能消费的约定
│   └── adr/
│       └── 0001-....md
├── backend/app/                ← 唯一后端上下文（api / models / services / security）
└── frontend/src/               ← 唯一前端上下文（views / stores / api）
```

前后端不各自建词表：`简历`、`岗位`、`面试`、`复盘` 这些概念跨端同名，拆开只会造成术语漂移。

## Use the glossary's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a hypothesis, a test name), use the term as defined in `GLOSSARY.md`. Don't drift to synonyms the glossary explicitly avoids.

If the concept you need isn't in the glossary yet, that's a signal: either you're inventing language the project doesn't use (reconsider) or there's a real gap (note it for `/domain-modeling`).

## Flag ADR conflicts

If your output contradicts an existing ADR, surface it explicitly rather than silently overriding:

> _Contradicts ADR-0007 (event-sourced orders), but worth reopening because…_
