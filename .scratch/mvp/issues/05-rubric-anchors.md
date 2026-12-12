# 05: 评分锚点 v1 落库

**What to build:** 把「三维 × 1–5 分」共 15 条行为锚点作为 v1 写进库里，会话创建时挂到 v1 上；v1 发布后不可修改，要改只能新增版本。这是评分可解释性的前提——不是代码任务，是产品内容任务加一条读取通路。

**Blocked by:** None (can start immediately)

**Status:** done

- [x] v1 覆盖项目深度 / 技术准确性 / 表达结构三个维度，每维 1–5 共 5 条，每条一句行为描述
- [x] 同一版本、同一维度、同一分数重复插入被数据库拒绝
- [x] 已发布版本的锚点不可更新、不可删除（应用层直接拒绝，不依赖数据库）
- [x] 能读取「当前生效版本」及其全部锚点，供评分与会话绑定使用
- [x] 新建版本不影响已有会话：老会话仍指向它创建时的版本

## Comments

**做了什么**

- **内容进 Git，一版一个文件**：`backend/app/rubrics/v1.json` 存 15 条锚点（维度 × 分数 × 一句话行为描述），文件里自带 `status`。新增一版 = 放一个 `v2.json` + 重启，`ensure_bundled()` 会把库里没有的版本按顺序播种，不改代码。
- **表结构**：`app/models/rubric.py` 的 `rubric_versions` / `rubric_anchors`，主键 `(version, dimension, score)` 让重复档位在数据库层被拒；时间戳与既有表一致用 `DateTime` + `datetime('now')`。
- **同时只有一个生效版本**：`rubric_versions(status) WHERE status='active'` 上的部分唯一索引。这条不是靠应用层「发布时顺手把旧的设成 retired」维持的——真有人绕过代码写库，数据库也会拒。
- **读写口** `app/services/rubric.py`：`publish()` 只 INSERT、`activate()` 把草稿转正（已 retired 的不许复活）、`current()` 取生效版本、`get()` 按版本号读（retired 也能读）、`require_scorable()` 拒绝 draft、`ensure_bundled()` 幂等播种。
- **只读靠 ORM 事件强制执行**：锚点的 `before_update` / `before_delete` 抛 `RubricImmutable`。**版本行也拦**——`before_delete` 只放行 `draft`，因为删一个已发布版本会经 `ON DELETE CASCADE` 静默清空它的 15 条锚点，老会话当场失去尺子。
- **启动时播种**：`lifespan` 里 `ensure_bundled(db)`，已在的版本原样跳过。
- **术语进 GLOSSARY**：评分版本 / 评分锚点；DOMAIN-MODEL 增补不变量 I18（同时只有一个 active 版本）。

**为什么锚点不写在 prompt 里**

写在 prompt 里，改一次 prompt 旧分数和新分数就不是同一把尺子，`scoring_version` 也退化成一个查不出当时标准的空标签。锚点落库 + 版本只读，「第 3 场比第 7 场低 0.8 分」才有意义。

**两处刻意的取舍**

- **draft 的锚点也不许改**：不变量只要求「发布后」不可改，这里更严——口径是整份文件读进来的，逐条改草稿只会让库里和 Git 里的内容分叉。草稿要改就整版删掉重发（`before_delete` 放行 draft）。
- **新版本自动接管**：`ensure_bundled()` 按文件里的 `status` 落库，`active` 会立刻退役旧版本。这是有意的：把 `v2.json` 提交进仓库、部署出去，就等于宣布改口径。新人新会话用 v2，在飞的 v1 会话读到的仍是 v1 原文。

**已知边界（不在本票范围）**

ORM 事件拦的是「用会话改数据」。直接 `db.execute(delete(...))` 的裸 SQL 绕过一切应用层守卫——那是调用方明说要绕过，不是本票要解决的问题；真要兜住得加 SQLite trigger。

**留给 06 / 08 的口子**

- `require_scorable(db, version)`：新会话开场时的校验点（不变量 I14）。
- `Rubric.anchor(dimension, score)`：评分 prompt 取那一档的原文，不用自己拼字符串。
- `DIMENSION_LABELS`：三个维度的中文表头，报告与侧栏共用一份，避免两份翻译。

**验证**

- `cd backend && python -m pytest` → 全量通过（播种、幂等、新增内置版本、重复档位被拒、active 唯一性被拒、清单缺档/重档/越界/未知状态被拒、锚点改与删被拒、已发布版本不可删、草稿可删、draft 不可评分、activate 转正与拒绝复活、新版本不动老版本）。
- 空库连起两次：`0001 → 0007` 只跑一次，v1 锚点只播一次，`/api/health` 200。

**合入记录**

- 2026-12-11 首次合入（`b06df2f`），随后被 `88a6155` 回滚：当时的顺序是先合 05，但 02/03/04 还没落地，档案与脱敏的字段定义会反过来改评分要用的快照结构。回滚时保留了 tag `05-rubric-v1` 与分支 `rubric-v1`（`fbb1dad`）。
- 2026-12-12 以反向 revert 重新合入：代码原样回来，迁移顺延为 `0007_rubric_tables.py`（`down_revision = "0006"`；`0002` 号在回滚时被 `0003_resume_profiles` 顶掉，不再复用）。`lifespan` 仍是 `upgrade_head()` + `ensure_bundled()`，测试用主线的临时文件库 fixture，两张 rubric 表已加进 `_clean_tables`。
