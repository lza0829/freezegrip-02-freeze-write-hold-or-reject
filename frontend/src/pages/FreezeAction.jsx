import { useEffect, useState } from "react";
import { api } from "../api";

export default function FreezeAction() {
  const [groups, setGroups] = useState([]);
  const [gid, setGid] = useState("grp-alpha");
  const [reason, setReason] = useState("运维挂起");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => {
    api.groups().then((g) => {
      setGroups(g);
      if (g[0]) setGid(g[0].id);
    });
  }, []);
  const run = async () => {
    setErr("");
    setMsg("");
    try {
      await api.freeze(gid, reason);
      setMsg(`${gid} 已挂起`);
    } catch (e) {
      setErr(e.message);
    }
  };
  return (
    <div className="card">
      <h2>挂起手</h2>
      <div className="row">
        <select value={gid} onChange={(e) => setGid(e.target.value)}>
          {groups.map((g) => (
            <option key={g.id} value={g.id}>
              {g.name}
            </option>
          ))}
        </select>
        <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="原因" />
        <button type="button" onClick={run}>
          挂起整组
        </button>
      </div>
      {msg && <p className="okmsg">{msg}</p>}
      {err && <p className="err">{err}</p>}
    </div>
  );
}
