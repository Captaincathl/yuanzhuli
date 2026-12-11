# 猿助力 · 领域模型 v1

> 依据：`docs/PRD-猿助力.md`（v1.1）+ ADR-0001/0002 + 第二轮决策（等权三维、12/8 轮、三分法、7 天续答、静默超时、题库 30 道）。
> 本文回答一件事：**系统里有哪些东西、它们怎么关联、哪些规则不许破**。不含接口设计。

## 1. 上下文与聚合边界

单上下文（无 `GLOSSARY-MAP.md`）。九个聚合：

| 聚合 | 根实体 | 说明 |
| --- | --- | --- |
| 用户 | `User` | 账号与身份，横切所有东西 |
| 简历档案 | `ResumeProfile` | 最多 3 份，软删除 |
| 岗位档案 | `JobProfile` | 最多 10 个，软删除 |
| **面试会话** | `InterviewSession` | **最重的聚合**，内含考核点、问答轮、复盘报告 |
| 题库 | `Question` | 人工校对，全局共享，不属于任何用户 |
| 练习记录 | `PracticeRecord` | 刷题的「会 / 不会」 |
| 学习计划 | `StudyPlan` | 按天排布的题单 |
| 额度 | `QuotaDay` | 按天计数，一人一行一天 |
| 调用账本 | `LlmUsageLog` | 成本与排障，只读、可归档 |

**为什么「考核点」不是独立聚合而是会话内的实体**：它没有跨会话的身份，`label` 由这一场的岗位快照生成，`layers_used` 是这一场独有的进度。把它做成顶层资源，会逼着以后去处理「这个考核点属于谁」。

**为什么复盘报告单独一张表**：报告要能重算（换评分版本、修 prompt 后重跑），而会话本身不变。1:1，但生命周期不同。

## 2. 实体关系

```mermaid
erDiagram
    USER ||--o{ RESUME_PROFILE : owns
    USER ||--o{ JOB_PROFILE : owns
    USER ||--o{ INTERVIEW_SESSION : runs
    USER ||--o{ PRACTICE_RECORD : keeps
    USER ||--o| STUDY_PLAN : has
    USER ||--o{ QUOTA_DAY : consumes

    INTERVIEW_SESSION ||--o{ ASSESSMENT_POINT : spans
    INTERVIEW_SESSION ||--o{ TURN : contains
    INTERVIEW_SESSION ||--o| DEBRIEF_REPORT : produces

    ASSESSMENT_POINT ||--o{ TURN : groups
    QUESTION ||--o{ PRACTICE_RECORD : answered_in
    STUDY_PLAN ||--o{ STUDY_PLAN_DAY : schedules
```

注意两条**故意不画**的线：

- `INTERVIEW_SESSION` 与 `RESUME_PROFILE` / `JOB_PROFILE` **没有外键**。会话持有的是快照，不是引用。档案删了，报告照样能看。
- `TURN` 与 `QUESTION` 没有关系。模拟面试的题由模型现场生成，不选题库；题库只服务刷题。这两套东西以后要合并再说。

## 3. 面试会话状态机

```mermaid
stateDiagram-v2
    [*] --> ongoing: 开始（扣 1 次额度）
    ongoing --> ongoing: 提问 → 回答 → 判质 → 追问 / 跳点
    ongoing --> finished: rounds ≥ min_rounds 且（考核点全部取证 或 rounds ≥ budget）
    ongoing --> finished: 静默超时且 rounds ≥ min_rounds（报告标 incomplete）
    ongoing --> abandoned: 静默超时且 rounds < min_rounds 后 7 天未回
    ongoing --> abandoned: 用户主动放弃且 rounds < min_rounds
    finished --> [*]
    abandoned --> [*]
```

三条容易写错、必须写进状态机的规则：

