import { useEffect, useState } from "react";
import { api } from "../api";

export default function Writes() {
  const [groups, setGroups] = useState([]);
  const [tasks, setTasks] = useState([]);
  const [gid, setGid] = useState("grp-beta");
  const [tid, setTid] = useState("task-b1");
  const [bagId, setBagId] = useState("write-hold-yi");
  const [bytes, setBytes] = useState(128);
  const [dial, setDial] = useState(null);
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");
  const reload = () => api.writes(gid).then(setRows).catch((e) => setErr(e.message));
  const reloadDial = () =>
    fetch(`/api/冻后写口`)
      .then((r) => r.json())
      .then(setDial)
      .catch(() => {});
  useEffect(() => {
    api.groups().then(setGroups);
    reloadDial();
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
      await api.write(gid, {
        task_id: tid,
        bytes: Number(bytes),
        bag_id: bagId.trim() || null,
      });
      reload();
    } catch (e) {
      setErr(e.message);
      reload();
    }
  };
  return (
    <div className="card">
      <h2>在途写 · 冻后写口</h2>
      <p className="muted">
        写袋号是一笔写的身份（如 write-hold-yi，128B）。组冻结后，本口按
        「听法钉」的拨档分流：
        {dial ? (
          dial.mode === "reject" ? (
            <span className="tag bad">
              当前拨在 {dial.dial} → write_reject_gate 当场拒写（码 {dial.reject_code}）
            </span>
          ) : (
            <span className="tag ok">
              当前拨在 {dial.dial} → write_hold_buffer 保留待解冻，解冻呈写出
            </span>
          )
        ) : (
          <span className="tag">听法读取中…</span>
        )}
      </p>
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
        <input
          type="text"
          value={bagId}
          placeholder="写袋号（可空，服务端生成）"
          onChange={(e) => setBagId(e.target.value)}
          style={{ minWidth: 180 }}
        />
        <input type="number" value={bytes} onChange={(e) => setBytes(e.target.value)} />
        <button type="button" onClick={run}>
          发起在途写
        </button>
      </div>
      <table>
        <thead>
          <tr>
            <th>写袋</th>
            <th>任务</th>
            <th>字节</th>
            <th>状态</th>
            <th>拒写码</th>
            <th>时间</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>{r.bag_id || <span className="muted">—</span>}</td>
              <td>{r.task_id}</td>
              <td>{r.bytes}</td>
              <td>
                <span
                  className={`tag ${
                    r.status === "已拒绝"
                      ? "bad"
                      : r.status === "解冻写出"
                        ? "ok"
                        : r.status === "挂起保留"
                          ? "ice"
                          : "ok"
                  }`}
                >
                  {r.status}
                </span>
              </td>
              <td>{r.reject_code || <span className="muted">—</span>}</td>
              <td>{r.at}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {err && <p className="err">{err}</p>}
    </div>
  );
}
