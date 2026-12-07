import { useEffect, useState } from "react";
import { api } from "../api";

export default function Signals() {
  const [groups, setGroups] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [gid, setGid] = useState("grp-alpha");
  const [tid, setTid] = useState("task-a1");
  const [sig, setSig] = useState("TERM");
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  const reload = () => api.signals(gid).then(setRows).catch((e) => setErr(e.message));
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
      await api.signal(gid, { task_id: tid, sig });
      reload();
    } catch (e) {
      setErr(e.message);
    }
  };
  return (
    <div className="card">
      <h2>信号积压</h2>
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
        <select value={sig} onChange={(e) => setSig(e.target.value)}>
          <option>TERM</option>
          <option>HUP</option>
          <option>USR1</option>
        </select>
        <button type="button" onClick={run}>
          投递信号
        </button>
      </div>
      <table>
        <thead>
          <tr>
            <th>任务</th>
            <th>信号</th>
            <th>状态</th>
            <th>时间</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>{r.task_id}</td>
              <td>{r.sig}</td>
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
