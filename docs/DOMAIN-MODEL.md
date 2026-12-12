# 猿助力 · 领域模型 v1

> 依据：`docs/PRD-猿助力.md`（v1.1）+ ADR-0001/0002 + 第二轮决策（等权三维、12/8 轮、三分法、7 天续答、静默超时、题库 30 道）。
> 本文回答一件事：**系统里有哪些东西、它们怎么关联、哪些规则不许破**。不含接口设计。

## 1. 上下文与聚合边界

单上下文（无 `GLOSSARY-MAP.md`）。十个聚合：

| 聚合 | 根实体 | 说明 |
| --- | --- | --- |
| 用户 | `User` | 账号与身份，横切所有东西 |
| 简历档案 | `ResumeProfile` | 最多 3 份，软删除 |
| 岗位档案 | `JobProfile` | 最多 10 个，软删除 |
| **面试会话** | `InterviewSession` | **最重的聚合**，内含考核点、问答轮、复盘报告 |
| 题库 | `Question` | 人工校对，全局共享，不属于任何用户 |
| 评分口径 | `RubricVersion` | 版本化的评分锚点，全局共享；发布后只读 |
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
    STUDY_PLAN_DAY ||--o{ STUDY_PLAN_ADDITION : receives
    RUBRIC_VERSION ||--o{ RUBRIC_ANCHOR : defines
    RUBRIC_VERSION ||--o{ INTERVIEW_SESSION : scores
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
| **I1** | 每个用户未删除的简历 ≤ 3、岗位 ≤ 10 | `INSERT … SELECT … WHERE COUNT(*) < limit` 原子判定，超限返回 409；默认唯一由 `ux_resume_default` 部分索引兜住 |
| **I2** | 会话创建后 `resume_snapshot` / `job_snapshot` 只读 | 只写入一次，更新接口不存在 |
| **I3** | 单个考核点 `layers_used ≤ target_layers ≤ 3`，且同一时刻只有一个进行中的追问 | 状态机校验 |
| **I4** | 有分必有证据：`insufficient=0` 时 `score` 与 `evidence` 均非空；`insufficient=1` 时 `score` 必为 NULL | 表级 CHECK |
| **I5** | 维度分 = 该维度所有有分轮的均值（信息不足的轮不参与）；「表达结构」取 `structure_score` 均值；三个维度都有分时总分 = 三维等权平均，缺一个维度则总分留空 | 报告生成 |
| **I6** | 只有 `rounds_used ≥ min_rounds` 才允许 `finished` | 状态迁移守卫 |
| **I7** | 额度在会话**首次创建**时扣一次；续答、重算报告都不再扣 | 创建事务 + `quota_charged` 标记 |
| **I8** | `insufficient` 的轮不参与维度均分，但在报告里显式列出 | 报告生成 |
| **I9** | 脱敏映射表**不落库**，只活在单次请求内 | 代码约束，无表可查 |
| **I10** | 报告与快照同生共死，与档案无关 | 无外键 + 快照 |
| **I11** | 登出 / 删号 / 检测到令牌重放时，对应 refresh token 立即置 `revoked_at`；受保护请求校验 access token 的 `sid` 是否还有有效刷新令牌，因此当前设备的 access token 同时失效（ADR-0007） | 轮换链 + 状态机 |
| **I12** | 验证码一次性、5 分钟过期、连续 5 次失败作废；同一邮箱 60 秒内只发一次 | `login_codes` + 应用层 |
| **I13** | 限流计数不落库，只活在单进程内存里 | 代码约束，无表可查 |
| **I14** | 会话的 `scoring_version` 必须指向一个存在的评分版本；该版本 `active` 或 `retired` 才可被新会话引用 | 外键 + 应用层校验 |
| **I15** | `rubric_anchors` 不可改、不可删（版本发布后），要改口径就新增版本 | 应用层只允许 INSERT |
| **I16** | `resume_profiles.parsed` 只存占位符，姓名/手机/邮箱/公司名/学校等真实值只能出现在 `secrets_enc` 的 AES-256-GCM 密文里；主密钥缺失时拒绝写入，不降级为明文 | `app/services/resume_content.py` + `app/security/crypto.py` |
| **I17** | 岗位档案的公司名与 JD 原文落库前必须加密；`jd_parsed` 里不得出现公司名明文（正文提到公司名时替换为 `[公司]`） | `app/services/jobs.py` + `app/security/crypto.py` |
| **I18** | 同一时刻只有一个 `active` 评分版本；老版本转 `retired`，锚点不动 | 部分唯一索引 `WHERE status = 'active'` |
| **I19** | 回答少于 10 字不计轮、不记「信息不足」，直接换下一个考核点；收尾轮不评维度分但评表达结构 | `app/services/interview_engine.py` |
| **I20** | 删号是硬删除：业务数据逐表清空、上传件删除；唯一留下的痕迹是不可逆的邮箱指纹（HMAC），用于拒绝同一邮箱再次登录 | `app/services/settings.py` + `deleted_accounts` |
| **I21** | 公司名脱敏是用户级偏好（默认开）；关闭后出站请求（解析、出题、评分、复盘叙述、预览）同时改为发送原文，姓名/手机/邮箱不受开关影响 | `users.mask_company_names` + `app/services/llm.py` |
| **I22** | 一个用户同时只有一份 `active` 学习计划；窗口过去后旧计划转 `done`，新计划从第二天起重排 7 天 | `app/services/study_plan.py` |
| **I23** | 计划里同一天只有一行；8:00 的定时任务重跑不会多出一行、也不会换掉已经出过的题 | `UNIQUE(plan_id, day_date)` + `app/scheduler.py` |
| **I24** | 同一份复盘只能「加入计划」一次；加进来的题**追加**到今天这一行，不替换已经出过的题。凭据是表里的唯一约束，不是比对题号 | `UNIQUE(user_id, session_id)` + `app/services/study_plan.py` |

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
  id                TEXT PRIMARY KEY,
  email             TEXT NOT NULL UNIQUE,
  email_verified_at TEXT,
  status            TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
  plan              TEXT NOT NULL DEFAULT 'free' CHECK (plan IN ('free','pro')),
  mask_company_names INTEGER NOT NULL DEFAULT 1,  -- 设置页开关：0 = 公司名按原文外发
  last_login_at     TEXT,
  created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 删号后只剩这一行：邮箱 HMAC 指纹，用于拒绝同一邮箱重新登录；无邮箱明文、无外键
CREATE TABLE deleted_accounts (
  email_hash TEXT PRIMARY KEY,
  deleted_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 注册前就要写入（此时还没有 user 行），所以 email 只做普通列，不建外键
CREATE TABLE login_codes (
  id          TEXT PRIMARY KEY,
  email       TEXT NOT NULL,
  code_hash   TEXT NOT NULL,                 -- 只存 hash，生成即丢弃明文
  purpose     TEXT NOT NULL DEFAULT 'login' CHECK (purpose IN ('login','verify_email')),
  expires_at  TEXT NOT NULL,                 -- 签发 + 5 分钟
  consumed_at TEXT,                          -- 一次性
  attempts    INTEGER NOT NULL DEFAULT 0,    -- 满 5 次作废
  created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_login_codes_email ON login_codes(email, created_at DESC);

CREATE TABLE refresh_tokens (
  id           TEXT PRIMARY KEY,
  user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash   TEXT NOT NULL UNIQUE,          -- 同上：库泄露 ≠ 会话被劫持
  family_id    TEXT NOT NULL,                 -- 轮换链；旧令牌被重放时整条链作废
  device_label TEXT,
  ip_hash      TEXT,                          -- 只留 hash，不留明文 IP
  expires_at   TEXT NOT NULL,
  revoked_at   TEXT,                          -- 登出 / 删号 / 盗用检测
  replaced_by  TEXT,
  last_used_at TEXT,
  created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX ix_refresh_user_active ON refresh_tokens(user_id) WHERE revoked_at IS NULL;

-- 预留：GitHub / 微信等第三方登录。MVP 不写业务逻辑，只把结构留好
CREATE TABLE identities (
  id         TEXT PRIMARY KEY,
  user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  provider   TEXT NOT NULL CHECK (provider IN ('github','wechat','email')),
  subject    TEXT NOT NULL,                   -- 第三方侧唯一 id
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (provider, subject)
);

CREATE TABLE resume_profiles (
  id           TEXT PRIMARY KEY,
  user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name         TEXT NOT NULL,
  direction    TEXT,
  is_default   INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0,1)),
  raw_text_enc BLOB,                                    -- AES-256-GCM，简历原文
  parsed       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(parsed)),  -- 只放占位符
  secrets_enc  BLOB,                                    -- AES-256-GCM，占位符 -> 真实值
  parsed_text_hash TEXT,                                -- parsed 来自哪一版原文（sha256）；手改后置空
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
  company_enc BLOB NOT NULL,                            -- 公司名加密，默认不对模型外发
  title      TEXT NOT NULL,
  source     TEXT NOT NULL CHECK (source IN ('image','text')),
  status     TEXT NOT NULL DEFAULT 'todo' CHECK (status IN ('todo','applied','interviewing')),
  jd_text_enc BLOB,                                     -- AES-256-GCM，JD 原文
  jd_parsed  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(jd_parsed)),  -- 职责/要求/关键词
  deleted_at TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT
);
CREATE INDEX ix_job_profiles_user_active ON job_profiles(user_id) WHERE deleted_at IS NULL;

-- 评分口径：锚点在库里，不在 prompt 里。改口径 = 新增版本，旧版本只读
CREATE TABLE rubric_versions (
  version    TEXT PRIMARY KEY,              -- 'v1'
  note       TEXT,
  status     TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('draft','active','retired')),
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
-- 同时只有一个生效版本（I16）：否则「用哪把尺子」取决于查询顺序
CREATE UNIQUE INDEX ux_rubric_version_active ON rubric_versions(status) WHERE status = 'active';

CREATE TABLE rubric_anchors (
  version   TEXT NOT NULL REFERENCES rubric_versions(version) ON DELETE CASCADE,
  dimension TEXT NOT NULL CHECK (dimension IN ('project_depth','technical','communication')),
  score     INTEGER NOT NULL CHECK (score BETWEEN 1 AND 5),
  anchor    TEXT NOT NULL,                  -- 这一档的行为描述，一句话
  PRIMARY KEY (version, dimension, score)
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
  scoring_version TEXT NOT NULL DEFAULT 'v1' REFERENCES rubric_versions(version),
  quota_charged   INTEGER NOT NULL DEFAULT 1 CHECK (quota_charged IN (0,1)),
  current_question TEXT,                                   -- 下一题；与 current_point_idx 一起构成唯一真相源
  current_point_idx INTEGER,
  incomplete      INTEGER NOT NULL DEFAULT 0 CHECK (incomplete IN (0,1)),
  started_at      TEXT NOT NULL DEFAULT (datetime('now')),
  last_activity_at TEXT NOT NULL DEFAULT (datetime('now')), -- 静默 10 分钟从最后一次活动算
  ended_at        TEXT,
  expires_at      TEXT NOT NULL,                            -- started_at + 7 天
  CHECK (min_rounds <= round_budget)
);
CREATE INDEX ix_sessions_user_started ON interview_sessions(user_id, started_at);
CREATE INDEX ix_sessions_status_expires ON interview_sessions(status, expires_at);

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
  id              TEXT PRIMARY KEY,
  session_id      TEXT NOT NULL UNIQUE REFERENCES interview_sessions(id) ON DELETE CASCADE,
  scoring_version TEXT NOT NULL,                       -- 本场报告用的那把尺子
  status          TEXT NOT NULL DEFAULT 'basic'
                  CHECK (status IN ('basic','model')),  -- 人话是否已由模型生成
  payload         TEXT NOT NULL CHECK (json_valid(payload)),
  -- payload 一次装完：三维结论 + 引用原话、4 个考核点覆盖表、信息不足清单、
  -- 逐题点评、3 条改进动作；回看报告不再调用模型。
  generated_at    TEXT NOT NULL DEFAULT (datetime('now'))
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
-- 每次打开工作台都要查「这个人当前的那份计划」
CREATE INDEX ix_study_plan_user_status ON study_plans(user_id, status);
-- 同时只有一份 active 计划（I22）
CREATE UNIQUE INDEX ux_study_plan_active ON study_plans(user_id) WHERE status = 'active';

CREATE TABLE study_plan_days (
  id          TEXT PRIMARY KEY,
  plan_id     TEXT NOT NULL REFERENCES study_plans(id) ON DELETE CASCADE,
  day_date    TEXT NOT NULL,
  question_ids TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(question_ids)),
  done        INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0,1)),
  UNIQUE (plan_id, day_date)
);

