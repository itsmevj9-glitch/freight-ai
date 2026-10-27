import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import api from "../api";

export default function Register() {
  const [form, setForm] = useState({
    username: "",
    email: "",
    password: "",
    confirm: "",
  });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    if (form.password !== form.confirm) {
      setError("Passwords do not match");
      return;
    }
    setLoading(true);
    try {
      await api.post("register/", {
        username: form.username,
        email: form.email,
        password: form.password,
      });
      navigate("/login");
    } catch (err) {
      // DRF returns errors like { username: ["A user with that username already exists."] }
      const data = err.response?.data;
      const first = data && Object.values(data)[0];
      setError(
        Array.isArray(first)
          ? first[0]
          : "Registration failed. Please try again.",
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="auth-wrap">
      <form className="auth-card" onSubmit={submit}>
        <h2>Create your account</h2>
        <p className="sub">Start booking and tracking shipments</p>

        {error && <div className="error-box">{error}</div>}

        <div className="field">
          <label>Username</label>
          <input
            value={form.username}
            onChange={set("username")}
            placeholder="Choose a username"
            required
          />
        </div>
        <div className="field">
          <label>Email</label>
          <input
            type="email"
            value={form.email}
            onChange={set("email")}
            placeholder="you@example.com"
            required
          />
        </div>
        <div className="field">
          <label>Password</label>
          <input
            type="password"
            value={form.password}
            onChange={set("password")}
            placeholder="Create a password"
            minLength={8}
            required
          />
        </div>
        <div className="field">
          <label>Confirm password</label>
          <input
            type="password"
            value={form.confirm}
            onChange={set("confirm")}
            placeholder="Repeat your password"
            required
          />
        </div>

        <button className="btn btn-primary btn-block" disabled={loading}>
          {loading ? "Creating account..." : "Register"}
        </button>

        <p className="auth-switch">
          Already have an account? <Link to="/login">Login</Link>
        </p>
      </form>
    </div>
  );
}
