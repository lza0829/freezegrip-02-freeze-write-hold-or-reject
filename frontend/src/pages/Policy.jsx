import { useEffect, useState } from "react";
import { api } from "../api";

export default function Policy() {
  const [pol, setPol] = useState(null);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => {
    api.policy().then(setPol).catch((e) => setErr(e.message));
  }, []);
  if (!pol) {
    return (
      <div className="card">
        <h2>听法钉</h2>
        {err && <p className="err">{err}</p>}
      </div>
    );
  }
  const save = async () => {
    setErr("");
    setMsg("");
    try {
      const next = await api.savePolicy({
        signal_fate: pol.signal_fate,
        write_fate: pol.write_fate,
        half_freeze_rollback: !!pol.half_freeze_rollback,
        cross_group_block: !!pol.cross_group_block,
      });
      setPol(next);
      setMsg("已保存");
    } catch (e) {
      setErr(e.message);
    }
  };
  return (
    <div className="card">
      <h2>听法钉</h2>
      <div className="row">
        <label>
          挂起窗信号
          <select
            value={pol.signal_fate}
            onChange={(e) => setPol({ ...pol, signal_fate: e.target.value })}
          >
            <option>积压待解冻</option>
            <option>挂起丢弃</option>
          </select>
        </label>
        <label>
          挂起窗在途写
          <select
            value={pol.write_fate}
            onChange={(e) => setPol({ ...pol, write_fate: e.target.value })}
          >
            <option>挂起保留</option>
            <option>挂起拒写</option>
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={!!pol.half_freeze_rollback}
            onChange={(e) =>
              setPol({ ...pol, half_freeze_rollback: e.target.checked ? 1 : 0 })
            }
          />
          半截挂起回卷
        </label>
        <label>
          <input
            type="checkbox"
            checked={!!pol.cross_group_block}
            onChange={(e) =>
              setPol({ ...pol, cross_group_block: e.target.checked ? 1 : 0 })
            }
          />
          跨组误冻挡
        </label>
        <button type="button" onClick={save}>
          保存听法
        </button>
      </div>
      {msg && <p className="okmsg">{msg}</p>}
      {err && <p className="err">{err}</p>}
    </div>
  );
}
