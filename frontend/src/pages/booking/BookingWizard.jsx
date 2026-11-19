import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import api from "../../api";
import {
  apiError,
  hoursText,
  isoDay,
  money,
  tonnesText,
} from "../../utils/format";
import CargoStep from "./CargoStep";
import DetailsStep from "./DetailsStep";
import JourneyStep from "./JourneyStep";
import ReviewStep from "./ReviewStep";
import RouteStep from "./RouteStep";

const STEPS = ["Cargo", "Details", "Journey", "Services", "Review"];
const STORE = "freight-booking-wizard";
const EMPTY = {
  category: null,
  cargo_description: "",
  quantity: "",
  weight_value: "",
  weight_unit: "tonnes",
  volume_m3: "",
  special_handling: [],
  additional_instructions: "",
  origin: "",
  destination: "",
  dispatch_date: "",
  route: null,
  confirmed: false,
};
// Changing any of these makes the chosen service stale, so it must be chosen again
const ROUTE_KEYS = [
  "category",
  "weight_value",
  "weight_unit",
  "origin",
  "destination",
  "dispatch_date",
];

const weightKgOf = (f) =>
  Number(f.weight_value || 0) * (f.weight_unit === "tonnes" ? 1000 : 1);

function validate(step, f) {
  const e = {};
  if (step === 0 && !f.category)
    e.category = "Choose the type of goods you are sending.";
  if (step === 1) {
    if (!(Number(f.quantity) >= 1) || !Number.isInteger(Number(f.quantity)))
      e.quantity = "Enter a whole number, 1 or more.";
    if (!(weightKgOf(f) > 0))
      e.weight_value = "Enter the total weight, more than zero.";
    const min = f.category?.slug === "other" ? 10 : 3;
    if (f.cargo_description.trim().length < min)
      e.cargo_description = `Describe your goods (at least ${min} characters).`;
    if (f.volume_m3 !== "" && !(Number(f.volume_m3) > 0))
      e.volume_m3 = "Volume must be more than zero, or leave it blank.";
  }
  if (step === 2) {
    if (!f.origin) e.origin = "Choose where the goods start.";
    if (!f.destination) e.destination = "Choose where they are going.";
    if (!f.dispatch_date) e.dispatch_date = "Choose a dispatch date.";
    else if (f.dispatch_date < isoDay(0))
      e.dispatch_date = "Choose today or a later date.";
    else if (f.dispatch_date > isoDay(180))
      e.dispatch_date = "Dispatch can be requested up to 180 days ahead.";
  }
  if (step === 3 && !f.route)
    e.route = "Choose one of the available services to continue.";
  if (step === 4 && !f.confirmed)
    e.confirmed = "Please confirm before submitting.";
  return e;
}

