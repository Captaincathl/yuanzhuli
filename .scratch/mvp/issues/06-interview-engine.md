# 06: 面试引擎（开场、判质、评分、追问、收尾）

**What to build:** 选一份简历档案和一个岗位档案，扣一次额度，生成 4 个考核点，然后逐轮进行：判回答质量、给分并附证据、决定追问还是跳点，达到收尾条件时结束。这条通路先用接口和测试跑通，界面在下一张票里接。

**Blocked by:** 03（模型出口与脱敏）、04（岗位档案）、05（评分锚点）

**Status:** done

- [x] 开场从岗位快照提炼 4 个考核点，每个考核点标注所属维度与目标层数（≤3）
- [x] 单轮流程：判质 → 有分必有证据 → 决定追问或跳点；同一考核点最多 3 层，同一时刻只有一个进行中的追问
- [x] 回答过短（少于 10 字）不计轮；明确不会记「信息不足」并跳到下一个考核点，不硬追
- [x] 收尾条件：轮次 ≥ 下限（标准 8 / 快速 6）且（考核点全部取证 或 轮次 ≥ 预算）
- [x] 不到下限的「结束」被拒绝，并告知还差几轮
- [x] 额度只在会话首次创建时扣一次，续答与重试不重复扣
- [x] 引擎是纯函数：`respond(state, answer) -> (turn, state')`，模型通过注入端口调用；测试用假适配器，无网络、无数据库
- [x] 静默超时分流：已达下限则收尾并标未完成，未达下限则暂停、7 天后转已放弃

## Comments

**实现**

- 纯引擎 `app/services/interview_engine.py`：`start()` / `respond()` / `finish()` / `apply_idle_timeout()`，状态是 `SessionState` / `PointState` / `TurnState` 冻结 dataclass；模型通过 `InterviewPort` 注入，测试零网络零数据库。标准场 12 轮、下限 8，快速场 6 轮、下限 6、每点 1 层。
- 规则落点：4 个点、单点 3 层、取到证据即跳点；不到 3 层且信息不足就继续追问；回答少于 10 字记 `too_short`、不计轮、不记信息不足、直接换点；分数必须是 1–5，给了分但没原话引用就降级为信息不足、`score=NULL`；4 个点都取证后在轮次达到下限时收尾，未全部取证则答到预算收尾，或由用户在下限后主动结束。
- 数据：迁移 `0008_interview_tables.py` 建 `interview_sessions` / `assessment_points` / `turns` / `quota_days`。会话额外有 `current_question` / `current_point_idx`（下一题的唯一真相源）、`last_activity_at`（静默计时）、`incomplete`（静默收尾标记）；`turns` 的 CHECK 约束兜住「有分必有证据」。
- 会话快照：`resume_snapshot` 存密封后的 `parsed` + `secrets_enc`（base64），`job_snapshot` 存 `company_enc`（base64）+ `title` + `jd_parsed`；与档案无外键，档案删了报告仍在。落库不含姓名/手机/公司名明文。
- 编排 `app/services/sessions.py`：开场选档案 → 快照 → 取当前评分版本 → 引擎生成 4 个点和第一题 → 同一事务扣额度并写会话/考核点；续答时先结算静默/过期，再调用引擎、写 turn、更新考核点进度与会话状态；结束在下限前返回 `422 rounds_below_minimum` 与还差几轮；`expire_stale_sessions()` 供后台任务把 7 天过期会话转 `abandoned`。
- 额度 `app/services/quota.py`：按上海本地日期，`INSERT … ON CONFLICT DO UPDATE … WHERE used < limit` 原子扣减；用尽返回 `429 quota_exhausted` + `retry_after_seconds` + `resets_at`。只有开场调用一次，续答/结束不扣。
- 模型端口 `app/services/interview_llm.py`：`plan` 生成 4 个点，`ask` 出题/追问/收尾，`evaluate` 用当前 rubric 对应维度与 communication 的锚点判质评分。全部走 `llm.complete`；档案上下文改成带标签的纯文本（`姓名：`、`公司：`）而不是原始 JSON，确保网关按标签脱敏；出题失败/坏 JSON 返回可重试的 503。
- API：`POST /api/sessions`、`GET /api/sessions/{id}`、`POST /api/sessions/{id}/answer`、`POST /api/sessions/{id}/end`。响应包含 4 个考核点、当前题、轮次/预算/下限、评分版本、快照摘要与剩余额度；错误统一走 `{code, message}` 信封。SSE 流式与面试间界面留给 07。

**验收对照**

1. 开场 4 点与目标层数：引擎 `test_start_builds_four_points...`、快速场上限测试；服务层 `test_points_are_persisted...`。
2. 判质/有分必有据/追问跳点：`test_answered_turn...`、`test_score_without_evidence...`、`test_a_point_stops_at_three_layers...`。
3. 过短不计轮：`test_too_short_answer_...`（引擎）与 API 同名用例。
4. 收尾条件：标准场收尾轮、快速 6 轮、`test_finish_at_the_minimum...`。
5. 不到下限结束：`test_finish_below...`、API `test_answer_and_end_flow` 返回 422 + `remaining_rounds`。
6. 额度只扣一次：`test_create_session_charges_once...`、答题后剩余额度不变；额度耗尽 429。
7. 纯引擎：`tests/test_interview_engine.py` 用 `FakePort`，无网络无数据库。
8. 静默/过期：`test_idle_timeout...`、`test_expired_ongoing_session...`、`test_expire_stale_sessions...`。

**验证**

- `cd backend && python -m pytest` → **205 passed**（05 的评分锚点测试 + 本票新增引擎 14、额度 3、会话编排 12、模型端口 4、HTTP 9、迁移列 1）。
- `python -m ruff check app tests` 通过。
- 本票无前端改动（面试间界面是 07）；前端 `vue-tsc` 与 `vite build` 未受后端改动影响。
- 迁移 `0008` 已加入迁移链，`upgrade head` 可重复。

**后续 / 推迟**

- SSE 流式协议与面试间界面（07）；复盘报告与维度聚合（08）；后台定时任务把过期会话转为已放弃（`expire_stale_sessions` 已提供，调度器在 11 接）。
- 提示（hint）与主动跳过：引擎预留 `hint_used`，接口字段与规则留给 07。
- 模型失败时当前轮不落库，用户可重试（额度不会重复扣）；前端的状态保留与重试体验在 07 处理。
- 评分版本不存在/草稿版本：当前沿用 05 的错误类型（400），spec 里的 `422 unknown_scoring_version` 留给会话/评分接口统一时再对齐。