-- 「这份复盘加进计划了」的凭据。session_id 刻意不建外键：报告与快照一样，不跟会话表
-- 相互牵连（见 §2 的两条「故意不画」）。题号以 study_plan_days 里的那一行为准。
CREATE TABLE study_plan_additions (
  id          TEXT PRIMARY KEY,
  user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  session_id  TEXT NOT NULL,
  plan_day_id TEXT NOT NULL REFERENCES study_plan_days(id) ON DELETE CASCADE,
  question_ids TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(question_ids)),
  created_at  TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (user_id, session_id)  -- 一份复盘只加一次（I24）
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
| 公司名 `company_enc`（岗位档案） | 加密 | 默认 `[公司_1]`，用户可开 |
| JD 原文 `jd_text_enc`（岗位档案） | 加密 | 解析时发送脱敏后的 JD 文本（手机/邮箱/薪资/公司名替换） |
| 姓名 / 手机 / 邮箱 / 公司名 / 学校 | `parsed` 内占位符 + `secrets_enc` 加密 | 占位符替换，请求级映射 |
| 身份证 / 银行卡 / 薪资 | 不进入 `parsed` v1（原文本身加密） | 出站整体替换，绝不外发 |
| 项目名 / 技术栈 / JD 关键词 | 明文（`parsed` / `jd_parsed`） | 默认保留 |
| 公司名开关 `users.mask_company_names` | 明文（0/1） | 打开时替换；关闭后解析、出题、评分与预览都按原文发送 |
| `llm_usage_log` | 明文，但只有 token 数与用途 | —— |

