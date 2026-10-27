export default function Field({ label, error, help, children }) {
  return (
    <div className={`field ${error ? 'has-error' : ''}`}>
      <label>{label}</label>
      {children}
      {help && <small className="muted">{help}</small>}
      {error && <small className="field-error" role="alert">{error}</small>}
    </div>
  );
}
