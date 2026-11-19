import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import api from "../api";
import useSessionState from "../hooks/useSessionState";
import Field from "../components/Field";
import Modal from "../components/Modal";
import StatusBadge from "../components/StatusBadge";
import {
  apiError,
  dateOnly,
  dt,
  hoursText,
  money,
  tonnesText,
} from "../utils/format";

const TABS = [
  ["pending", "Pending"],
  ["approved", "Approved"],
  ["rejected", "Rejected"],
  ["cancelled", "Cancelled"],
  ["", "All"],
];

const SUGGESTED_WORDING = {
  insufficient_capacity:
    "We do not have enough freight capacity on this service for the week you asked for. Please choose a different date or service and submit a revised request.",
  route_unavailable:
    "This route is not available on the date you requested. Please choose another dispatch date and submit a revised request.",
  cargo_restrictions:
    "The facilities on this service cannot handle your cargo as described. Please check the handling needs or choose a different service and submit a revised request.",
  track_maintenance:
    "Planned track maintenance affects this route on your requested dates. Please choose a date outside the maintenance period and submit a revised request.",
  scheduling_conflict:
    "We could not fit this request into the dispatch schedule. Please choose a different date and submit a revised request.",
  incomplete_information:
    "Some details in your request are missing or unclear. Please check the cargo description, weight and handling needs, then submit a revised request.",
  other: "",
};

// <input type="datetime-local"> wants local time as YYYY-MM-DDTHH:mm
const toLocalInput = (d) =>
  new Date(d.getTime() - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);