export default function BookingWizard() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const reviseId = params.get("revise");
  const saved = useRef(
    (() => {
      try {
        return JSON.parse(sessionStorage.getItem(STORE));
      } catch {
        return null;
      }
    })(),
  ).current;

  const [categories, setCategories] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [form, setForm] = useState(!reviseId && saved ? saved.form : EMPTY);
  const [step, setStep] = useState(!reviseId && saved ? saved.step : 0);
  const [furthest, setFurthest] = useState(
    !reviseId && saved ? saved.furthest : 0,
  );
  const [errors, setErrors] = useState({});
  const [submitError, setSubmitError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [revise, setRevise] = useState(null);
  const done = useRef(false);

  // load categories (and the rejected request when revising)
  useEffect(() => {
    (async () => {
      try {
        const cats = (await api.get("cargo-categories/")).data;
        setCategories(cats);
        if (reviseId) {
          const b = (await api.get(`bookings/${reviseId}/`)).data;
          if (b.status !== "rejected") {
            setLoadError("Only rejected requests can be revised.");
            return;
          }
          setRevise(b);
          setForm({
            ...EMPTY,
            category: cats.find((c) => c.id === b.cargo_category) || null,
            cargo_description: b.cargo_description,
            quantity: String(b.quantity),
            weight_value: String(Number(b.total_weight_kg) / 1000),
            volume_m3: b.volume_m3 || "",
            special_handling: b.special_handling || [],
            additional_instructions: b.additional_instructions,
            origin: b.origin,
            destination: b.destination,
          });
          setStep(1);
          setFurthest(2);
        } else {
          setForm((f) =>
            f.category
              ? {
                  ...f,
                  category: cats.find((c) => c.id === f.category.id) || null,
                }
              : f,
          );
        }
      } catch (e) {
        setLoadError(apiError(e));
      }
    })();
  }, [reviseId]);

  // the network-map picture while comparing services, the terminal picture otherwise
  useEffect(() => {
    if (step === 3) document.body.dataset.bgOverride = "routes";
    else delete document.body.dataset.bgOverride;
    return () => {
      delete document.body.dataset.bgOverride;
    };
  }, [step]);

  // keep the form if the page is refreshed
  useEffect(() => {
    if (!done.current)
      sessionStorage.setItem(STORE, JSON.stringify({ form, step, furthest }));
  }, [form, step, furthest]);

  const update = (patch) =>
    setForm((f) => {
      const next = { ...f, ...patch };
      if (f.route && ROUTE_KEYS.some((k) => k in patch && patch[k] !== f[k]))
        next.route = null;
      return next;
    });

  const goTo = (n) => {
    setErrors({});
    setSubmitError("");
    setStep(n);
    setFurthest((x) => Math.max(x, n));
  };
  const next = () => {
    const e = validate(step, form);
    setErrors(e);
    if (Object.keys(e).length === 0) goTo(step + 1);
  };
  // a step is reachable if every step before it is valid
  const canJump = (n) =>
    n <= furthest &&
    [...Array(n).keys()].every(
      (s) => Object.keys(validate(s, form)).length === 0,
    );

  const submit = async () => {
    const e = validate(4, form);
    setErrors(e);
    if (Object.keys(e).length) return;
    setSubmitting(true);
    setSubmitError("");
    try {
      const payload = {
        cargo_category: form.category.id,
        cargo_description: form.cargo_description.trim(),
        quantity: Number(form.quantity),
        total_weight_kg: weightKgOf(form).toFixed(2),
        volume_m3:
          form.category.show_volume && form.volume_m3 !== ""
            ? form.volume_m3
            : null,
        route: form.route.id,
        preferred_dispatch_date: form.dispatch_date,
        special_handling: form.special_handling,
        additional_instructions: form.additional_instructions,
        ...(revise ? { revised_from: revise.id } : {}),
      };
      const { data } = await api.post("bookings/", payload);
      done.current = true;
      sessionStorage.removeItem(STORE);
      navigate(`/bookings/${data.id}`, { state: { submitted: true } });
    } catch (err) {
      setSubmitError(apiError(err));
      setSubmitting(false);
    }
  };

  const reset = () => {
    sessionStorage.removeItem(STORE);
    setForm(EMPTY);
    setStep(0);
    setFurthest(0);
    setErrors({});
  };

  if (loadError)
    return (
      <div className="page">
        <div className="error-box" role="alert">
          {loadError}
        </div>
      </div>
    );
  if (!categories) return <div className="page muted">Loading...</div>;

  const weightKg = weightKgOf(form);
  const r = form.route;

  return (
    <div className="page wizard">
      <div className="row-between">
        <h2>{revise ? `Revise ${revise.reference}` : "Book freight"}</h2>
        {!revise && form.category && (
          <button type="button" className="link-btn" onClick={reset}>
            Start over
          </button>
        )}
      </div>

      {revise && (
        <div className="notice">
          <b>Why the last request was not approved:</b>{" "}
          {revise.decision_category_label}. {revise.decision_message}
          <br />
          Your details are filled in. Choose a new date and service, then submit
          again.
        </div>
      )}

      <ol className="stepper" aria-label="Booking progress">
        {STEPS.map((label, i) => {
          const state = i === step ? "current" : i < step ? "done" : "";
          return (
            <li key={label} className={state}>
              <button
                type="button"
                disabled={i !== step && !canJump(i)}
                onClick={() => goTo(i)}
                aria-current={i === step ? "step" : undefined}
              >
                <span className="dot">{i < step ? "✔" : i + 1}</span>
                <span className="lbl">{label}</span>
              </button>
            </li>
          );
        })}
      </ol>

      <div className="wizard-layout">
        <form
          className="card wizard-main"
          onSubmit={(e) => {
            e.preventDefault();
            if (step === 4) submit();
            else next();
          }}
          noValidate
        >
          {step === 0 && (
            <CargoStep
              categories={categories}
              form={form}
              update={update}
              errors={errors}
            />
          )}
          {step === 1 && (
            <DetailsStep form={form} update={update} errors={errors} />
          )}
          {step === 2 && (
            <JourneyStep form={form} update={update} errors={errors} />
          )}
          {step === 3 && (
            <RouteStep
              form={form}
              update={update}
              weightKg={weightKg}
              errors={errors}
              onEditJourney={() => goTo(2)}
            />
          )}
          {step === 4 && (
            <ReviewStep
              form={form}
              weightKg={weightKg}
              goTo={goTo}
              update={update}
              error={submitError}
              errors={errors}
            />
          )}

          <div className="wizard-nav">
            {step > 0 ? (
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => goTo(step - 1)}
              >
                Back
              </button>
            ) : (
              <span />
            )}
            {step < 4 ? (
              <button className="btn btn-primary">Continue</button>
            ) : (
              <button className="btn btn-primary" disabled={submitting}>
                {submitting ? "Submitting..." : "Submit request"}
              </button>
            )}
          </div>
        </form>

        <aside className="card summary" aria-label="Booking summary">
          <h4>Your request</h4>
          <dl>
            <dt>Cargo</dt>
            <dd>{form.category ? form.category.name : "Not chosen yet"}</dd>
            {form.quantity && form.category && (
              <>
                <dt>Quantity</dt>
                <dd>
                  {form.quantity} {form.category.quantity_unit}
                </dd>
              </>
            )}
            {weightKg > 0 && (
              <>
                <dt>Weight</dt>
                <dd>{tonnesText(weightKg)}</dd>
              </>
            )}
            {form.origin && (
              <>
                <dt>Route</dt>
                <dd>
                  {form.origin}
                  {form.destination ? ` to ${form.destination}` : ""}
                </dd>
              </>
            )}
            {form.dispatch_date && (
              <>
                <dt>Dispatch</dt>
                <dd>{form.dispatch_date}</dd>
              </>
            )}
            {r && (
              <>
                <dt>Service</dt>
                <dd>{r.name}</dd>
                <dt>Estimated price</dt>
                <dd>{money(r.estimated_cost)}</dd>
                <dt>Scheduled transit</dt>
                <dd>{hoursText(r.transit_hours)}</dd>
              </>
            )}
          </dl>
          <p className="muted">
            Prices and times are estimates from sample data.
          </p>
        </aside>
      </div>
    </div>
  );
}
