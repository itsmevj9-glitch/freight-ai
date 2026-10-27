import CargoArt from '../../components/CargoArt';
import { dateOnly, dt, hoursText, money, tonnesText } from '../../utils/format';

export default function ReviewStep({ form, weightKg, goTo, update, error, errors }) {
  const c = form.category;
  const r = form.route;
  return (
    <>
      <h3>Review your request</h3>
      <p className="muted">Check everything. Submitting sends a request for approval. It does not confirm the booking.</p>
      {error && <div className="error-box" role="alert">{error}</div>}

      <section className="review-block">
        <div className="row-between"><h4>Cargo</h4><button type="button" className="link-btn" onClick={() => goTo(0)}>Edit</button></div>
        <div className="review-cargo"><span className="cargo-art small"><CargoArt slug={c.slug} /></span>
          <div><b>{c.name}</b><br />{form.cargo_description}</div></div>
        <p>{form.quantity} {c.quantity_unit} · {tonnesText(weightKg)}{form.volume_m3 && c.show_volume ? ` · ${form.volume_m3} m³` : ''}</p>
        {form.special_handling.length > 0 && <p>Special handling: {form.special_handling.join(', ')}</p>}
        {form.additional_instructions && <p className="muted">{form.additional_instructions}</p>}
        <button type="button" className="link-btn" onClick={() => goTo(1)}>Edit details</button>
      </section>

      <section className="review-block">
        <div className="row-between"><h4>Journey</h4><button type="button" className="link-btn" onClick={() => goTo(2)}>Edit</button></div>
        <p><b>{form.origin}</b> to <b>{form.destination}</b>, dispatch around {dateOnly(form.dispatch_date)}</p>
      </section>

      <section className="review-block">
        <div className="row-between"><h4>Freight service</h4><button type="button" className="link-btn" onClick={() => goTo(3)}>Edit</button></div>
        <p><b>{r.name}</b>{r.via.length > 0 && <> via {r.via.join(', ')}</>}</p>
        <table className="table">
          <tbody>
            <tr><th>Estimated price</th><td>{money(r.estimated_cost)}</td><td className="muted">Final price is confirmed by an administrator.</td></tr>
            <tr><th>Scheduled transit</th><td>{hoursText(r.transit_hours)}</td><td className="muted">Timetable, not actual.</td></tr>
            <tr><th>Scheduled arrival</th><td>{dt(r.scheduled_arrival)}</td><td className="muted">Past average delay is {r.avg_delay_hours} h.</td></tr>
            <tr><th>Capacity</th><td style={{ textTransform: 'capitalize' }}>{r.capacity.status}</td><td className="muted">Indicative only, not a confirmed booking.</td></tr>
          </tbody>
        </table>
      </section>

      <label className={`confirm ${errors.confirmed ? 'has-error' : ''}`}>
        <input type="checkbox" checked={form.confirmed} onChange={(e) => update({ confirmed: e.target.checked })} />
        I checked these details and understand that this is a request, not a confirmed booking.
      </label>
      {errors.confirmed && <small className="field-error" role="alert">{errors.confirmed}</small>}
    </>
  );
}
