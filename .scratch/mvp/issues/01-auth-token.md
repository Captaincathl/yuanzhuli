# 01: 邮箱验证码登录与令牌

**What to build:** 打开站点输入邮箱，收到 6 位验证码后进入工作台；7 天内回到站点免登录；点登出后当前设备立刻失效，其他设备不受影响。开发环境不接外部邮件服务也能整条跑通。

**Blocked by:** None (can start immediately)

**Status:** done

- [x] 新邮箱首次验证即建账号，同一邮箱复用同一账号
- [x] 验证码 5 分钟过期、一次性消费、连错 5 次作废、同邮箱 60 秒内只能发一次
- [x] 刷新令牌每次刷新都轮换；已被替换的旧令牌再次出现时，整条链作废并要求重新登录
- [x] 未登录访问工作台被引导回登录页；登出后当前设备后续请求全部 401
- [x] 发信走一个可替换的端口，开发适配器只写服务端日志
- [x] 数据库迁移可重复执行，`upgrade head` 后 4 张认证相关表就位

## Comments

**实现**

- 后端：`app/models/auth.py`（users / login_codes / refresh_tokens / identities，字段与服务端默认值对齐 DOMAIN-MODEL）、Alembic 首个迁移 `backend/migrations/versions/0001_auth_tables.py`，启动即 `upgrade head`；`app/services/auth.py` 负责验证码与令牌，`app/services/email.py` 是发信端口（`log` 适配器写服务端日志）；路由 `POST /api/auth/{code,verify,refresh,logout}`、`GET /api/auth/me`。
- 前端：登录页（Element Plus 输入 + 纸感版式，邮箱 → 6 位码 → 工作台）、工作台壳、路由守卫；refresh token 落 localStorage，access token 也共享一份，并用 Web Locks 串行化跨标签页刷新，避免两个标签页拿同一枚旧令牌刷新触发「重放检测」把用户误踢下线。
- **与 ADR-0005 的一处偏离**：access token 带 `sid` 指向刷新链，受保护请求校验链仍有效，所以「登出后当前设备 401」是立刻生效而不是 30 分钟窗口。理由与代价见 `docs/adr/0007-session-bound-access-token.md`；spec 的 Out of Scope 已同步。
- 验证码 60 秒间隔直接看 `login_codes.created_at`，没有新增计数表；开发环境把验证码回显为 `debug_code`（仅 `DEBUG=true` + `EMAIL_BACKEND=log`），真实发信适配器只写日志。
- 工单外的两处必要补齐：错误信封统一（`AuthError` 与 422 校验错误都返回 `{code, message}`，前端才能给出人话），以及生产形态下 history 路由的 SPA 回退（刷新 `/login` 不再 404）。

**验证**

- `cd backend && python -m pytest` → 26 passed（迁移 2、验证码 8、令牌 7、HTTP 9）。
- `vue-tsc --noEmit` 与 `vite build` 通过（登录页已使用 Element Plus 输入组件）。
- 浏览器手测：`/` 被导向 `/login`；邮箱 → 验证码 → 工作台；刷新页面免登录；新标签页共享登录态；access token 被换掉后自动用 refresh 恢复；登出后两台标签页都回到登录页；登出前的 access token 访问 `/api/auth/me` 返回 401。