1. **续答不回 `ongoing` 之外的状态**。用户关页面只是「客户端断开」，服务端会话仍是 `ongoing`，续答继续用同一会话、不再扣额度。
2. **静默超时的去向取决于轮数**。≥ `min_rounds` 才收尾出报告（标 `incomplete`）；< `min_rounds` 只是暂停，7 天没回来才 `abandoned`。这一条是上一轮「10 分钟静默就结束」与「不足 8 轮不出报告」两条规则打架的地方，按此裁决。
3. **`abandoned` 不可复活**。想再练就开新会话、重新扣额度——否则会有人靠「放弃-继续」绕过额度。

## 4. 不变量

| 编号 | 不变量 | 落地位置 |
| --- | --- | --- |
| **I1** | 每个用户未删除的简历 ≤ 3、岗位 ≤ 10 | 应用层 + 事务内 `COUNT`，超限返回 409 |
| **I2** | 会话创建后 `resume_snapshot` / `job_snapshot` 只读 | 只写入一次，更新接口不存在 |
| **I3** | 单个考核点 `layers_used ≤ target_layers ≤ 3`，且同一时刻只有一个进行中的追问 | 状态机校验 |
| **I4** | 有分必有证据：`insufficient=0` 时 `score` 与 `evidence` 均非空；`insufficient=1` 时 `score` 必为 NULL | 表级 CHECK |
| **I5** | 维度分 = 该维度所有轮的均值；「表达结构」取 `structure_score` 均值；总分 = 三维等权平均 | 报告生成 |
| **I6** | 只有 `rounds_used ≥ min_rounds` 才允许 `finished` | 状态迁移守卫 |
| **I7** | 额度在会话**首次创建**时扣一次；续答、重算报告都不再扣 | 创建事务 + `quota_charged` 标记 |
| **I8** | `insufficient` 的轮不参与维度均分，但在报告里显式列出 | 报告生成 |
| **I9** | 脱敏映射表**不落库**，只活在单次请求内 | 代码约束，无表可查 |
| **I10** | 报告与快照同生共死，与档案无关 | 无外键 + 快照 |

## 5. 枚举

| 枚举 | 取值 | 备注 |
| --- | --- | --- |
| `session.status` | `ongoing` / `finished` / `abandoned` | 与 `GLOSSARY.md` 的三态对齐 |
| `session.mode` | `resume_job` / `job_only` | 裸练模式没有简历快照 |
| `turn.quality` | `answered` / `too_short` / `unknown` / `off_topic` | 前三类决定是否记层数 |
| `point.dimension` | `project_depth` / `technical` / `communication` | 三维；岗位匹配不在其中 |
| `point.evidence_state` | `pending` / `resolved` | 「已取到证据」是跳点的唯一依据 |
| `job.status` | `todo` / `applied` / `interviewing` | 轻量投递看板 |
| `question.kind` | `bagu` / `scenario` | 八股 : 场景 = 6 : 4 |
| `question.direction` | `backend` / `frontend` / `fullstack` / `general` | 首版只填 backend + general |

## 6. 表结构（SQLite DDL）

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE users (
  id          TEXT PRIMARY KEY,
  email       TEXT NOT NULL UNIQUE,
  plan        TEXT NOT NULL DEFAULT 'free' CHECK (plan IN ('free','pro')),
  created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE resume_profiles (
  id           TEXT PRIMARY KEY,
  user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name         TEXT NOT NULL,
  direction    TEXT,
  is_default   INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0,1)),
  raw_text_enc BLOB,                                    -- AES-256-GCM，简历原文
  parsed       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(parsed)),
  deleted_at   TEXT,
  created_at   TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at   TEXT
);
-- 每个用户至多一份默认简历
CREATE UNIQUE INDEX ux_resume_default ON resume_profiles(user_id)
  WHERE is_default = 1 AND deleted_at IS NULL;

