# 数据库用 SQLite，且必须单进程部署

产品第一形态是「本机自用、后期上云」的单人项目：目标 50 DAU、峰值 10 并发。在这个量级下 Postgres 带来的运维成本（独立进程、连接池、备份恢复、迁移窗口）远大于它解决的问题，因此选 SQLite，开启 WAL + `foreign_keys=ON` + `busy_timeout=5000`，并以 SQLAlchemy + Alembic 保证日后可平滑迁到 Postgres。

代价是**必须单进程运行**：SQLite 的写入锁是按库文件的，多 worker 会互相撞 `database is locked`；APScheduler 也必须与它同进程，否则定时任务会重复执行。这条约束写进了 `AGENTS.md` 的铁律一，因为它是那种「看起来能跑，跑起来偶发 500」的坑。

**Considered options:** Postgres（先上重炮，迁移成本前置）、MySQL（同样需要独立服务）、纯文件 JSON（放弃查询与事务）。

**Consequences:** 不能水平扩容；写操作必须短事务；备份用 `VACUUM INTO` 定时落到 `data/backups/`。真要扩容时，换 `database_url` 并重跑迁移即可，业务代码不动。
