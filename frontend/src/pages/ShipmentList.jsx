import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../api';
import { isAdmin } from '../auth';
import RiskBadge from '../components/RiskBadge';
import useSessionState from '../hooks/useSessionState';
import { apiError, dt, money } from '../utils/format';

export default function ShipmentList() {
  const admin = isAdmin();
  const [shipments, setShipments] = useState(null);
  const [error, setError] = useState('');
  const [filter, setFilter] = useSessionState('shipments-status', 'all');
  const [search, setSearch] = useSessionState('shipments-search', '');

  useEffect(() => { api.get('shipments/').then((r) => setShipments(r.data)).catch((e) => setError(apiError(e))); }, []);

  if (error) return <div className="page"><div className="error-box" role="alert">{error}</div></div>;
  if (!shipments) return <div className="page muted">Loading shipments...</div>;

  const shown = shipments.filter((s) =>
    (filter === 'all' || s.status === filter) &&
    `${s.shipment_id} ${s.origin} ${s.destination}`.toLowerCase().includes(search.toLowerCase()));

  return (
    <div className="page">
      <div className="row-between">
        <h2>Shipments</h2>
        {!admin && <Link to="/book" className="btn btn-primary">Book freight</Link>}
      </div>

      <div className="card">
        <div className="toolbar">
          <input className="search" placeholder="Search by ID, origin or destination" aria-label="Search shipments"
                 value={search} onChange={(e) => setSearch(e.target.value)} />
          <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter by status">
            <option value="all">All statuses</option>
            <option value="booked">Booked</option>
            <option value="dispatched">Dispatched</option>
            <option value="in_transit">In transit</option>
            <option value="delivered">Delivered</option>
            <option value="cancelled">Cancelled</option>
          </select>
        </div>

        {shown.length === 0 ? (
          <p className="muted" style={{ marginTop: 16 }}>
            {shipments.length === 0 ? 'No shipments yet. A shipment appears here once a booking request is approved.' : 'No shipments match.'}
          </p>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr><th>ID</th><th>Route</th><th>Cargo</th><th>Status</th><th>Arrival</th><th>Price</th><th>Delay risk</th><th>Alert</th></tr>
              </thead>
              <tbody>
                {shown.map((s) => (
                  <tr key={s.id}>
                    <td><Link to={`/shipments/${s.id}`}>{s.shipment_id}</Link></td>
                    <td>{s.origin} to {s.destination}</td>
                    <td>{s.cargo_type}</td>
                    <td><span className={`tag status-${s.status}`}>{s.status.replace('_', ' ')}</span></td>
                    <td style={{ textTransform: 'none' }}>{s.status === 'delivered' && s.eta?.actual ? `Delivered ${dt(s.eta.actual)}` : dt(s.eta?.latest_estimate)}</td>
                    <td>{money(s.estimated_cost)}</td>
                    <td><RiskBadge p={s.prediction} /></td>
                    <td>{s.is_overdue ? <span className="tag tag-danger">Overdue</span> : <span className="muted">-</span>}</td>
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