注意 `parsed` 是 JSON 字段，**不要把加密字段塞进 JSON**（JSON 一旦序列化就没法按字段解密）。姓名、手机这些要么拆成独立加密列，要么在 `parsed` 里存占位符、真实值另放 `secrets_enc`。**v1 采用后者**：`parsed` 只放可用于推理的内容与占位符，真实值统一进 `secrets_enc` 一个 BLOB。

两个概念不要混：

- **脱敏映射**：一次出站请求内占位符到真实值的对照表，只在 `llm.complete()` 调用栈里，不落库（I9）。
- **`secrets_enc`**：档案内容的静态保险柜，让 `parsed` 里只有占位符；它是加密的，不是请求级映射的持久化。

## 8. 认证与会话

认证看起来是基础设施，但其中两样东西有完整生命周期，必须落库：**验证码**（会过期、会被尝试、会被消费）和**刷新令牌**（会签发、会轮换、会被撤销）。只把它们当配置，就实现不了「登出」和「删号」，而后者是 PRD 里的硬承诺。

| 决策 | 选择 | 理由 |
| --- | --- | --- |
| 登录方式 | 邮箱验证码，无密码 | 消除撞库、密码强度、找回密码三件事；代价是依赖邮件可达性 |
| access token | JWT，30 分钟，不落库，但带 `sid` | 每请求校验 `sid` 那条轮换链仍有效：登出对当前设备立即生效（ADR-0007） |
| refresh token | 落库、可撤销、每次刷新轮换 | 唯一的撤销点；轮换后旧令牌被重用即判定盗用，整条链作废 |
| 验证码存储 | 只存 hash | 库泄露不等于账号被接管 |
| 限流 | 单进程内存计数；60 秒发信间隔直接看 `login_codes.created_at` | SQLite 每次写都要拿库锁，登录接口不该再制造写热点 |
| 第三方登录 | `identities` 表预留，MVP 不写逻辑 | 程序员群体 GitHub 登录更顺，但国内可达性与回调域名是后话 |
| 删除账号 | 级联硬删 + 撤销全部 refresh token + 写邮箱指纹 | PRD 承诺「一键删除」，软删不算实现；指纹只用于拒绝同一邮箱再次登录 |
| 删号后的登录 | `deleted_accounts` 命中即 403 `account_deleted` | 数据已不存在，不能让同一邮箱悄悄开一个空账号冒充「恢复」 |

