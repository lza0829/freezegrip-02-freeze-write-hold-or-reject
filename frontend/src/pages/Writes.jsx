import { useEffect, useState } from "react";
import { api } from "../api";

export default function Writes() {
  const [groups, setGroups] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [gid, setGid] = useState("grp-alpha");
  const [tid, setTid] = useState("task-a2");
  const [bytes, setBytes] = useState(128);
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  const reload = () => api.writes(gid).then(setRows).catch((e) => setErr(e.message));
  useEffect(() => {
    api.groups().then(setGroups);
  }, []);
  useEffect(() => {
    api.tasks(gid).then((t) => {
      setTasks(t);
      if (t[0]) setTid(t[0].id);
    });
    reload();
  }, [gid]);
  const run = async () => {
    setErr("");
    try {
      await api.write(gid, { task_id: tid, bytes: Number(bytes) });
      reload();
    } catch (e) {
      setErr(e.message);
    }
  };
  return (
    <div className="card">
      <h2>在途写</h2>
      <div className="row">
        <select value={gid} onChange={(e) => setGid(e.target.value)}>
          {groups.map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </select>
        <select value={tid} onChange={(e) => setTid(e.target.value)}>
          {tasks.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </select>
        <input type="number" value={bytes} onChange={(e) => setBytes(e.target.value)} />
        <button type="button" onClick={run}>
          发起在途写
        </button>
      </div>
      <table>
        <thead>
          <tr>
            <th>任务</th>
            <th>字节</th>
            <th>状态</th>
            <th>时间</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>{r.task_id}</td>
              <td>{r.bytes}</td>
              <td>{r.status}</td>
              <td>{r.at}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {err && <p className="err">{err}</p>}
    </div>
  );
}