CREATE TABLE job_profiles (
  id         TEXT PRIMARY KEY,
  user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  company_enc BLOB,                                     -- 公司名加密，默认不对模型外发
  title      TEXT NOT NULL,
  source     TEXT NOT NULL CHECK (source IN ('image','text')),
  status     TEXT NOT NULL DEFAULT 'todo' CHECK (status IN ('todo','applied','interviewing')),
  jd_parsed  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(jd_parsed)),
  deleted_at TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE interview_sessions (
  id              TEXT PRIMARY KEY,
  user_id         TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  resume_snapshot TEXT CHECK (json_valid(resume_snapshot)),  -- job_only 模式可为 NULL
  job_snapshot    TEXT NOT NULL CHECK (json_valid(job_snapshot)),
  mode            TEXT NOT NULL CHECK (mode IN ('resume_job','job_only')),
  status          TEXT NOT NULL DEFAULT 'ongoing' CHECK (status IN ('ongoing','finished','abandoned')),
  round_budget    INTEGER NOT NULL CHECK (round_budget BETWEEN 6 AND 12),
  min_rounds      INTEGER NOT NULL CHECK (min_rounds BETWEEN 6 AND 12),
  rounds_used     INTEGER NOT NULL DEFAULT 0,
  scoring_version TEXT NOT NULL DEFAULT 'v1',
  quota_charged   INTEGER NOT NULL DEFAULT 1 CHECK (quota_charged IN (0,1)),
  started_at      TEXT NOT NULL DEFAULT (datetime('now')),
  ended_at        TEXT,
  expires_at      TEXT NOT NULL,                            -- started_at + 7 天
  CHECK (min_rounds <= round_budget)
);

CREATE TABLE assessment_points (
  id            TEXT PRIMARY KEY,
  session_id    TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
  idx           INTEGER NOT NULL,
  label         TEXT NOT NULL,
  dimension     TEXT NOT NULL CHECK (dimension IN ('project_depth','technical','communication')),
  target_layers INTEGER NOT NULL DEFAULT 3 CHECK (target_layers BETWEEN 1 AND 3),
  layers_used   INTEGER NOT NULL DEFAULT 0 CHECK (layers_used BETWEEN 0 AND 3),
  evidence_state TEXT NOT NULL DEFAULT 'pending' CHECK (evidence_state IN ('pending','resolved')),
  UNIQUE (session_id, idx),
  CHECK (layers_used <= target_layers)
);

CREATE TABLE turns (
  id              TEXT PRIMARY KEY,
  session_id      TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
  point_id        TEXT REFERENCES assessment_points(id) ON DELETE SET NULL,
  idx             INTEGER NOT NULL,
  question        TEXT NOT NULL,
  answer          TEXT,
  quality         TEXT CHECK (quality IN ('answered','too_short','unknown','off_topic')),
  dimension       TEXT CHECK (dimension IN ('project_depth','technical','communication')),
  score           INTEGER CHECK (score BETWEEN 1 AND 5),
  structure_score INTEGER CHECK (structure_score BETWEEN 1 AND 5),
  evidence        TEXT CHECK (evidence IS NULL OR json_valid(evidence)),  -- 原文引用数组
  insufficient    INTEGER NOT NULL DEFAULT 0 CHECK (insufficient IN (0,1)),
  hint_used       INTEGER NOT NULL DEFAULT 0 CHECK (hint_used IN (0,1)),
  created_at      TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (session_id, idx),
  -- 有分必有据：给了分就必须有证据且不是「信息不足」；没给分（太短 / 跑题重来 / 信息不足）则证据为空
  CHECK (
    score IS NULL
    OR (score IS NOT NULL AND insufficient = 0 AND evidence IS NOT NULL)
  )
);

