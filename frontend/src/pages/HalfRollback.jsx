import { useEffect, useState } from "react";
import { api } from "../api";

export default function HalfRollback() {
  const [pol, setPol] = useState(null);
  useEffect(() => {
    api.policy().then(setPol);
  }, []);
  return (
    <div className="card">
      <h2>半截回卷</h2>
      <p className="muted">
        挂起动作做到一半未确认时，听法钉上的「半截挂起回卷」决定是否整笔退回冻态钉。当前：
        {pol ? (pol.half_freeze_rollback ? "开启回卷" : "不回卷留半截") : "读取中…"}
      </p>
      <p className="muted">出题后在此页补半截失败演练入口；底座先钉听法可见。</p>
    </div>
  );
}
