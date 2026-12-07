import { NavLink, Route, Routes } from "react-router-dom";
import Groups from "./pages/Groups";
import Tasks from "./pages/Tasks";
import FreezeState from "./pages/FreezeState";
import FreezeAction from "./pages/FreezeAction";
import ThawAction from "./pages/ThawAction";
import Signals from "./pages/Signals";
import Writes from "./pages/Writes";
import Policy from "./pages/Policy";
import HalfRollback from "./pages/HalfRollback";
import CrossGuard from "./pages/CrossGuard";
import Events from "./pages/Events";
import Verify from "./pages/Verify";

const NAV = [
  ["/", "组册"],
  ["/tasks", "任务表"],
  ["/freeze-state", "冻态钉"],
  ["/freeze", "挂起手"],
  ["/thaw", "解冻手"],
  ["/signals", "信号积压"],
  ["/writes", "在途写"],
  ["/policy", "听法钉"],
  ["/half", "半截回卷"],
  ["/cross", "跨组护栏"],
  ["/events", "事记卷"],
  ["/verify", "冻组合缝"],
];

export default function App() {
  return (
    <div className="shell">
      <header className="brandbar">
        <h1>冻组</h1>
        <p>整组挂起与解冻后，挂起窗里的信号与在途写命运要和冻态钉、任务表对得上。</p>
        <span className="ribbon" />
      </header>
      <div className="layout">
        <nav>
          {NAV.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"}>
              {label}
            </NavLink>
          ))}
        </nav>
        <main>
          <Routes>
            <Route path="/" element={<Groups />} />
            <Route path="/tasks" element={<Tasks />} />
            <Route path="/freeze-state" element={<FreezeState />} />
            <Route path="/freeze" element={<FreezeAction />} />
            <Route path="/thaw" element={<ThawAction />} />
            <Route path="/signals" element={<Signals />} />
            <Route path="/writes" element={<Writes />} />
            <Route path="/policy" element={<Policy />} />
            <Route path="/half" element={<HalfRollback />} />
            <Route path="/cross" element={<CrossGuard />} />
            <Route path="/events" element={<Events />} />
            <Route path="/verify" element={<Verify />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}
