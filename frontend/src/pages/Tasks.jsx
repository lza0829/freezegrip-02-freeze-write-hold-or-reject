import { useEffect, useState } from "react";
import { api } from "../api";

export default function Tasks() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  useEffect(() => {
    api.tasks().then(setRows).catch((e) => setErr(e.message));
  }, []);
  return (
    <div className="card">
      <h2>任务表</h2>
      <table>
        <thead>
          <tr>
            <th>任务</th>
            <th>所属组</th>
            <th>状态</th>
            <th>挂起写计数</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((t) => (
            <tr key={t.id}>
              <td>
                {t.name} <span className="tag">{t.id}</span>
              </td>
              <td>{t.group_id}</td>
              <td>
                <span className={`tag ${t.state === "冻结" ? "ice" : "ok"}`}>
                  {t.state}
                </span>
              </td>
              <td>{t.writes_held}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {err && <p className="err">{err}</p>}
    </div>
  );
}
