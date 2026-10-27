import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api from "../api";
import RiskBadge from "../components/RiskBadge";

export default function ShipmentList() {
  const [shipments, setShipments] = useState([]);
  const [filter, setFilter] = useState("all");
  const [search, setSearch] = useState("");

  useEffect(() => {
    api.get("shipments/").then((r) => setShipments(r.data));
  }, []);

  const shown = shipments.filter(
    (s) =>
      (filter === "all" || s.status === filter) &&
      `${s.shipment_id} ${s.origin} ${s.destination}`
        .toLowerCase()
        .includes(search.toLowerCase()),
  );

  return (
    <div className="page">
      <div className="row-between">
        <h2>Shipments</h2>
        <Link to="/book" className="btn btn-primary">
          + Book new
        </Link>
      </div>

      <div className="card">
        <div className="toolbar">
          <input
            className="search"
            placeholder="Search by ID, origin or destination"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="all">All statuses</option>
            <option value="booked">Booked</option>
            <option value="dispatched">Dispatched</option>
            <option value="in_transit">In transit</option>
            <option value="delivered">Delivered</option>
          </select>
        </div>

        {shown.length === 0 ? (
          <p className="muted" style={{ marginTop: 16 }}>
            No shipments found.
          </p>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Route</th>
                  <th>Cargo</th>
                  <th>Status</th>
                  <th>Cost</th>
                  <th>Delay risk</th>
                  <th>Alert</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((s) => (
                  <tr key={s.id}>
                    <td>
                      <Link to={`/shipments/${s.id}`}>{s.shipment_id}</Link>
                    </td>
                    <td>
                      {s.origin} → {s.destination}
                    </td>
                    <td>{s.cargo_type}</td>
                    <td>
                      <span className={`tag status-${s.status}`}>
                        {s.status.replace("_", " ")}
                      </span>
                    </td>
                    <td>₹{s.estimated_cost}</td>
                    <td>
                      <RiskBadge p={s.prediction} />
                    </td>
                    <td>
                      {s.is_overdue ? (
                        <span className="tag tag-danger">Overdue</span>
                      ) : (
                        <span className="muted">-</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
