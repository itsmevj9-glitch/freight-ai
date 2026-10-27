import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import api from "../api";

const fmt = (d) =>
  new Date(d).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

export default function ShipmentDetail() {
  const { id } = useParams();
  const [s, setS] = useState(null);
  const [error, setError] = useState("");
  const isAdmin = localStorage.getItem("role") === "admin";

  const load = () =>
    api
      .get(`shipments/${id}/`)
      .then((r) => setS(r.data))
      .catch(() => setError("Shipment not found"));
  useEffect(() => {
    load();
  }, [id]);

  const complete = async (mid) => {
    await api.post(`shipments/${id}/milestones/${mid}/complete/`);
    load();
  };

  if (error)
    return (
      <div className="page">
        <div className="error-box">{error}</div>
      </div>
    );
  if (!s) return <div className="page">Loading...</div>;

  const p = s.prediction;
  const nextPending = s.milestones.find((m) => !m.actual_at);

  return (
    <div className="page">
      <div className="row-between">
        <h2>{s.shipment_id}</h2>
        <span className={`tag status-${s.status}`}>
          {s.status.replace("_", " ")}
        </span>
      </div>

      <div className="card">
        <div className="info-grid">
          <div>
            <span className="muted">Route</span>
            <b>
              {s.origin} → {s.destination}
            </b>
          </div>
          <div>
            <span className="muted">Cargo</span>
            <b style={{ textTransform: "capitalize" }}>{s.cargo_type}</b>
          </div>
          <div>
            <span className="muted">Weight</span>
            <b>{s.weight_kg} kg</b>
          </div>
          <div>
            <span className="muted">Planned transit</span>
            <b>{s.planned_transit_hours} h</b>
          </div>
          <div>
            <span className="muted">Estimated cost</span>
            <b>₹{s.estimated_cost}</b>
          </div>
          <div>
            <span className="muted">Booked</span>
            <b>{fmt(s.created_at)}</b>
          </div>
        </div>
        {s.description && (
          <p className="muted" style={{ marginTop: 14 }}>
            {s.description}
          </p>
        )}
      </div>

      {p && (
        <div className="card">
          <h3>AI delay prediction</h3>
          <p className="muted">
            Probability that this shipment arrives more than 6 hours late
          </p>
          <div className="risk-meter">
            <div
              className={`risk-fill risk-${p.risk_level}`}
              style={{ width: `${Math.round(p.delay_probability * 100)}%` }}
            />
          </div>
          <p>
            <b>{Math.round(p.delay_probability * 100)}%</b> · {p.risk_level}{" "}
            risk · current lag {p.lag_hours} h · model: {p.model_name}
          </p>
        </div>
      )}

      <div className="card">
        <h3>Tracking timeline</h3>
        <ol className="timeline">
          {s.milestones.map((m) => {
            const state = m.actual_at
              ? "done"
              : m.is_overdue
                ? "late"
                : m.id === nextPending?.id
                  ? "current"
                  : "";
            return (
              <li key={m.id} className={`tl-item ${state}`}>
                <div className="tl-dot" />
                <div className="tl-body">
                  <div className="tl-title">
                    <b style={{ textTransform: "capitalize" }}>
                      {m.name.replace("_", " ")}
                    </b>
                    {m.is_overdue && (
                      <span className="tag tag-danger">OVERDUE</span>
                    )}
                  </div>
                  <div className="muted">Expected {fmt(m.expected_at)}</div>
                  {m.actual_at && (
                    <div className="muted">
                      Done {fmt(m.actual_at)} ({m.delay_hours > 0 ? "+" : ""}
                      {m.delay_hours} h vs plan)
                    </div>
                  )}
                  {!m.actual_at && isAdmin && (
                    <button
                      className="btn btn-primary btn-sm"
                      onClick={() => complete(m.id)}
                    >
                      Mark complete
                    </button>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      </div>
    </div>
  );
}
