import { useEffect, useState } from "react";
import { api } from "../api";

export default function Verify() {
  const [v, setV] = useState(null);
  const [err, setErr] = useState("");
  const load = () => api.verify().then(setV).catch((e) => setErr(e.message));
  useEffect(() => {
    load();
  }, []);
  return (
    <div className="card">
      <h2>冻组合缝</h2>
      <div className="row">
        <button type="button" onClick={load}>
          重核
        </button>
      </div>
      {v && (
        <>
          <p>
            合缝结果：
            <span className={`tag ${v.ok ? "ok" : "bad"}`}>{v.ok ? "一致" : "撕裂"}</span>
          </p>
          {v.issues?.length > 0 && (
            <ul>
              {v.issues.map((i) => (
                <li key={i}>{i}</li>
              ))}
            </ul>
          )}
        </>
      )}
      {err && <p className="err">{err}</p>}
    </div>
  );
}
