import { useEffect, useState } from 'react';
import api from '../../api';
import Field from '../../components/Field';
import { apiError, isoDay } from '../../utils/format';

export default function JourneyStep({ form, update, errors }) {
  const [network, setNetwork] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    api.get('routes/network/').then((r) => setNetwork(r.data.network)).catch((e) => setError(apiError(e)));
  }, []);

  if (error) return <div className="error-box" role="alert">{error}</div>;
  if (!network) return <p className="muted">Loading the route network...</p>;

  const origins = Object.keys(network);
  const destinations = network[form.origin] || [];

  const changeOrigin = (origin) =>
    update({ origin, destination: (network[origin] || []).includes(form.destination) ? form.destination : '' });

  return (
    <>
      <h3>Where is it going?</h3>
      <p className="muted">Only places with a listed freight service appear here.</p>
      <div className="form-grid">
        <Field label="From" error={errors.origin}>
          <select value={form.origin} onChange={(e) => changeOrigin(e.target.value)}>
            <option value="">Choose origin</option>
            {origins.map((o) => <option key={o}>{o}</option>)}
          </select>
        </Field>
        <Field label="To" error={errors.destination}>
          <select value={form.destination} onChange={(e) => update({ destination: e.target.value })}
                  disabled={!form.origin}>
            <option value="">{form.origin ? 'Choose destination' : 'Choose origin first'}</option>
            {destinations.map((d) => <option key={d}>{d}</option>)}
          </select>
        </Field>
        <Field label="Preferred dispatch date" error={errors.dispatch_date}
               help="The day you want the goods to leave. The administrator confirms the final time.">
          <input type="date" min={isoDay(0)} max={isoDay(180)} value={form.dispatch_date}
                 onChange={(e) => update({ dispatch_date: e.target.value })} />
        </Field>
      </div>
    </>
  );
}
