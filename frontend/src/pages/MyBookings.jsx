import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api from "../api";
import useSessionState from "../hooks/useSessionState";
import StatusBadge from "../components/StatusBadge";
import { apiError, dateOnly, money, tonnesText } from "../utils/format";

const TABS = [
  ["all", "All"],
  ["pending", "Pending approval"],
  ["approved", "Approved"],
  ["rejected", "Rejected"],
];

export default function MyBookings() {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useSessionState("mybookings-tab", "all");

  useEffect(() => {
    api
      .get("bookings/")
      .then((r) => setItems(r.data))
      .catch((e) => setError(apiError(e)));
  }, []);

  if (error)
    return (
      <div className="page">
        <div className="error-box" role="alert">
          {error}
        </div>
      </div>
    );
  if (!items) return <div className="page muted">Loading your bookings...</div>;

  const shown = items.filter((b) => tab === "all" || b.status === tab);
  const count = (t) =>
    t === "all" ? items.length : items.filter((b) => b.status === t).length;

  return (
    <div className="page">
      <div className="row-between">
        <h2>My bookings</h2>
        <Link to="/book" className="btn btn-primary">
          New booking
        </Link>
      </div>

      <div className="tabs" role="tablist">
        {TABS.map(([key, label]) => (
          <button
            key={key}
            role="tab"
            aria-selected={tab === key}
            className={tab === key ? "on" : ""}
            onClick={() => setTab(key)}
          >
            {label} ({count(key)})
          </button>
        ))}
      </div>

      {shown.length === 0 ? (
        <div className="card empty">
          <p>
            {items.length === 0
              ? "You have not made a booking request yet."
              : "No requests in this list."}
          </p>
          {items.length === 0 && (
            <Link to="/book" className="btn btn-primary">
              Start your first booking
            </Link>
          )}
        </div>
      ) : (
        <div className="card table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Reference</th>
                <th>Goods</th>
                <th>Route</th>
                <th>Weight</th>
                <th>Dispatch</th>
                <th>Est. price</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((b) => (
                <tr key={b.id}>
                  <td>
                    <Link to={`/bookings/${b.id}`}>{b.reference}</Link>
                  </td>
                  <td>{b.category_name}</td>
                  <td>
                    {b.origin} to {b.destination}
                  </td>
                  <td>{tonnesText(b.total_weight_kg)}</td>
                  <td>{dateOnly(b.preferred_dispatch_date)}</td>
                  <td>{money(b.confirmed_cost || b.quoted_cost)}</td>
                  <td>
                    <StatusBadge status={b.status} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
