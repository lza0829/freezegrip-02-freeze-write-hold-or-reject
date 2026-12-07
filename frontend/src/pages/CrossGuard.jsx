import { useEffect, useState } from "react";
import { api } from "../api";

export default function CrossGuard() {
  const [pol, setPol] = useState(null);
  useEffect(() => {
    api.policy().then(setPol);
  }, []);
  return (
    <div className="card">
      <h2>跨组护栏</h2>
      <p className="muted">
        误选邻组任务发起挂起时，「跨组误冻挡」决定拒掉还是放行。当前：
        {pol ? (pol.cross_group_block ? "挡跨组" : "不挡") : "读取中…"}
      </p>
    </div>
  );
}
