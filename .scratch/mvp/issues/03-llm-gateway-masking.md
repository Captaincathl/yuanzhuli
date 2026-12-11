# 03: 模型出口与脱敏（首条通路：简历解析）

**What to build:** 粘贴一段简历文本，系统先脱敏再发给模型，解析出结构化字段后把真实值回填，用户在草稿里逐项修改并保存。这是全系统第一次把用户内容发出去，脱敏必须在这条通路上就成立，而不是以后补。

**Blocked by:** 02（简历档案要先存在）

**Status:** done

- [x] 出站请求中手机号、邮箱、身份证、银行卡被整体替换；姓名、公司、学校替换为带编号的占位符
- [x] 模型返回后占位符被正确回填，用户看到的草稿里是真实值
- [x] 占位符到真实值的映射只在单次请求内存活，不落库、不写文件、不跨请求泄漏
- [x] 业务代码无法绕过网关直连供应商：网关是唯一持有供应商凭据的地方
- [x] 模型超时或报错时返回可手动填写的空草稿，不阻塞用户保存
- [x] 解析结果字段可逐项编辑，保存后即成为该简历档案的结构化内容
- [x] 解析不把简历原文整段反复外发：同一份档案重复进入编辑不会重复调用

## Comments

**实现**

- 加密：`app/security/crypto.py`，AES-256-GCM（`版本 | nonce | 密文+tag`），主密钥只从 `MASTER_KEY`（base64 的 32 字节）读；密钥缺失/长度不对抛 `503 crypto_unconfigured`，不降级为明文。迁移 `0004_resume_secrets.py` 给 `resume_profiles` 加 `secrets_enc`；`0005_resume_parsed_source.py` 加 `parsed_text_hash`。
- 脱敏：`app/services/masking.py`。手机/邮箱/身份证/银行卡/薪资整体替换（薪资按 PRD「绝不外发」）；姓名靠「标签 / 简历开头几行 / 紧邻联系方式 / 一行式抬头」，公司学校靠「标签 / 后缀」，同值复用同一编号，多段消息共用一张编号表。项目名、技术栈保留。映射表是本次调用的返回值，下一次请求从 `[姓名_1]` 重新编号。
- 网关：`app/services/llm.py` 是唯一 `import openai`、唯一读 `settings.llm_api_key` 的模块。`complete()` 入参是原文，内部完成「脱敏 → 调用 → 回填」，`Reply.masked_input` / `Reply.masked_messages` 就是实际出站点，供 09 的「查看将发送内容」复用。日志只记 purpose / model / prompt hash / token / 耗时；供应商异常统一收成 `503 llm_unavailable`，不把供应商原文透给用户。
- 内容模型：`app/services/resume_content.py` 定义 v1 形状（基本信息 / 摘要 / 技能 / 项目 / 工作经历 / 教育），校验与截断上限集中在 `normalize_parsed`。**`parsed` 只写占位符，姓名/手机/邮箱/公司名/学校名的真实值加密进 `secrets_enc`**；读出时回填。未知字段丢弃、越界 422。复制档案同时复制 `secrets_enc` 与 `parsed_text_hash`。占位符编号复用 `masking.PlaceholderBook`，出站与落库只有一套编号实现。
- 解析编排：`app/services/resume_parse.py`。原文先加密落库再调用模型；成功就把草稿也落库（占位符 + `secrets_enc`）并记录原文 sha256（`parsed_text_hash`）。再次提交同一段原文直接命中缓存；换原文时**不清空**已有内容，模型失败不会静默抹掉用户保存过的结构化内容，但指纹对不上，下次仍会重新解析。模型超时、报错、返回非 JSON、返回空内容都降级成空白草稿（HTTP 200、`degraded: true` + 人话提示），用户手填后照常保存。
- API：`POST /api/resumes/parse`（`{resume_id, text}`，返回 `{parsed, masked_text, cached, degraded, error}`）；`PATCH /api/resumes/{id}` 接受 `parsed`，与手填走同一套校验/加密。列表与 PATCH 响应回填真实值（本人页面看完整值，符合 L2），`masked_text` 只含占位符。
- 前端：简历行新增「内容」（新建档案后自动打开）。弹窗先是粘贴原文 + 「解析为结构化草稿」，解析后可展开「将发送给模型的内容（已脱敏）」；基本信息 / 摘要 / 技能 / 项目 / 工作经历 / 教育逐项可编辑、可增删，保存写回档案。模型不可用时顶部标红提示，表单仍可填可存。
- 文档：ADR-0008（单一出口、请求级映射、`secrets_enc` 与请求映射的区别、降级与缓存语义）；DOMAIN-MODEL 新增 I16、`secrets_enc` 列与 §7 改写；GLOSSARY 增加「结构化内容 / 解析草稿 / 占位符 / 脱敏映射」。

**验收对照**

