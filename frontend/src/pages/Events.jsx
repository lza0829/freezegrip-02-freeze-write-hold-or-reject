import { useEffect, useState } from "react";
import { api } from "../api";

export default function Events() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  const load = () => api.events().then(setRows).catch((e) => setErr(e.message));
  useEffect(() => {
    load();
  }, []);
  return (
    <div className="card">
      <h2>事记卷</h2>
      <div className="row">
        <button type="button" onClick={load}>
          刷新
        </button>
      </div>
      <table>
        <thead>
          <tr>
            <th>时间</th>
            <th>类</th>
            <th>详情</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>{r.at}</td>
              <td>{r.kind}</td>
              <td>{r.detail}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {err && <p className="err">{err}</p>}
    </div>
  );
}
