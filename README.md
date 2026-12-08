# 冻组 Freezegrip

进程组挂起 / 解冻控制台（系统与底层 · 操作系统/内核）。

- 前端 http://127.0.0.1:9300
- API http://127.0.0.1:14300

```bash
docker compose up -d --build
```

## task-b1：冻态新写袋的两档口（write-hold-yi / write-hold-jia）

组册乙（`grp-beta`）已冻、对 `task-b1` 新发写袋 `write-hold-yi`（128B）后，
冻后写口（在途写页入口 `POST /api/组/{group_id}/在途写`）按唯一听法口
`policy.write_fate`（`GET/POST /api/冻后写口`、`PUT /api/策略`、前端「听法钉」
与「在途写」页拨档）**严格二选一**分派，两档互斥、不并行、不串账：

| 拨档 | 接线包 | 冻态新写命运 | `tasks.writes_held` | 解冻手 |
| --- | --- | --- | --- | --- |
| `挂起保留`（mode=keep） | [`write_hold_buffer/`](write_hold_buffer/) | 200，`inflight_writes=挂起保留` + `hold_bags=保留待解冻` | 该任务恰好 +1，可逐条对到缓冲档 | 逐条转 `解冻写出`、held -1、写事记 |
| `挂起拒写`（mode=reject） | [`write_reject_gate/`](write_reject_gate/) | **409**，拒码 `FROZEN_WRITE_REJECTED`，`inflight=已拒绝` + `reject_bags` 留痕 | **不因本笔增加** | 拒档不动，**解冻后不补写** |

未冻组的写不受拨档影响，一律直写 `已写出`，不进两档账、不动 held。

拨到对面后冻甲（`grp-alpha`）发 `write-hold-jia`（128B），命运必须对调：
keep 档下甲袋保留并在解冻后写出；reject 档下甲袋当场拒写且解冻不补写。

五处并对（`GET /api/合缝` 与各脚本均校验）：在途写 `inflight_writes`、
任务表 `tasks.writes_held`、解冻手 `thaw_group` 冲刷结果、事记卷 `events`、
冻组合缝 `verify()`（含两档账与在途写/任务归属的一致性）。

### 验收脚本（退出码非零即不收）

每个脚本默认自托管**独立临时库**的 API（自动发现 `/workspace/.venv` 等带
fastapi/uvicorn 的解释器），互不串扰；也可用 `FREEZEGRIP_API=http://127.0.0.1:14300`
打常驻栈。

```bash
bash run_task_b1_checks.sh                      # 六个脚本全跑，任一失败即非零
python3 keep_for_thaw_flush.py                  # 乙 write-hold-yi 保留→解冻写出 + 拨对面拒甲 write-hold-jia
python3 reject_write_now.py                     # 乙 write-hold-yi 当场拒写→解冻不补 + 拨对面留甲 write-hold-jia
python3 unfrozen_write_ok.py                    # 未冻对照（口在 reject 也直写）
python3 peer_held_safe.py                       # 甲 held 在乙主袋前后各抄，邻组不被带走
python3 two_writes_same_freeze.py               # 同冻态并发两笔，同档同命运（keep/reject 两轮）
python3 fixtures/die_api_mid_write.py           # 写确认未落时 SIGKILL 杀 API 再起，事务回滚、禁半截 held
```

崩溃夹具通过 `FREEZEGRIP_MIDWRITE_HOOK=1`（可配 `FREEZEGRIP_MIDWRITE_BAG`
只卡目标袋、`FREEZEGRIP_MIDWRITE_MARKER`  marker 路径）在保留事务 DML 后、
提交前确定性卡点；夹具据此杀进程并验证重启后回滚可读、同袋号重试干净入账。

### 目录与接线

- `backend/app/services/freeze.py`：冻态写口唯一分派 + 解冻冲刷 + 五处合缝；
- `backend/app/routers/api.py`：写袋号 `bag_id`、409 拒写契约、`/api/冻后写口`
  拨档、`/api/写袋/缓冲`、`/api/写袋/拒档`；
- `backend/app/db.py`：`hold_bags` / `reject_bags` 表与 `inflight_writes`
  的 `bag_id/fate/reject_code` 平滑迁移、写袋号唯一索引、busy_timeout；
- `write_hold_buffer/`、`write_reject_gate/`：两个真实处理包（仅标准库，
  在调用方事务内执行），由 `backend/app/__init__.py` 把仓库根加入 `sys.path`，
  Docker 构建（`docker-compose.yml` 以仓库根为 context、`backend/Dockerfile`
  复制两包）同样接线。
