# write_hold_buffer（保留档 / keep）

task-b1 冻态写口两档中的 **保留待解冻** 档。

## 何时接入

听法钉（`PUT /api/策略` 的 `write_fate`，或 `POST /api/冻后写口/拨档 {"mode":"keep"}`）
拨到 `挂起保留` 时，已冻组的新写袋经唯一入口
`POST /api/组/{group_id}/在途写`（在途写页的冻后写口）进入
`app.services.freeze.inject_write`，由其**唯一分派**到本包
`keep_frozen_write(con, ...)`。

## 一笔保留写袋的落账（同一事务）

| 位置 | 记录 |
| --- | --- |
| `inflight_writes` | 一行，`status=挂起保留`、`bag_id=写袋号`、`fate=keep` |
| `hold_bags`（本包缓冲档） | 一行，`bag_id` 主键、`status=保留待解冻`、`bytes`、任务/组、`inflight_id` |
| `tasks.writes_held` | 该任务恰好 `+1`，可逐条对到 `hold_bags` |
| `events`（事记卷） | `kind=写袋保留`，详情含袋号、字节、上涨后计数 |

## 解冻

`thaw_group`（解冻手）在同一事务调用 `flush_group(group_id)`：

- `hold_bags.status → 已解冻写出`，记 `flushed_at`；
- 对应 `inflight_writes.status → 解冻写出`；
- `tasks.writes_held - 1`；
- 每条写一条 `kind=解冻写出` 事记。

## 崩溃语义

本包函数不自行 commit；所有 DML 与调用方事务同生共死。
`fixtures/die_api_mid_write.py` 在 DML 完成、提交前用 SIGKILL 杀 API，
重启后 SQLite 回滚未提交事务：缓冲档与 `writes_held` 均无半截上涨。

## 与拒写档的边界

拨到对面 `挂起拒写` 时，分派进入 `write_reject_gate`，本包不会被调用，
因此保留档与拒写档绝不串账；同一听法下并发两笔写袋命运必须一致。