**为什么 `login_codes` 没有 `user_id` 外键**：验证码在注册前就要签发，此时用户行还不存在。用 email 关联是刻意的，代价是清理任务要按 `created_at` 扫过期行。

**为什么 `refresh_tokens` 存 `family_id`**：轮换机制下，一条刷新链上如果出现「已被替换的令牌又被使用」，说明令牌被窃取过。此时把整条链连带作废，用户被强制重新登录——这是零成本能拿到的最大安全收益。

## 9. 面试题与评分锚点

### 题目从哪来

| 决策 | 选择 | 原因 |
| --- | --- | --- |
| 题目来源 | **不来自题库**，现场生成 | 每道题必须绑这个人的简历证据；复用题库会退化成通用八股机 |
| 生成依据 | 4 个考核点由岗位快照提炼；每题 = 考核点 + 简历证据 + 上一轮回答缺口 | 考核点管覆盖面，回答缺口管针对性 |
| 追问 | 不预生成追问树，按缺口现场生成，受 3 层上限约束 | 无法预知用户会怎么答，预生成等于写死分支 |
| 持久化 | 存题目**文本快照**，不存 `question_id` | 三个月后翻旧报告，必须能复原当时问了什么 |
| 题库 | 独立一套，30 道，八股:场景 6:4，给「参考要点」不给「标准答案」 | 题库是人力密集且需人工校对；要点化避免把用户训成背课文 |

