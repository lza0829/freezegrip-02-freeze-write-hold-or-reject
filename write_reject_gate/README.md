# write_reject_gate（当场拒写档 / reject）

task-b1 冻态写口两档中的 **当场拒写** 档。

## 何时接入

听法钉拨到 `挂起拒写`（或 `POST /api/冻后写口/拨档 {"mode":"reject"}`）时，
已冻组的新写袋经 `POST /api/组/{group_id}/在途写` 进入
`app.services.freeze.inject_write`，唯一分派到本包
`reject_frozen_write(con, ...)`。

## 一笔拒写的落账（同一事务，提交后才回 409）

- HTTP 响应：`409 Conflict`，扁平 JSON 含
  `code = "FROZEN_WRITE_REJECTED"`、`bag_id`、`group_id`、`task_id`、`bytes`；
- `inflight_writes`：一行 `status=已拒绝`、`bag_id`、`fate=reject`、
  `reject_code=FROZEN_WRITE_REJECTED`（在途写页可见拒写码）；
- `reject_bags`（本拒档）：一行拒档凭据，含拒码与原因；
- `events`：`kind=写袋拒写`，详情含袋号、拒码、held 现值；
- **`tasks.writes_held` 不变**，`hold_bags` 无本袋。

拒写记录在事务提交后才由路由返回 409，因此客户端收到拒写时，拒档已经
可读；反之进程在提交前被杀则整笔回滚，不会留下拒档半截记录。

## 解冻后

`thaw_group` 只冲刷 `write_hold_buffer` 的保留档；拒档保持 `已拒绝`，
不产生 `解冻写出`，即「解冻后不得补写」。解冻事记会注明本组拒档笔数。

## 与保留档的边界

拨到对面 `挂起保留` 时分派进入 `write_hold_buffer`，本包不被调用。
同一听法下并发两笔新写必须同档同命运，不得一留一拒。
