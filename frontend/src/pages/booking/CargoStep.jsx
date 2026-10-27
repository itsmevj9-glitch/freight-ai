import CargoArt from '../../components/CargoArt';

export default function CargoStep({ categories, form, update, errors }) {
  const pick = (c) => update(c.id === form.category?.id ? {} : { category: c, special_handling: [] });

  return (
    <>
      <h3>What are you sending?</h3>
      <p className="muted">Pick the picture closest to your goods. You will describe them in detail on the next step.</p>
      {errors.category && <div className="error-box" role="alert">{errors.category}</div>}

      <div className="cargo-grid" role="radiogroup" aria-label="Cargo category">
        {categories.map((c) => {
          const selected = form.category?.id === c.id;
          return (
            <div key={c.id} className={`cargo-card ${selected ? 'selected' : ''}`}>
              <button type="button" role="radio" aria-checked={selected} className="cargo-pick"
                      onClick={() => pick(c)} title={`${c.summary} Examples: ${c.examples}`}>
                <span className="cargo-art"><CargoArt slug={c.slug} /></span>
                <strong>{c.name}</strong>
                <span className="muted">{c.summary}</span>
                <span className={`cargo-check ${selected ? 'on' : ''}`}>{selected ? '✔ Selected' : 'Select'}</span>
              </button>
              <details>
                <summary>Examples and handling</summary>
                <p><b>Examples:</b> {c.examples}</p>
                {c.handling_notes && <p><b>Handling:</b> {c.handling_notes}</p>}
                <p className="muted">Not every service carries every cargo type. You will see what is available for your route.</p>
              </details>
            </div>
          );
        })}
      </div>
    </>
  );
}