`turns` 与 `questions` 之间**故意没有外键**：模拟面试的题是生成的，题库只服务刷题。这两套东西以后要不要合并，等 30 道题跑完看命中率再定。

### 评分锚点为什么必须落库

`turn.score` 是 1–5，但「3 分长什么样」如果只写在 prompt 里，会失去两样东西：

1. **历史可比性。** 改一次 prompt，旧分数和新分数就不是同一把尺子了；`scoring_version` 也只是个空标签，查不出当时用的什么标准。
2. **可验证性。** 同一个回答换个模型打分可能差一分，没有基准就发现不了漂移。

所以锚点进 `rubric_anchors`（维度 × 1–5 × 一句话行为描述），版本进 `rubric_versions`，会话通过 `scoring_version` 挂到具体版本上。**锚点发布后只读**，改口径只能新增版本——这样「第 3 场比第 7 场低 0.8 分」才有意义，否则是在比两把不同的尺子。

### 现在不做的：题型模板库

按考核点类型给提问模板（如「高并发」→ 缓存 / 限流 / 降级 / 压测四问），能兜住质量下限。但现在建它，建的是想象：不跑够 20 场真实对话，你不知道该给哪些模板、该给几档。等有了数据再回来加。

## 10. 已知待定（不阻塞建模）

1. **报告能否重算**：`debrief_reports` 允许重新生成，但没有版本列。加 `scoring_version` 就够，还是保留历史报告？我倾向只留最新 + 一个 `generated_at`。
2. **学习计划容量**：`study_plan_days.question_ids` 用 JSON 还是建关联表？首版 JSON 够用，超过 3 个计划再拆。
3. **题库与面试题的关系**：现在是两套，长期是否让面试优先从题库取模板？先不做，等 30 道题跑完看命中率。