export function ApproveModal({ b, onClose, onDone }) {
  const earliest = new Date(Date.now() + 2 * 3600000);
  const wanted = new Date(`${b.preferred_dispatch_date}T08:00`);
  const [dispatch, setDispatch] = useState(
    toLocalInput(wanted > earliest ? wanted : earliest),
  );
  const [cost, setCost] = useState(String(b.confirmed_cost || b.quoted_cost));
  const [message, setMessage] = useState("");
  const [routeId, setRouteId] = useState(b.route);
  const [services, setServices] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .get("routes/search/", {
        params: {
          origin: b.origin,
          destination: b.destination,
          cargo_category: b.cargo_category,
          weight_kg: b.total_weight_kg,
          dispatch_date: b.preferred_dispatch_date,
        },
      })
      .then((r) => setServices(r.data.options))
      .catch(() => {});
  }, [b]);

  const changeService = (id) => {
    setRouteId(id);
    const o = services.find((s) => s.id === id);
    if (o) setCost(String(o.estimated_cost)); // suggest the new service's estimate; the admin can still edit it
  };

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post(`bookings/${b.id}/approve/`, {
        route: routeId,
        dispatch_at: new Date(dispatch).toISOString(),
        confirmed_cost: cost,
        message,
      });
      onDone(
        data,
        `${data.reference} approved. Shipment ${data.shipment_reference} created.`,
      );
    } catch (err) {
      setError(apiError(err));
      setBusy(false);
    }
  };

  return (
    <Modal title={`Approve ${b.reference}`} onClose={onClose}>
      <form onSubmit={submit}>
        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}
        {services.length > 1 && (
          <Field
            label="Freight service"
            help="Services that run on this corridor. Unsuitable ones are disabled."
          >
            <select
              value={routeId}
              onChange={(e) => changeService(Number(e.target.value))}
            >
              {services.map((s) => (
                <option
                  key={s.id}
                  value={s.id}
                  disabled={!s.suitable && s.id !== b.route}
                >
                  {s.name} ({hoursText(s.transit_hours)})
                  {s.suitable ? "" : " - not available"}
                </option>
              ))}
            </select>
          </Field>
        )}
        <Field
          label="Planned dispatch"
          help="The customer's tracking timeline is built from this time."
        >
          <input
            type="datetime-local"
            value={dispatch}
            min={toLocalInput(new Date())}
            onChange={(e) => setDispatch(e.target.value)}
            required
          />
        </Field>
        <Field
          label="Confirmed price (₹)"
          help={`The customer saw an estimate of ${money(b.quoted_cost)}.`}
        >
          <input
            type="number"
            min="1"
            step="0.01"
            value={cost}
            onChange={(e) => setCost(e.target.value)}
            required
          />
        </Field>
        <Field label="Message to the customer (optional)">
          <textarea
            rows="3"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="For example: Please bring the goods to the Kochi terminal by 6 am."
          />
        </Field>
        <div className="wizard-nav">
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" disabled={busy}>
            {busy ? "Approving..." : "Approve and create shipment"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function RejectModal({ b, categories, suggested, onClose, onDone }) {
  const [category, setCategory] = useState(suggested || "");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const ready = category && message.trim().length >= 10;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post(`bookings/${b.id}/reject/`, {
        category,
        message,
      });
      onDone(
        data,
        `${data.reference} rejected. The customer has been notified.`,
      );
    } catch (err) {
      setError(apiError(err));
      setBusy(false);
    }
  };

  return (
    <Modal title={`Reject ${b.reference}`} onClose={onClose}>
      <form onSubmit={submit}>
        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}
        <Field label="Reason">
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            required
          >
            <option value="">Choose a reason</option>
            {categories.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </select>
        </Field>
        <Field
          label="Explanation for the customer"
          help={`${message.trim().length} characters. They will read this exactly as written. Minimum 10.`}
        >
          <textarea
            rows="4"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            required
          />
        </Field>
        {category && SUGGESTED_WORDING[category] && (
          <button
            type="button"
            className="link-btn"
            onClick={() => setMessage(SUGGESTED_WORDING[category])}
          >
            Use suggested wording
          </button>
        )}
        <div className="wizard-nav">
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-danger" disabled={!ready || busy}>
            {busy ? "Rejecting..." : "Reject request"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function Detail({ b, onApprove, onReject }) {
  const r = b.route_detail;
  const cap = b.capacity;
  const disruptions = b.conflicts?.disruptions || [];
  const blockers = [];
  if (disruptions.length)
    blockers.push(
      ...disruptions.map(
        (d) =>
          `${d.title} (${dateOnly(d.start_date)} to ${dateOnly(d.end_date)})`,
      ),
    );
  if (cap?.status === "full")
    blockers.push("No indicative capacity left that week");

  return (
    <div className="card detail-panel">
      <div className="row-between">
        <h3>{b.reference}</h3>
        <StatusBadge status={b.status} />
      </div>
      <p className="muted">
        Submitted {dt(b.submitted_at)} by <b>{b.customer_name}</b> (
        {b.customer_email})
        {b.created_by_name && b.created_by_name !== b.customer_name && (
          <> · created by {b.created_by_name} on their behalf</>
        )}
      </p>

      {b.status === "pending" && blockers.length > 0 && (
        <div className="banner warn">
          <b>Approval is blocked:</b>
          <ul>
            {blockers.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
          Reject with an explanation, or assign a different service when
          approving.
        </div>
      )}

      <h4>Cargo</h4>
      <p>
        <b>{b.category_name}</b>: {b.cargo_description}
      </p>
      <p>
        {b.quantity} {b.quantity_unit} · {tonnesText(b.total_weight_kg)}
        {b.volume_m3 ? ` · ${b.volume_m3} m³` : ""}
      </p>
      {b.special_handling?.length > 0 && (
        <p>Special handling: {b.special_handling.join(", ")}</p>
      )}
      {b.additional_instructions && (
        <p className="muted">{b.additional_instructions}</p>
      )}

      <h4>Journey</h4>
      <p>
        {b.origin} to {b.destination} · requested dispatch{" "}
        {dateOnly(b.preferred_dispatch_date)}
      </p>
      {r && (
        <p>
          <b>{r.name}</b>
          {r.via_list.length > 0 && <> via {r.via_list.join(", ")}</>}
        </p>
      )}
      <div className="info-grid">
        <div>
          <span className="muted">Estimated price</span>
          <b>{money(b.quoted_cost)}</b>
        </div>
        <div>
          <span className="muted">Scheduled transit</span>
          <b>{hoursText(b.quoted_transit_hours)}</b>
        </div>
        <div>
          <span className="muted">Past average delay</span>
          <b>{b.quoted_avg_delay_hours} h</b>
        </div>
        {b.confirmed_cost && (
          <div>
            <span className="muted">Confirmed price</span>
            <b>{money(b.confirmed_cost)}</b>
          </div>
        )}
      </div>

      {cap && (
        <>
          <h4>Capacity and conflicts</h4>
          <p>
            Capacity that week:{" "}
            <b style={{ textTransform: "capitalize" }}>{cap.status}</b> · about{" "}
            {cap.remaining_tonnes} of {cap.weekly_capacity_tonnes} t left (
            {b.conflicts.booked_tonnes_that_week} t already requested by
            others). Sample data, indicative.
          </p>
          <p>
            {disruptions.length
              ? `Disruptions: ${disruptions.map((d) => d.title).join("; ")}`
              : "No simulated service disruptions on the requested date."}
          </p>
          {r?.restriction_list.length > 0 && (
            <ul className="restrictions">
              {r.restriction_list.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ul>
          )}
        </>
      )}

      {b.status === "rejected" && (
        <div className="banner bad">
          <b>{b.decision_category_label}</b>
          <p>{b.decision_message}</p>
        </div>
      )}
      {b.status === "approved" && b.shipment_pk && (
        <div className="banner ok">
          Approved by {b.decided_by_name}.{" "}
          <Link to={`/shipments/${b.shipment_pk}`}>
            Open shipment {b.shipment_reference}
          </Link>
        </div>
      )}

      <h4>History</h4>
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

      {b.status === "pending" && (
        <div className="wizard-nav">
          <button className="btn btn-danger" onClick={onReject}>
            Reject
          </button>
          <button className="btn btn-primary" onClick={onApprove}>
            Approve
          </button>
        </div>
      )}
    </div>
  );
}

export default function AdminBookings() {
  const [params] = useSearchParams();
  const initialOpen = params.get("open") ? Number(params.get("open")) : null;
  const [status, setStatus] = useSessionState(
    "adminbookings-status",
    initialOpen ? "" : "pending",
  );
  const [q, setQ] = useSessionState("adminbookings-search", "");
  const [list, setList] = useState(null);
  const [meta, setMeta] = useState(null);
  const [openId, setOpenId] = useState(initialOpen);
  const [detail, setDetail] = useState(null);
  const [modal, setModal] = useState(null);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");

  const loadMeta = useCallback(
    () =>
      api
        .get("bookings/summary/")
        .then((r) => setMeta(r.data))
        .catch((e) => setError(apiError(e))),
    [],
  );
  const loadList = useCallback(() => {
    api
      .get("bookings/", { params: { status, q } })
      .then((r) => setList(r.data))
      .catch((e) => setError(apiError(e)));
  }, [status, q]);

  useEffect(() => {
    loadMeta();
  }, [loadMeta]);
  useEffect(() => {
    const t = setTimeout(loadList, 250);
    return () => clearTimeout(t);
  }, [loadList]);
  useEffect(() => {
    if (!openId) {
      setDetail(null);
      return;
    }
    api
      .get(`bookings/${openId}/`)
      .then((r) => setDetail(r.data))
      .catch((e) => {
        setDetail(null);
        setError(apiError(e));
      });
  }, [openId]);

  const decided = (data, message) => {
    setModal(null);
    setDetail(data);
    setToast(message);
    loadMeta();
    loadList();
  };

  const suggested = detail?.conflicts?.disruptions?.length
    ? "track_maintenance"
    : detail?.capacity?.status === "full"
      ? "insufficient_capacity"
      : "";

  return (
    <div className="page">
      <div className="row-between">
        <h2>Booking requests</h2>
      </div>
      {error && (
        <div className="error-box" role="alert">
          {error}
        </div>
      )}
      {toast && (
        <div className="success-box" role="status">
          {toast}
        </div>
      )}

      <div className="tabs" role="tablist">
        {TABS.map(([key, label]) => (
          <button
            key={label}
            role="tab"
            aria-selected={status === key}
            className={status === key ? "on" : ""}
            onClick={() => setStatus(key)}
          >
            {label}
            {meta && key ? ` (${meta.counts[key] ?? 0})` : ""}
          </button>
        ))}
      </div>
      <input
        className="search"
        placeholder="Search by reference, customer or place"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        aria-label="Search booking requests"
        style={{ marginBottom: 16, width: "100%", maxWidth: 420 }}
      />

      <div className="admin-split">
        <div className="card table-wrap request-list">
          {list === null && <p className="muted">Loading...</p>}
          {list?.length === 0 && (
            <p className="muted">
              {status === "pending"
                ? "No requests are waiting for approval."
                : "No requests match."}
            </p>
          )}
          {list?.map((b) => (
            <button
              key={b.id}
              className={`request-row ${openId === b.id ? "on" : ""}`}
              onClick={() => {
                setOpenId(b.id);
                setToast("");
              }}
            >
              <span>
                <b>{b.reference}</b>
                <br />
                <small className="muted">
                  {b.customer_name} · {b.origin} to {b.destination}
                </small>
              </span>
              <span className="req-meta">
                <StatusBadge status={b.status} />
                <small className="muted">{tonnesText(b.total_weight_kg)}</small>
              </span>
            </button>
          ))}
        </div>

        <div>
          {!detail && (
            <div className="card empty">
              <p>Select a request to review it.</p>
            </div>
          )}
          {detail && (
            <Detail
              b={detail}
              onApprove={() => setModal("approve")}
              onReject={() => setModal("reject")}
            />
          )}
        </div>
      </div>

      {modal === "approve" && (
        <ApproveModal
          b={detail}
          onClose={() => setModal(null)}
          onDone={decided}
        />
      )}
      {modal === "reject" && (
        <RejectModal
          b={detail}
          categories={meta?.rejection_categories || []}
          suggested={suggested}
          onClose={() => setModal(null)}
          onDone={decided}
        />
      )}
    </div>
  );
}