1. 整体替换 + 编号占位符：`tests/test_masking.py`（含 `13800138000`/邮箱/身份证/银行卡、姓名/公司/学校、同值复用编号、跨请求重新编号）。
2. 回填真实值：`tests/test_llm_gateway.py` 与 `tests/test_resume_parse_api.py`（假供应商返回占位符，API 返回真实姓名/手机/公司）。
3. 映射不落库：`tests/test_resume_parse.py::test_the_request_mapping_is_never_written_to_the_database` 断言 `parsed` 只有占位符、`secrets_enc` 不含明文；请求级映射表没有持久化位置。`secrets_enc` 是档案内容的静态保险柜（加密的 `占位符 -> 真实值`），与 I9 说的请求级映射是两回事，DOMAIN-MODEL §7 已写明。
4. 无法绕过网关：`test_only_the_gateway_can_reach_the_provider_sdk_or_read_the_key` 扫描 `app/`，`llm.py`/`config.py` 之外出现 `openai` 或 `settings.llm_api_key` 即失败。
5. 失败降级：服务与 HTTP 两层各有用例，超时后返回空草稿且随后 PATCH 成功。
6. 逐项编辑保存：PATCH 后 `GET /api/resumes` 回读一致；DB 里仍是占位符 + 密文。
7. 不重复外发：同一 `resume_id` + 同一原文第二次解析命中缓存，假供应商只被调用 1 次；打开编辑走的是已存草稿。

**验证**

- `cd backend && python -m pytest` → **111 passed**（本票新增 crypto 5、masking 17、gateway 6、content 10、parse 15、parse API 8、迁移列 1）。
- `python -m ruff check app tests` 通过。
- 前端 `vue-tsc --noEmit`、`vite build` 通过（`dist` 已重新构建）。
- 浏览器手测（`http://127.0.0.1:8000/resumes`，demo@example.com）：打开「后端版 → 内容」→ 粘贴含姓名/手机/邮箱/身份证/银行卡/薪资/公司/学校的原文 → 解析返回「模型服务未配置，可以先手动填写」（本机未配 key，走降级路径）→「将发送给模型的内容」显示 `[姓名_1] [手机_1] [邮箱_1] [身份证_1] [银行卡_1] [薪资_1] [薪资_2] [公司_1] [学校_1]`，公司两处引用复用 `[公司_1]`；「张三，男，28岁」的一行式抬头也被替换，`3-5 年` 原样保留 → 手动填基本信息/技能/项目并保存 → 列表变「已有内容」→ 重新打开弹窗直接看到真实值，未触发模型调用。
- 数据库直查（`alembic current` = `0005`）：`parsed` 含 `[姓名_1]`/`[手机_1]`、不含 `张三`/`13800138000`；`raw_text_enc` 不含明文手机号与薪资；`secrets_enc` 解密后是 3 条占位符映射（原文换过但解析失败时，旧 `parsed` 保留、`parsed_text_hash` 为空，下次仍会重新解析）。
- `POST /api/resumes/parse` 未配置 key 时返回 200 `degraded: true`，不是 5xx。

**评审修正**

- 薪资按 PRD「绝不外发」补了脱敏：带标签的「期望薪资：30-40K」与裸区间「25万-35万」都换成 `[薪资_n]`；「3-5 年」不误伤。
- 姓名识别补了两种常见版式：「个人简历 / 张三」跳过标题后继续认名字；「张三，男，25岁，138…」一行式抬头也能抓到。
- 换原文解析失败时不再清空已保存内容：新增 `parsed_text_hash`（迁移 `0005`）记录草稿来自哪一版原文，失败保留旧内容但指纹对不上，下次仍会重新解析，不会拿旧草稿冒充缓存。
- 学校也进入 `secrets_enc`（姓名/手机/邮箱/公司名/学校统一占位符化），I16 与 §7 同步；身份证/银行卡/薪资不进入 v1 的 `parsed`，只在原文密文与出站替换里处理。
- 占位符编号抽成 `masking.PlaceholderBook`，出站脱敏与内容保险柜共用一套实现；`Reply.masked_input` 取代 `masked_messages[-1]` 的下标假设；`_out` 改回 `model_validate(row)` 再覆盖 `parsed`，新增字段不会静默丢失。
- 仍推迟：L2 的界面打星（本人页面按 PRD 可看完整值，设置页与展示脱敏属 09）、`store=false` 等供应商留存参数（OpenAI 兼容实现参差，见 ADR-0008）、设置页「查看将发送内容」（09）。「唯一出口」是代码约束 + 扫描测试，不是进程级沙箱；业务代码若绕过 SDK 直接发 HTTP，测试只能拦常见写法。

**后续 / 推迟**

- 本机没有 `LLM_API_KEY`，真实模型质量未在浏览器里验证；假适配器覆盖了出站脱敏、回填、缓存与降级，接入 key 后无需改代码。
- JD 截图识别（04）复用同一网关；`llm_vision_model` 仍为空，前端「上传截图」入口未开。
- 公司名脱敏开关、查看将发送内容的设置页（09）直接复用 `complete(mask_companies=...)` 与 `Reply.masked_messages`。
- `llm_usage_log` 表未接：本票只写结构化日志；成本统计等有额度需求时再落库。
- 规则式姓名识别做不到 NER 水平，已按「宁可多藏」取舍，文档与 ADR 里写明边界。
