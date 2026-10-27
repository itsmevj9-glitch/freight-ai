import { useEffect, useState } from 'react';
import api from '../../api';
import { apiError, dt, hoursText, money } from '../../utils/format';

const CAP = {
  available: ['✔ Capacity available', 'ok'],
  limited: ['! Limited capacity', 'warn'],
  full: ['✖ No capacity that week', 'bad'],
};

export default function RouteStep({ form, update, weightKg, errors, onEditJourney }) {
  const [state, setState] = useState({ loading: true, error: '', data: null });

  useEffect(() => {
    let alive = true;
    setState({ loading: true, error: '', data: null });
    api.get('routes/search/', {
      params: {
        origin: form.origin, destination: form.destination, cargo_category: form.category.id,
        weight_kg: weightKg, dispatch_date: form.dispatch_date,
      },
    })
      .then((r) => alive && setState({ loading: false, error: '', data: r.data }))
      .catch((e) => alive && setState({ loading: false, error: apiError(e), data: null }));
    return () => { alive = false; };
  }, [form.origin, form.destination, form.category.id, weightKg, form.dispatch_date]);

  if (state.loading) return <p className="muted">Finding freight services...</p>;
  if (state.error) return <div className="error-box" role="alert">{state.error}</div>;

  const { options, message, disclaimer } = state.data;
  const ok = options.filter((o) => o.suitable);
  const best = (key) => (ok.length > 1 ? ok.reduce((a, b) => (b[key] < a[key] ? b : a)).id : null);
  const tags = { cheapest: best('estimated_cost'), fastest: best('transit_hours'), steadiest: best('avg_delay_hours') };

  return (
    <>
      <h3>Compare freight services</h3>
      <p className="muted">{form.origin} to {form.destination}, dispatch around {form.dispatch_date}.</p>
      <div className="notice">{disclaimer}</div>
      {errors.route && <div className="error-box" role="alert">{errors.route}</div>}

      {message && (
        <div className="help-box">
          {message}{' '}
          <button type="button" className="link-btn" onClick={onEditJourney}>Change origin, destination or date</button>
        </div>
      )}

      <div className="route-list">
        {options.map((o) => {
          const selected = form.route?.id === o.id;
          const [capText, capTone] = CAP[o.capacity.status];
          return (
            <article key={o.id} className={`route-card ${selected ? 'selected' : ''} ${o.suitable ? '' : 'unsuitable'}`}>
              <header>
                <div>
                  <h4>{o.name}</h4>
                  <span className="tag status-booked">{o.service_label}</span>
                  {tags.cheapest === o.id && <span className="tag risk-low">Lowest price</span>}
                  {tags.fastest === o.id && <span className="tag status-dispatched">Fastest</span>}
                  {tags.steadiest === o.id && <span className="tag status-delivered">Smallest past delays</span>}
                </div>
                {o.is_simulated && <span className="muted">Sample data</span>}
              </header>

              <ol className="route-path" aria-label="Stops">
                {[o.origin, ...o.via, o.destination].map((s, i, a) => (
                  <li key={`${s}${i}`} className={i === 0 || i === a.length - 1 ? 'end' : ''}>{s}</li>
                ))}
              </ol>

              <dl className="route-facts">
                <div><dt>Estimated price</dt><dd>{money(o.estimated_cost)}</dd>
                  <small>An estimate. The final price is confirmed when approved.</small></div>
                <div><dt>Scheduled transit time</dt><dd>{hoursText(o.transit_hours)}</dd>
                  <small>From the timetable, not the actual time.</small></div>
                <div><dt>Past average delay</dt><dd>{o.avg_delay_hours} h</dd>
                  <small>History on this route. A prediction for your load comes after approval.</small></div>
                <div><dt>Scheduled arrival</dt><dd>{dt(o.scheduled_arrival)}</dd>
                  <small>Often closer to {dt(o.typical_arrival)} given past delays.</small></div>
              </dl>

              <p>
                <span className={`tag cap-${capTone}`}>{capText}</span>{' '}
                <small className="muted">
                  About {o.capacity.remaining_tonnes} of {o.capacity.weekly_capacity_tonnes} tonnes left that week. This is
                  indicative and is not a confirmed space for your goods.
                </small>
              </p>

              {o.restrictions.length > 0 && (
                <ul className="restrictions">{o.restrictions.map((r) => <li key={r}>{r}</li>)}</ul>
              )}
              {!o.suitable && (
                <div className="error-box">
                  <b>Not available for this booking:</b>
                  <ul>{o.unsuitable_reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                </div>
              )}

              <button type="button" className={`btn ${selected ? 'btn-accent' : 'btn-primary'}`}
                      disabled={!o.suitable} aria-pressed={selected}
                      onClick={() => update({ route: o })}>
                {selected ? '✔ Selected' : 'Choose this service'}
              </button>
            </article>
          );
        })}
      </div>
    </>
  );
}
