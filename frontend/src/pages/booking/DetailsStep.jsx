import Field from '../../components/Field';

export default function DetailsStep({ form, update, errors }) {
  const c = form.category;
  const toggle = (opt) => update({
    special_handling: form.special_handling.includes(opt)
      ? form.special_handling.filter((o) => o !== opt)
      : [...form.special_handling, opt],
  });

  return (
    <>
      <h3>Tell us about your goods</h3>
      <div className="help-box">
        <b>Quantity and weight are different things.</b> Quantity is how many {c.quantity_unit} you have.
        Weight is how heavy everything is together. {c.quantity_help}
      </div>

      <div className="form-grid">
        <Field label={`Number of ${c.quantity_unit}`} error={errors.quantity}>
          <input type="number" min="1" step="1" value={form.quantity}
                 onChange={(e) => update({ quantity: e.target.value })} />
        </Field>

        <Field label="Total weight of everything" error={errors.weight_value}>
          <div className="input-group">
            <input type="number" min="0" step="any" value={form.weight_value}
                   onChange={(e) => update({ weight_value: e.target.value })} />
            <select value={form.weight_unit} onChange={(e) => update({ weight_unit: e.target.value })}
                    aria-label="Weight unit">
              <option value="tonnes">tonnes</option>
              <option value="kg">kg</option>
            </select>
          </div>
        </Field>

        {c.show_volume && (
          <Field label="Volume in cubic metres (optional)" error={errors.volume_m3}
                 help="Length × width × height of the whole load. Leave blank if you do not know.">
            <input type="number" min="0" step="any" value={form.volume_m3}
                   onChange={(e) => update({ volume_m3: e.target.value })} />
          </Field>
        )}
      </div>

      <Field label="Describe your goods" error={errors.cargo_description}
             help={c.slug === 'other' ? 'Please give enough detail for an administrator to check it is suitable.' : 'For example: Basmati rice in 50 kg bags.'}>
        <textarea rows="3" value={form.cargo_description}
                  onChange={(e) => update({ cargo_description: e.target.value })} />
      </Field>

      {c.handling_options.length > 0 && (
        <fieldset className="check-list">
          <legend>Special handling (tick any that apply)</legend>
          {c.handling_options.map((o) => (
            <label key={o}>
              <input type="checkbox" checked={form.special_handling.includes(o)} onChange={() => toggle(o)} /> {o}
            </label>
          ))}
        </fieldset>
      )}

      <Field label="Anything else we should know? (optional)">
        <textarea rows="2" value={form.additional_instructions}
                  onChange={(e) => update({ additional_instructions: e.target.value })} />
      </Field>
    </>
  );
}
