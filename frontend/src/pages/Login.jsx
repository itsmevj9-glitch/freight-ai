import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import api from "../api";
import { saveSession } from "../auth";

export default function Login() {
  const [form, setForm] = useState({ username: "", password: "" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const { data } = await api.post("login/", form);
      saveSession(data.access);
      navigate("/dashboard");
    } catch (err) {
      setError(
        err.response
          ? "Invalid username or password"
          : "Cannot reach the server. Check that the backend is running.",
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="auth-wrap">
      <form className="auth-card" onSubmit={submit}>
        <h2>Welcome back</h2>
        <p className="sub">Login to manage your shipments</p>

        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}

        <div className="field">
          <label>Username</label>
          <input
            value={form.username}
            onChange={set("username")}
            placeholder="Enter your username"
            required
          />
        </div>
        <div className="field">
          <label>Password</label>
          <input
            type="password"
            value={form.password}
            onChange={set("password")}
            placeholder="Enter your password"
            required
          />
        </div>

        <button className="btn btn-primary btn-block" disabled={loading}>
          {loading ? "Logging in..." : "Login"}
        </button>

        <p className="auth-switch">
          New here? <Link to="/register">Create an account</Link>
        </p>
      </form>
    </div>
  );
}
