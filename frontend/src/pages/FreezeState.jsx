import { useEffect, useState } from "react";
import { api } from "../api";

export default function FreezeState() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  const load = () => api.freezeStates().then(setRows).catch((e) => setErr(e.message));
  useEffect(() => {
    load();
  }, []);
  return (
    <div className="card">
      <h2>冻态钉</h2>
      <div className="row">
        <button type="button" onClick={load}>
          刷新
        </button>
      </div>
      <table>
        <thead>
          <tr>
            <th>组</th>
            <th>冻结</th>
            <th>自何时</th>
            <th>原因</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.group_id}>
              <td>{r.group_id}</td>
              <td>
                <span className={`tag ${r.frozen ? "ice" : "ok"}`}>
                  {r.frozen ? "是" : "否"}
                </span>
              </td>
              <td>{r.since || "—"}</td>
              <td>{r.reason || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {err && <p className="err">{err}</p>}
    </div>
  );
}
