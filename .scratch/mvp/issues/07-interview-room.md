# 07: 面试间（流式对话、提示、跳过、续答）

**What to build:** 从工作台点「开始这一场」进入面试间：顶栏显示第 N 轮 / 共 12 轮，题面逐字流式出现，大输入框提交，可以要提示或跳过，侧栏显示 4 个考核点各自问到第几层。关掉页面，7 天内回来说「继续」，从断点接着答，不再扣额度。

**Blocked by:** 06（引擎必须先能产出轮次与状态）

**Status:** done

- [x] 题面以 SSE 流式渲染，首字可见时间 < 2 秒
- [x] 顶栏进度、进度条、侧栏考核点层数条三者始终与后端状态一致，刷新页面不错乱
- [x] 提示只给方向不给答案；跳过记信息不足，不记为 0 分
- [x] 回答过短时原地提示「再多说两句」，该轮不计入也不清空输入
- [x] 不足 8 轮点结束时被拦下并说明还差几轮；满 8 轮后随时可结束
- [x] 断线或模型超时显示可重试，已答内容与输入内容不丢
- [x] 离开页面后工作台出现「继续第 N 轮」，点击回到同一场且不扣额度
- [x] 窄屏收成单列，主操作沉到底部，不另做一套移动端页面

## Comments

**实现**

- SSE：`POST /api/sessions/{id}/answer`、`/skip`、`/question` 返回 `text/event-stream`，事件序列 `turn.accepted → score.pending → question.delta* → question.done → session.finished`（条件触发）。答完这一轮先同步落库再开流，所以断线只影响「下一题」；`/question` 只补当前题，不重复计轮、不再扣额度。
- 第一题也走 SSE：`POST /api/sessions` 只定 4 个考核点并 `defer_question=True`，面试间载入时从 `/question` 逐字出题。`llm.stream()` 在唯一网关里做流式脱敏/回填（跨段的 `[姓名_1]` 先扣在缓冲里），并补上 `include_usage` 的 token 用量日志。
- 提示：`POST /api/sessions/{id}/hint`，端口新增 `hint()`，prompt 明确「只给方向、不给答案」；提示落 `current_hint` / `hint_used`，答完这一轮后清空，并在 `turns.hint_used` 留痕。
- 跳过：`POST /{id}/skip`，引擎记为 `quality=skipped` + `insufficient=1` + `score=NULL`，不调用评分模型；算一轮并进入下一个考核点。迁移 `0009` 放宽 `turns.quality` 的 CHECK，并给会话加提示列。
- 过短：前端先拦（少于 10 字只提示、不清输入）；引擎同步改为**停在原题、不推进考核点、不计轮**，SSE 不再为它发 `score.pending`。
- 续答：`GET /api/sessions/overview` 返回进行中的场次（读时结清静默超时与 7 天过期）与额度；工作台侧栏显示「继续第 N 轮 / 已答 N 轮 / 还剩 N 天」，进入同一 `GET /api/sessions/{id}`，不扣额度。
- 额度：开场先看余额，出题成功后才在同一事务里 UPSERT 扣减；模型不可用不再烧掉当天名额。
- UI：`InterviewRoomView.vue` 顶栏离开 / 轮次 / 结束 + 进度条，题面流式光标、对话记录、提示卡、三处确认条（过短/跳过/结束）、侧栏四个考核点层数条；`container-type: inline-size` 在 860px 以下收成单列，输入区 `position: sticky; bottom: 0`。工作台改为简历 × 岗位双下拉 + 额度行 + 未完成场次。

**验收对照**

1. 流式首字：本地假模型端到端测到「提交 → 下一题首字」约 0.4s（含评分），远低于 2s；题面按 chunk 增长。
2. 三处进度一致：顶栏 / 进度条 / 侧栏都从 `SessionOut` 读取；刷新后轮次、题面、层数、取证状态一致。
3. 提示 / 跳过：端到端看到方向提示；跳过的一轮显示「信息不足 · 已跳过」，`score=NULL`。
4. 过短：本地拦截并保留输入；绕过前端直打接口时返回 `turn.accepted(too_short) → question.done(同一题)`，`rounds_used` 与考核点层数不变。
5. 结束：4 轮点结束提示「还差 4 轮」；8 轮后确认弹条可结束，服务端同时有 `422 rounds_below_minimum` + `remaining_rounds` 兜底。
6. 重试：停掉模型后提交，回答仍在输入框且出现「重试这一轮」；恢复模型点重试成功进入下一轮。流中断则只重试出题。
7. 续答：离开页面后工作台出现「继续第 1 轮」，点回同一 session id，额度保持 0/2 不再变化。
8. 窄屏：容器宽度 390px 时 `grid-template-columns: 350px`（单列）、输入区 `position: sticky`。

**验证**

- `cd backend && python -m pytest` → **224 passed**。
- `python -m ruff check app tests` 通过。
- `cd frontend && node vue-tsc --noEmit` 通过；`vite build` 通过。
- 真实浏览器（假 OpenAI 兼容服务）走完：工作台开场 → SSE 题面 → 提示 → 三轮作答（评分/取证/进度）→ 跳过 → 断线重试 → 续答不扣额度 → 8 轮结束 → 窄屏单列。

**评审修正**

- 第一题改为延后到面试间流式出题；`create_session` 只在出题成功后扣额度，并补「失败开场不烧额度」用例。
- 过短回答由「换点」改为「原地停留」，前后端一致；SSE 不再发无意义的 `score.pending`。
- 工作台读取进行中场次时先结算静默/过期，避免出现「点进去就结束」的续答入口。
- 流内数据库访问改为生成器自己开 `Session`，不依赖请求依赖的生命周期；响应前先把 `SessionOut` / `TurnOut` 序列化好。
- 流式请求 401 时先换一次令牌再重试；`llm.stream` 补 token 用量与延迟日志。
- GLOSSARY 增加「提示」「跳过」词条；删掉引擎里不再使用的 `TurnState.hint_used`。
