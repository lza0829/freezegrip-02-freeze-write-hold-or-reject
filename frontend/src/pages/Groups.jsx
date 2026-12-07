import { useEffect, useState } from "react";
import { api } from "../api";

export default function Groups() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  useEffect(() => {
    api.groups().then(setRows).catch((e) => setErr(e.message));
  }, []);
  return (
    <div className="card">
      <h2>组册</h2>
      <table>
        <thead>
          <tr>
            <th>组号</th>
            <th>名称</th>
            <th>任务数</th>
            <th>冻态</th>
            <th>备注</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((g) => (
            <tr key={g.id}>
              <td>{g.id}</td>
              <td>{g.name}</td>
              <td>{g.task_count}</td>
              <td>
                <span className={`tag ${g.frozen ? "ice" : "ok"}`}>
                  {g.frozen ? "冻结" : "解冻"}
                </span>
              </td>
              <td>{g.note}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {err && <p className="err">{err}</p>}
    </div>
  );
}
