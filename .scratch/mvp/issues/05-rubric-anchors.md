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

- **内容进 Git，一版一个文件**：`backend/app/rubrics/v1.json` 存 15 条锚点（维度 × 分数 × 一句话行为描述）。改口径 = 新增 `v2.json`，不改代码、不写迁移脚本。`load_manifest()` 从打包资源读，文件名与内容里的 `version` 不一致会直接报错。
- **表结构与领域模型一致**：`app/models/rubric.py` 的 `rubric_versions` / `rubric_anchors`，主键 `(version, dimension, score)`——重复插入在数据库层被拒，不用应用层先查一次再插。
- **读写口** `app/services/rubric.py`：`publish()` 只 INSERT、`current()` 取生效版本、`get()` 按版本号读（retired 也能读）、`require_scorable()` 拒绝 draft、`seed_default()` 幂等播种。
- **「发布后只读」用 ORM 事件强制**：`RubricAnchor` 的 `before_update` / `before_delete` 直接抛 `RubricImmutable`。这条规则不能靠「没人会去改」维持，所以拒绝点放在最靠近数据库的地方。
- **启动时播种**：`lifespan` 里 `seed_default(db)`，已在则原样返回；开发期与测试都靠这一条保证 v1 就位。
- **同时只留一个生效版本**：发布新的 active 版本时旧版本转 `retired`，但旧版本的锚点一个字不动，`get('v1')` 仍返回 15 条原文。

**为什么锚点不写在 prompt 里**

写在 prompt 里，改一次 prompt 旧分数和新分数就不是同一把尺子了，`scoring_version` 也退化成一个查不出当时标准的空标签。锚点落库 + 版本只读，「第 3 场比第 7 场低 0.8 分」才有意义。

**留给 06 / 08 的口子**

- `require_scorable(db, version)`：新会话开场时的校验点（不变量 I14）。
- `Rubric.anchor(dimension, score)`：评分 prompt 取那一档的原文，不用自己拼字符串。
- `DIMENSION_LABELS`：三个维度的中文表头，报告与侧栏共用一份。

**验证**

- `cd backend && python -m pytest tests/test_rubric.py` → 15 passed（播种、幂等、重复档位被拒、清单缺档/重档/越界被拒、锚点改动与删除被拒、draft 不可评分、新版本不动老版本）。
- 在临时库上跑一遍启动流程：`/api/health` 正常；`rubric.current()` 返回 `v1 / active`，三维 × 5 档共 15 条，中文无乱码。

**待补（合到 main 时）**

本分支从 `cbba99d` 拉出，此时 01 的 Alembic 还未落地。合并后要补一条 revision 建这两张表，并把它从 `create_all` 里摘出去——迁移一旦成为唯一建表入口，`lifespan` 里的 `create_all` 就该删掉。
