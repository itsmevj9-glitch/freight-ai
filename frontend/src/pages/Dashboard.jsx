import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api from "../api";
import RiskBadge from "../components/RiskBadge";

export default function Dashboard() {
  const [d, setD] = useState(null);
  useEffect(() => {
    api.get("dashboard/").then((r) => setD(r.data));
  }, []);

  if (!d) return <div className="page">Loading...</div>;

  const maxCost = Math.max(...d.by_cargo.map((c) => c.avg_cost), 1);
  const stats = [
    ["Total shipments", d.stats.total, ""],
    ["Active", d.stats.active, ""],
    ["Completed", d.stats.completed, ""],
    ["Overdue", d.stats.overdue, "danger"],
    ["High delay risk", d.stats.high_risk, "danger"],
  ];

  

  return (
    <div className="page">
      <h2>Dashboard</h2>

      <div className="stat-grid">
        {stats.map(([label, value, cls]) => (
          <div className={`stat ${cls}`} key={label}>
            <div className="stat-value">{value}</div>
            <div className="stat-label">{label}</div>
          </div>
        ))}
      </div>

      <div className="card">
        <h3>Cost and transit time by cargo type</h3>
        <p className="muted">
          Average estimated cost (bar) and planned transit time
        </p>
        {d.by_cargo.length === 0 && <p className="muted">No shipments yet.</p>}
        {d.by_cargo.map((c) => (
          <div className="bar-row" key={c.cargo_type}>
            <span className="bar-label">
              {c.cargo_type} ({c.count})
            </span>
            <div className="bar-track">
              <div
                className="bar-fill"
                style={{ width: `${(c.avg_cost / maxCost) * 100}%` }}
              />
            </div>
            <span className="bar-value">
              ₹{Math.round(c.avg_cost)} · {Math.round(c.avg_hours)}h
            </span>
          </div>
        ))}
      </div>

      <div className="card">
        <h3>Recent shipments</h3>
        <table className="table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Route</th>
              <th>Status</th>
              <th>Cost</th>
              <th>Planned</th>
              <th>Delay risk</th>
              <th>Alert</th>
            </tr>
          </thead>
          <tbody>
            {d.recent.map((s) => (
              <tr key={s.id}>
                <td>
                  <Link to={`/shipments/${s.id}`}>{s.shipment_id}</Link>
                </td>
                <td>
                  {s.origin} → {s.destination}
                </td>
                <td>{s.status.replace("_", " ")}</td>
                <td>₹{s.estimated_cost}</td>
                <td>{s.planned_transit_hours}h</td>
                <td>
                  <RiskBadge p={s.prediction} />
                </td>
                <td>
                  {s.is_overdue ? (
                    <span className="tag tag-danger">Overdue</span>
                  ) : (
                    <span className="tag tag-ok">On track</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
