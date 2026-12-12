# 04: 岗位档案（建档、状态、上限）

**What to build:** 在「岗位档案」页保存最多 10 个目标岗位，每个都有公司、岗位名、JD 文本、关键词和状态（待投 / 已投 / 面试中）；建第 11 个时被拦住。

**Blocked by:** 02（复用同一套档案列表与上限机制，避免两套写法）

**Status:** done

- [x] 建第 11 个返回 `409 limit_exceeded`，提示可操作
- [x] 状态可在待投 / 已投 / 面试中之间切换，列表上可见
- [x] 关键词以标签形式展示，来自解析结果或手动填写
- [x] 软删除后不再占名额且不出现在选择列表里
- [x] 列表显示公司、岗位名、状态、更新时间

## Comments

**实现**

- 数据：`job_profiles`（迁移 `0006_job_profiles.py`），字段 `company_enc` / `title` / `source` / `status` / `jd_text_enc` / `jd_parsed` / `deleted_at` / `created_at` / `updated_at`；`(user_id) WHERE deleted_at IS NULL` 索引。DOMAIN-MODEL 的 DDL 同步补了 `jd_text_enc` 与 `updated_at`（票面要求显示更新时间、可编辑 JD 原文）。
- 服务 `app/services/jobs.py`：列表 / 建档 / 编辑 / 状态流转 / 软删除。上限直接复用 `active_count_subquery` + `INSERT … SELECT … WHERE COUNT(*) < limit`，和简历只有一套写法；第 11 个返回 `409 limit_exceeded` 且带 `limit`。状态与来源在服务层校验，非法值 422 `invalid_job`。
- 加密：公司名进 `company_enc`、JD 原文进 `jd_text_enc`，均为 AES-256-GCM；`jd_parsed` 只有职责/要求/关键词，公司名在正文出现时替换为 `[公司]`，避免从 JSON 漏明文。读出时解密回填，密钥缺失/损坏时按空值降级而不 500。
- JD 解析：`app/services/job_parse.py` 走同一个模型网关（`llm.complete`），先把手机/邮箱/薪资/公司名替换成占位符，再发送脱敏后的 JD 文本；公司名回填后交给用户确认。模型超时/报错/坏 JSON/空结果都降级成空白草稿（HTTP 200 + `degraded`），用户手填公司/岗位/关键词后照常保存。模型返回的 JSON 读取抽到 `services/llm_json.py`，与简历解析共用。
- API：`GET/POST /api/jobs`、`PATCH/DELETE /api/jobs/{id}`、`POST /api/jobs/parse`；列表返回 `{items, limit, count}`，前端不硬编码 10。错误统一走 `{code, message}` 信封。
- 前端：`/jobs` 页（计数、上限横幅、列表、状态下拉、关键词标签、新建/编辑弹窗、删除确认）；「岗位档案」导航从禁用改为可用；简历页与工作台导航共用 `SiteNav`。弹窗里可粘贴 JD → 「解析 JD 为草稿」→ 查看脱敏后的出站内容 → 逐项修改公司/岗位/状态/关键词/职责/要求 → 保存。
- 验收取舍：PRD 的「JD 截图识别」不在本票验收项内，且本机 `llm_vision_model` 为空、还没有上传存储；本票先交付「粘贴 JD 文本 + 解析」，`source` 字段已留 `image`，等接入多模态与上传后再补截图入口。列表按 PRD 的「列表或卡片视图」选择列表。JD 解析结果缓存（按原文指纹）也一起推迟：进入编辑读的是已存内容、不会自动调用，只有用户主动点「解析 JD」才会重新外发。

**验证**

- `cd backend && python -m pytest` → **140 passed**（本票新增岗位服务 12、岗位 HTTP 12、JD 解析 4、迁移列 1）。
- `python -m ruff check app tests` 通过。
- 前端 `vue-tsc --noEmit`、`vite build` 通过。
- 浏览器手测（`http://127.0.0.1:8000/jobs`，demo@example.com）：
  - 空态显示「还没有岗位档案」与「建第一个岗位」；
  - 新建弹窗粘贴含公司/薪资/手机的 JD → 解析返回「模型服务未配置，可以先手动填写」（本机无 key，走降级）→ 脱敏预览为 `[公司_1]`、`[薪资_1]`、`[手机_1]`；
  - 手填公司/岗位/关键词/职责/要求并保存 → 列表出现「后端工程师 · 上海支付科技有限公司」、关键词标签、状态「已投」；
  - 行内状态下拉改为「面试中」→ 刷新后仍为「面试中」；更新时间随编辑变化。
- 数据库直查：`company_enc` 无公司名明文、`jd_text_enc` 无 JD 明文；`jd_parsed` 不含公司名；`alembic current` = `0006`。

**评审修正**

- 公司名脱敏加强：`jd_parsed` 里出现公司全名、去掉城市前缀的短名（「字节跳动」）或去掉「有限公司/科技」后的核心名，都会被替换成 `[公司]`，不只匹配完整字符串。
- `_decrypt` 不再吞掉 `CryptoConfigError`：主密钥缺失时读接口返回 503（与简历一致），只有密文坏/密钥换了才按空值降级；补了缺失主密钥的测试。
- 前端补了与后端一致的校验：职责/要求每条 ≤300 字、每类 ≤20 条，关键词每个 ≤30 字、≤20 个；textarea 上限调到 6000，不再允许输入必然 422 的内容。
- 「JD 原文不整段外发」的措辞改成事实：解析时发送的是脱敏后的 JD 文本（手机/邮箱/薪资/公司名替换），原文加密仅存本机。
- 页标题不再硬编码「十个目标」，改为「目标岗位，排队去面。」；上限只从接口读。

**后续 / 推迟**

- 截图识别、多模态解析与上传存储（等 `llm_vision_model` + uploads 通路）。
- 岗位复制、删除时「有 N 场面试引用」提示（等 06）。
- 首页「最近面试」与面试开始入口（06/07）。
- 05 重新合入的迁移号已顺延为 `0007`（`down_revision = "0006"`）。
