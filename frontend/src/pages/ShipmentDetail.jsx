import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import api from "../api";
import { isAdmin } from "../auth";
import Field from "../components/Field";
import Modal from "../components/Modal";
import { apiError, dt, hoursText, money, tonnesText } from "../utils/format";

const STATE = {
  upcoming: ["Upcoming", "muted", "○"],
  in_progress: ["In progress", "info", "◐"],
  completed: ["Completed", "ok", "✔"],
  delayed: ["Delayed", "bad", "!"],
};
const hrs = (h) => `${h > 0 ? "+" : ""}${h} h`;
const toLocalInput = (d) =>
  new Date(d.getTime() - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);

function ArrivalCard({ eta }) {
  const done = !!eta.actual;
  return (
    <div className="card">
      <h3>Arrival</h3>
      <div className="arrival-grid">
        <div>
          <span className="kind plan">Plan</span>
          <div className="when">{dt(eta.scheduled)}</div>
          <small className="muted">
            Scheduled arrival when the booking was approved.
          </small>
        </div>
        <div>
          <span className="kind confirmed">Confirmed</span>
          <div className="when">{dt(eta.latest_estimate)}</div>
          <small className="muted">
            {eta.estimate_revised
              ? "Revised by an administrator after a delay."
              : "Same as the plan. No change recorded."}
          </small>
        </div>
        {!done && (
          <div>
            <span className="kind predicted">AI prediction</span>
            <div className="when">
              {eta.predicted_arrival
                ? dt(eta.predicted_arrival)
                : "Not available"}
            </div>
            <small className="muted">
              {eta.predicted_delay_hours != null
                ? `Expected ${eta.predicted_delay_hours > 0 ? `${eta.predicted_delay_hours} h later than` : `${Math.abs(eta.predicted_delay_hours)} h earlier than`} the plan. An estimate, not a promise.`
                : "No prediction yet."}
            </small>
          </div>
        )}
        {done && (
          <div>
            <span className="kind actual">Actual</span>
            <div className="when">{dt(eta.actual)}</div>
            <small className="muted">
              {eta.actual_delay_hours > 0
                ? `${eta.actual_delay_hours} h later than plan.`
                : eta.actual_delay_hours < 0
                  ? `${Math.abs(eta.actual_delay_hours)} h earlier than plan.`
                  : "On time."}
            </small>
          </div>
        )}
      </div>
      <p className="muted legend">
        <b>Plan</b> and <b>Confirmed</b> are recorded facts.{" "}
        <b>AI prediction</b> is a machine-learning estimate and can be wrong.
      </p>
    </div>
  );
}

