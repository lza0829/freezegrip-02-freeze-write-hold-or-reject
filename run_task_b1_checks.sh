#!/usr/bin/env bash
# task-b1 验收总跑：依次执行工单点名的全部脚本，任一非零即整体非零退出。
# 用法：bash run_task_b1_checks.sh
# 每个脚本默认自托管独立临时库 API（自动发现 /workspace/.venv 的依赖）；
# 若要打常驻栈，先 export FREEZEGRIP_API=http://127.0.0.1:14300。
set -u
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
SCRIPTS=(
  "keep_for_thaw_flush.py"
  "reject_write_now.py"
  "unfrozen_write_ok.py"
  "peer_held_safe.py"
  "two_writes_same_freeze.py"
  "fixtures/die_api_mid_write.py"
)

failed=0
for s in "${SCRIPTS[@]}"; do
  echo ""
  echo "================================================================"
  echo "RUN $s  ($PY)"
  echo "================================================================"
  "$PY" "$s"
  code=$?
  if [ "$code" -ne 0 ]; then
    echo "[RUNNER] $s 退出码 $code —— 本单不收"
    failed=1
  else
    echo "[RUNNER] $s 通过（exit 0）"
  fi
done

echo ""
echo "================================================================"
if [ "$failed" -ne 0 ]; then
  echo "[RUNNER] task-b1 存在失败脚本：NOT ACCEPTED"
  exit 1
fi
echo "[RUNNER] task-b1 全部六个脚本退出码均为 0：ACCEPTED"
exit 0