CREATE TABLE debrief_reports (
  id           TEXT PRIMARY KEY,
  session_id   TEXT NOT NULL UNIQUE REFERENCES interview_sessions(id) ON DELETE CASCADE,
  dimensions   TEXT NOT NULL CHECK (json_valid(dimensions)),  -- 三维结论 + 证据引用
  coverage     TEXT NOT NULL CHECK (json_valid(coverage)),     -- 考核点覆盖表
  improvements TEXT NOT NULL CHECK (json_valid(improvements)),-- 3 条改进动作
  incomplete   INTEGER NOT NULL DEFAULT 0 CHECK (incomplete IN (0,1)),
  generated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE questions (
  id              TEXT PRIMARY KEY,
  direction       TEXT NOT NULL CHECK (direction IN ('backend','frontend','fullstack','general')),
  kind            TEXT NOT NULL CHECK (kind IN ('bagu','scenario')),
  difficulty      INTEGER NOT NULL DEFAULT 2 CHECK (difficulty BETWEEN 1 AND 3),
  stem            TEXT NOT NULL,
  reference_points TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(reference_points)), -- 要点，不是标准答案
  active          INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
  created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE practice_records (
  id          TEXT PRIMARY KEY,
  user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  question_id TEXT NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
  result      TEXT NOT NULL CHECK (result IN ('known','unknown')),
  created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_practice_user_time ON practice_records(user_id, created_at DESC);

CREATE TABLE study_plans (
  id         TEXT PRIMARY KEY,
  user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  status     TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','done')),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE study_plan_days (
  id          TEXT PRIMARY KEY,
  plan_id     TEXT NOT NULL REFERENCES study_plans(id) ON DELETE CASCADE,
  day_date    TEXT NOT NULL,
  question_ids TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(question_ids)),
  done        INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0,1)),
  UNIQUE (plan_id, day_date)
);

CREATE TABLE quota_days (
  user_id         TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  day_date        TEXT NOT NULL,
  interviews_used INTEGER NOT NULL DEFAULT 0,
  questions_used  INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (user_id, day_date)
);

-- 运维表：只记脱敏后的调用事实，不含任何原文
CREATE TABLE llm_usage_log (
  id                TEXT PRIMARY KEY,
  user_id           TEXT REFERENCES users(id) ON DELETE SET NULL,
  session_id        TEXT,
  purpose           TEXT NOT NULL CHECK (purpose IN
                      ('resume_parse','jd_parse','question','followup','scoring','debrief')),
  provider          TEXT NOT NULL,
  model             TEXT NOT NULL,
  prompt_tokens     INTEGER NOT NULL DEFAULT 0,
  completion_tokens INTEGER NOT NULL DEFAULT 0,
  cost_cents        REAL NOT NULL DEFAULT 0,
  created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
```

## 7. 加密与脱敏的落点

| 数据 | 存储 | 出站给模型 |
| --- | --- | --- |
| 简历原文 `raw_text_enc` | 加密 | 从不外发，只发解析后的摘要 |
| 公司名 `company_enc` | 加密 | 默认 `[公司_1]`，用户可开 |
| 姓名 / 手机 / 邮箱 / 身份证 | 在 `parsed` JSON 内加密字段 | 占位符替换，请求级映射 |
| 项目名 / 技术栈 | 明文（`parsed`） | 默认保留 |
| `llm_usage_log` | 明文，但只有 token 数与用途 | —— |

注意 `parsed` 是 JSON 字段，**不要把加密字段塞进 JSON**（JSON 一旦序列化就没法按字段解密）。姓名、手机这些要么拆成独立加密列，要么在 `parsed` 里存占位符、真实值另放 `secrets_enc`。我倾向后者：`parsed` 只放可用于推理的内容，敏感值统一进 `secrets_enc` 一个 BLOB。

## 8. 已知待定（不阻塞建模）

1. **报告能否重算**：`debrief_reports` 允许重新生成，但没有版本列。加 `scoring_version` 就够，还是保留历史报告？我倾向只留最新 + 一个 `generated_at`。
2. **学习计划容量**：`study_plan_days.question_ids` 用 JSON 还是建关联表？首版 JSON 够用，超过 3 个计划再拆。
3. **题库与面试题的关系**：现在是两套，长期是否让面试优先从题库取模板？先不做，等 30 道题跑完看命中率。
