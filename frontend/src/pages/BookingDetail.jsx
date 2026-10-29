import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import api from "../api";
import StatusBadge from "../components/StatusBadge";
import {
  apiError,
  dateOnly,
  dt,
  hoursText,
  money,
  tonnesText,
} from "../utils/format";

export default function BookingDetail() {
  const { id } = useParams();
  const { state } = useLocation();
  const [b, setB] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api
      .get(`bookings/${id}/`)
      .then((r) => setB(r.data))
      .catch((e) =>
        setError(
          e.response?.status === 404 ? "Booking not found." : apiError(e),
        ),
      );
  }, [id]);

  const cancel = async () => {
    if (!window.confirm("Cancel this request? This cannot be undone.")) return;
    setBusy(true);
    try {
      setB((await api.post(`bookings/${id}/cancel/`)).data);
    } catch (e) {
      setError(apiError(e));
    }
    setBusy(false);
  };

  if (error)
    return (
      <div className="page">
        <div className="error-box" role="alert">
          {error}
        </div>
      </div>
    );
  if (!b) return <div className="page muted">Loading...</div>;
  const r = b.route_detail;

  return (
    <div className="page">
      <div className="row-between">
        <h2>{b.reference}</h2>
        <StatusBadge status={b.status} />
      </div>

      {state?.submitted && b.status === "pending" && (
        <div className="success-box" role="status">
          Request submitted. An administrator will review it and you will be
          notified.
        </div>
      )}

      {b.status === "pending" && (
        <div className="banner warn">
          <b>Waiting for approval.</b> Your booking is not confirmed yet, so
          there is no tracking until an administrator approves it.
          <div className="banner-actions">
            <button
              className="btn btn-secondary"
              onClick={cancel}
              disabled={busy}
            >
              Cancel request
            </button>
          </div>
        </div>
      )}
      {b.status === "approved" && (
        <div className="banner ok">
          <b>Approved{b.decided_at ? ` on ${dt(b.decided_at)}` : ""}.</b>{" "}
          Confirmed price: {money(b.confirmed_cost)}.
          {b.decision_message && <p>{b.decision_message}</p>}
          {b.shipment_pk && (
            <div className="banner-actions">
              <Link
                className="btn btn-primary"
                to={`/shipments/${b.shipment_pk}`}
              >
                Track shipment {b.shipment_reference}
              </Link>
            </div>
          )}
        </div>
      )}
      {b.status === "rejected" && (
        <div className="banner bad">
          <b>Not approved: {b.decision_category_label}.</b>
          <p>{b.decision_message}</p>
          <div className="banner-actions">
            <Link className="btn btn-primary" to={`/book?revise=${b.id}`}>
              Revise and resubmit
            </Link>
          </div>
        </div>
      )}
      {b.status === "cancelled" && (
        <div className="banner muted">You cancelled this request.</div>
      )}

      {b.status !== "cancelled" && (
        <p>
          <Link
            className="btn btn-secondary"
            to={`/messages?new=1&topic=booking&booking=${b.id}`}
          >
            Contact support about this booking
          </Link>
        </p>
      )}

      <div className="card">
        <h3>Goods</h3>
        <div className="info-grid">
          <div>
            <span className="muted">Category</span>
            <b>{b.category_name}</b>
          </div>
          <div>
            <span className="muted">Quantity</span>
            <b>
              {b.quantity} {b.quantity_unit}
            </b>
          </div>
          <div>
            <span className="muted">Total weight</span>
            <b>{tonnesText(b.total_weight_kg)}</b>
          </div>
          {b.volume_m3 && (
            <div>
              <span className="muted">Volume</span>
              <b>{b.volume_m3} m³</b>
            </div>
          )}
        </div>
        <p style={{ marginTop: 14 }}>{b.cargo_description}</p>
        {b.special_handling?.length > 0 && (
          <p className="muted">
            Special handling: {b.special_handling.join(", ")}
          </p>
        )}
        {b.additional_instructions && (
          <p className="muted">{b.additional_instructions}</p>
        )}
      </div>

      <div className="card">
        <h3>Journey and service</h3>
        <div className="info-grid">
          <div>
            <span className="muted">Route</span>
            <b>
              {b.origin} to {b.destination}
            </b>
          </div>
          <div>
            <span className="muted">Requested dispatch</span>
            <b>{dateOnly(b.preferred_dispatch_date)}</b>
          </div>
          {r && (
            <div>
              <span className="muted">Service</span>
              <b>{r.name}</b>
            </div>
          )}
          <div>
            <span className="muted">
              {b.confirmed_cost ? "Confirmed price" : "Estimated price"}
            </span>
            <b>{money(b.confirmed_cost || b.quoted_cost)}</b>
          </div>
          <div>
            <span className="muted">Scheduled transit</span>
            <b>{hoursText(b.quoted_transit_hours)}</b>
          </div>
          <div>
            <span className="muted">Past average delay</span>
            <b>{b.quoted_avg_delay_hours} h</b>
          </div>
        </div>
        {r?.via_list.length > 0 && (
          <p className="muted" style={{ marginTop: 12 }}>
            Via {r.via_list.join(", ")}
          </p>
        )}
      </div>

      <div className="card">
        <h3>History</h3>
        <ol className="history">
          {b.events.map((e) => (
            <li key={e.id}>
              <b>{e.action_label}</b>{" "}
              <span className="muted">
                {dt(e.created_at)}
                {e.actor_name ? ` by ${e.actor_name}` : ""}
              </span>
              {e.message && <div>{e.message}</div>}
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