function PredictionCard({ p }) {
  const pct = Math.round(p.delay_probability * 100);
  const maxEffect = Math.max(
    ...p.factors.map((f) => Math.abs(f.effect_hours)),
    1,
  );
  return (
    <div className="card">
      <h3>AI delay prediction</h3>
      <p className="muted">
        Chance this shipment arrives more than 6 hours after the plan, from a
        model trained on simulated shipment data.
      </p>
      <div
        className="risk-meter"
        role="img"
        aria-label={`${pct} percent chance of delay`}
      >
        <div
          className={`risk-fill risk-${p.risk_level}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <p>
        <b>{pct}%</b> · {p.risk_level} risk
        {p.predicted_delay_hours != null && (
          <>
            {" "}
            · about <b>{p.predicted_delay_hours} h</b>{" "}
            {p.predicted_delay_hours >= 0 ? "late" : "early"}
          </>
        )}
        · delay so far {p.lag_hours} h
      </p>
      {p.factors.length > 0 && (
        <>
          <h4>What is driving this</h4>
          <ul className="factors">
            {p.factors.map((f) => (
              <li key={f.feature}>
                <span>
                  {f.label}
                  {typeof f.value === "string" ? ` (${f.value})` : ""}
                </span>
                <span className="bar">
                  <span
                    className={f.effect_hours > 0 ? "up" : "down"}
                    style={{
                      width: `${(Math.abs(f.effect_hours) / maxEffect) * 100}%`,
                    }}
                  />
                </span>
                <b>
                  {f.effect_hours > 0 ? "adds" : "saves"} about{" "}
                  {Math.abs(f.effect_hours)} h
                </b>
              </li>
            ))}
          </ul>
          <small className="muted">
            Compared with a typical shipment. Updated only when new operational
            information arrives.
          </small>
        </>
      )}
    </div>
  );
}

function MilestoneForm({ m, onDone }) {
  const [action, setAction] = useState(m.started_at ? "complete" : "start");
  const [message, setMessage] = useState("");
  const [location, setLocation] = useState(m.location || "");
  const [when, setWhen] = useState(toLocalInput(new Date()));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = {
        action,
        message,
        location,
        occurred_at: new Date(when).toISOString(),
      };
      onDone(
        (
          await api.post(
            `shipments/${m.shipmentId}/milestones/${m.id}/update/`,
            body,
          )
        ).data,
      );
    } catch (err) {
      setError(apiError(err));
      setBusy(false);
    }
  };

  return (
    <form className="milestone-form" onSubmit={submit}>
      {error && (
        <div className="error-box" role="alert">
          {error}
        </div>
      )}
      <div className="radio-row" role="radiogroup" aria-label="What happened">
        {!m.started_at && (
          <label>
            <input
              type="radio"
              checked={action === "start"}
              onChange={() => setAction("start")}
            />{" "}
            Started
          </label>
        )}
        <label>
          <input
            type="radio"
            checked={action === "complete"}
            onChange={() => setAction("complete")}
          />{" "}
          Completed
        </label>
        <label>
          <input
            type="radio"
            checked={action === "note"}
            onChange={() => setAction("note")}
          />{" "}
          Progress note only
        </label>
      </div>
      <Field
        label="Update for the customer"
        help={
          action === "note"
            ? "Required for a note."
            : "Optional. Shown on the customer’s timeline."
        }
      >
        <textarea
          rows="2"
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          placeholder="For example: The freight arrived at the terminal. Transfer starts after inspection."
        />
      </Field>
      <div className="form-grid">
        <Field label="Location">
          <input
            value={location}
            onChange={(e) => setLocation(e.target.value)}
          />
        </Field>
        <Field label="When it happened">
          <input
            type="datetime-local"
            value={when}
            max={toLocalInput(new Date())}
            onChange={(e) => setWhen(e.target.value)}
            required
          />
        </Field>
      </div>
      <button className="btn btn-primary btn-sm" disabled={busy}>
        {busy ? "Saving..." : "Save update"}
      </button>
    </form>
  );
}

function ReportModal({ shipment, onClose, onDone }) {
  const [category, setCategory] = useState("delay");
  const [description, setDescription] = useState("");
  const [hours, setHours] = useState("");
  const [eta, setEta] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = { category, description };
      if (hours) body.delay_hours = Number(hours);
      if (eta) body.new_estimated_arrival = new Date(eta).toISOString();
      onDone(
        (await api.post(`shipments/${shipment.id}/exceptions/`, body)).data,
      );
    } catch (err) {
      setError(apiError(err));
      setBusy(false);
    }
  };

  return (
    <Modal title="Report a delay or issue" onClose={onClose}>
      <form onSubmit={submit}>
        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}
        <Field label="What kind of issue?">
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          >
            {[
              ["delay", "Operational delay"],
              ["weather", "Weather"],
              ["congestion", "Congestion"],
              ["equipment", "Equipment or wagon problem"],
              ["track_maintenance", "Track maintenance"],
              ["documentation", "Documentation or inspection"],
              ["other", "Other"],
            ].map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </Field>
        <Field
          label="Explanation for the customer"
          help="They will read this exactly as written."
        >
          <textarea
            rows="3"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            required
          />
        </Field>
        <div className="form-grid">
          <Field
            label="Expected delay (hours)"
            help="Moves the remaining plan later by this much."
          >
            <input
              type="number"
              min="0.1"
              step="0.1"
              value={hours}
              onChange={(e) => {
                setHours(e.target.value);
                setEta("");
              }}
            />
          </Field>
          <Field
            label="Or set a new arrival time"
            help={`Currently ${dt(shipment.eta.latest_estimate)}.`}
          >
            <input
              type="datetime-local"
              value={eta}
              min={toLocalInput(new Date())}
              onChange={(e) => {
                setEta(e.target.value);
                setHours("");
              }}
            />
          </Field>
        </div>
        <div className="wizard-nav">
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" disabled={busy}>
            {busy ? "Saving..." : "Report and notify customer"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function ResolveModal({ shipment, exception, onClose, onDone }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onDone(
        (
          await api.post(
            `shipments/${shipment.id}/exceptions/${exception.id}/resolve/`,
            { note },
          )
        ).data,
      );
    } catch (err) {
      setError(apiError(err));
      setBusy(false);
    }
  };
  return (
    <Modal title="Mark issue as resolved" onClose={onClose}>
      <form onSubmit={submit}>
        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}
        <p className="muted">{exception.description}</p>
        <Field label="Resolution note (optional)">
          <textarea
            rows="3"
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </Field>
        <div className="wizard-nav">
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button className="btn btn-primary" disabled={busy}>
            {busy ? "Saving..." : "Mark resolved"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export default function ShipmentDetail() {
  const { id } = useParams();
  const admin = isAdmin();
  const [s, setS] = useState(null);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [modal, setModal] = useState(null);
  const [hideDone, setHideDone] = useState(false);

  const load = useCallback(
    () =>
      api
        .get(`shipments/${id}/`)
        .then((r) => setS(r.data))
        .catch((e) =>
          setError(
            e.response?.status === 404 ? "Shipment not found." : apiError(e),
          ),
        ),
    [id],
  );
  useEffect(() => {
    load();
  }, [load]);

  const saved = (data, message = "Update saved.") => {
    setS(data);
    setModal(null);
    setToast(message);
  };

  if (error)
    return (
      <div className="page">
        <div className="error-box" role="alert">
          {error}
        </div>
      </div>
    );
  if (!s) return <div className="page muted">Loading...</div>;

  const next = s.milestones.find((m) => !m.actual_at);
  const open = s.exceptions.filter((x) => !x.is_resolved);
  const doneCount = s.milestones.filter((m) => m.actual_at).length;
  const delivered = s.status === "delivered";

  return (
    <div className="page">
      <div className="row-between">
        <h2>{s.shipment_id}</h2>
        <div className="row-actions">
          {!admin && (
            <Link
              className="btn btn-secondary btn-sm"
              to={`/messages?new=1&topic=shipment_progress&shipment=${s.id}`}
            >
              Ask about this shipment
            </Link>
          )}
          <span className={`tag status-${s.status}`}>
            {s.status.replace("_", " ")}
          </span>
        </div>
      </div>
      {toast && (
        <div className="success-box" role="status">
          {toast}
        </div>
      )}

      <div className="card">
        <div className="info-grid">
          <div>
            <span className="muted">Route</span>
            <b>
              {s.origin} to {s.destination}
            </b>
          </div>
          {s.route_name && (
            <div>
              <span className="muted">Service</span>
              <b>{s.route_name}</b>
            </div>
          )}
          <div>
            <span className="muted">Cargo</span>
            <b style={{ textTransform: "capitalize" }}>{s.cargo_type}</b>
          </div>
          <div>
            <span className="muted">Weight</span>
            <b>{tonnesText(s.weight_kg)}</b>
          </div>
          <div>
            <span className="muted">
              {s.booking ? "Confirmed price" : "Estimated cost"}
            </span>
            <b>{money(s.estimated_cost)}</b>
          </div>
          <div>
            <span className="muted">Planned transit</span>
            <b>{hoursText(s.planned_transit_hours)}</b>
          </div>
          {s.booking && (
            <div>
              <span className="muted">Booking</span>
              <b>
                <Link
                  to={
                    admin
                      ? `/admin/bookings?open=${s.booking}`
                      : `/bookings/${s.booking}`
                  }
                >
                  {s.booking_reference}
                </Link>
              </b>
            </div>
          )}
        </div>
        {s.description && (
          <p className="muted" style={{ marginTop: 14 }}>
            {s.description}
          </p>
        )}
      </div>

      {open.length > 0 && (
        <div className="banner bad" role="alert">
          <b>
            {open.length === 1
              ? "An issue is affecting this shipment"
              : `${open.length} issues are affecting this shipment`}
          </b>
          {open.map((x) => (
            <div key={x.id} className="issue">
              <div>
                <b>
                  {x.category_label}
                  {x.delay_hours ? ` · about ${x.delay_hours} h` : ""}
                </b>
                : {x.description}
                <br />
                <small>Reported {dt(x.created_at)}</small>
              </div>
              {admin && (
                <button
                  className="btn btn-secondary btn-sm"
                  onClick={() => setModal({ resolve: x })}
                >
                  Mark resolved
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      <ArrivalCard eta={s.eta} />
      {s.prediction && <PredictionCard p={s.prediction} />}

      <div className="card">
        <div className="row-between">
          <div>
            <h3>Tracking timeline</h3>
            <p className="muted">
              {doneCount} of {s.milestones.length} steps completed. Steps depend
              on this shipment’s route and cargo.
            </p>
          </div>
          <div className="row-actions">
            <button
              className="btn btn-secondary btn-sm"
              onClick={() => setHideDone((v) => !v)}
            >
              {hideDone ? "Show completed steps" : "Hide completed steps"}
            </button>
            {admin && !delivered && (
              <button
                className="btn btn-danger btn-sm"
                onClick={() => setModal({ report: true })}
              >
                Report delay or issue
              </button>
            )}
          </div>
        </div>

        <ol className="track">
          {s.milestones
            .filter((m) => !(hideDone && m.actual_at))
            .map((m) => {
              const [label, tone, icon] = STATE[m.state];
              const isNext = next && m.id === next.id;
              return (
                <li
                  key={m.id}
                  className={`track-item ${m.state} ${isNext ? "next" : ""}`}
                >
                  <span className="track-dot" aria-hidden="true">
                    {icon}
                  </span>
                  <div className="track-body">
                    <div className="track-title">
                      <b>{m.title}</b>
                      <span className={`sbadge ${tone}`}>{label}</span>
                      {isNext && !admin && (
                        <small className="muted">Next step</small>
                      )}
                    </div>
                    {m.location && <div className="muted">{m.location}</div>}
                    <div className="muted">
                      Expected {dt(m.revised_expected_at || m.expected_at)}
                      {m.revised_expected_at && (
                        <> (originally {dt(m.expected_at)})</>
                      )}
                    </div>
                    {m.actual_at && (
                      <div className="muted">
                        Done {dt(m.actual_at)}
                        {Math.abs(m.delay_hours) >= 0.1 && (
                          <>
                            {" "}
                            ·{" "}
                            <b className={m.delay_hours > 0 ? "late" : "early"}>
                              {hrs(m.delay_hours)} versus plan
                            </b>
                          </>
                        )}
                      </div>
                    )}
                    {m.updates
                      .filter((u) => u.message)
                      .map((u) => (
                        <blockquote key={u.id} className={`update ${u.kind}`}>
                          {u.message}
                          <footer>
                            {u.kind_label} · {dt(u.occurred_at)}
                            {u.location ? ` · ${u.location}` : ""}
                            {admin && u.created_by_name
                              ? ` · ${u.created_by_name}`
                              : ""}
                          </footer>
                        </blockquote>
                      ))}
                    {admin && isNext && !delivered && (
                      <MilestoneForm
                        m={{ ...m, shipmentId: s.id }}
                        onDone={(d) => saved(d, `${m.title}: update saved.`)}
                      />
                    )}
                  </div>
                </li>
              );
            })}
        </ol>
      </div>

      <details className="card">
        <summary>
          <b>Full activity log</b>{" "}
          <span className="muted">({s.updates.length} records)</span>
        </summary>
        <p className="muted">
          Official operational updates, oldest first. Customers can read these
          but cannot change them.
        </p>
        <ol className="history">
          {s.updates.map((u) => (
            <li key={u.id}>
              <b>{u.kind_label}</b>{" "}
              <span className="muted">
                {dt(u.occurred_at)}
                {u.location ? ` · ${u.location}` : ""}
                {admin && u.created_by_name ? ` · by ${u.created_by_name}` : ""}
              </span>
              {u.message && <div>{u.message}</div>}
              {u.new_eta && (
                <div className="muted">
                  Arrival estimate changed from {dt(u.old_eta)} to{" "}
                  {dt(u.new_eta)}.
                </div>
              )}
            </li>
          ))}
        </ol>
      </details>

      {modal?.report && (
        <ReportModal
          shipment={s}
          onClose={() => setModal(null)}
          onDone={(d) => saved(d, "Reported. The customer has been notified.")}
        />
      )}
      {modal?.resolve && (
        <ResolveModal
          shipment={s}
          exception={modal.resolve}
          onClose={() => setModal(null)}
          onDone={(d) => saved(d, "Marked as resolved.")}
        />
      )}
    </div>
  );
}
