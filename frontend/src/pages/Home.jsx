import { Link } from "react-router-dom";

const features = [
  {
    icon: "📦",
    title: "Easy booking",
    text: "Enter origin, destination and cargo details and get a unique shipment ID instantly.",
  },
  {
    icon: "📍",
    title: "Milestone tracking",
    text: "Follow every shipment from Booked to Delivered with expected and actual times.",
  },
  {
    icon: "🚨",
    title: "Smart alerts",
    text: "Overdue milestones are flagged automatically so problems surface early.",
  },
  {
    icon: "🤖",
    title: "AI delay prediction",
    text: "A machine-learning model estimates the risk of delay before it happens.",
  },
];

const steps = [
  ["Book", "Submit your freight details"],
  ["Track", "Watch milestones update"],
  ["Predict", "See the delay risk"],
  ["Decide", "Compare cost and time"],
];

export default function Home() {
  const loggedIn = !!localStorage.getItem("access");

  return (
    <>
      <header className="hero">
        <h1>
          Smarter freight logistics, powered by <span>AI</span>
        </h1>
        <p>
          Book shipments, track every milestone and predict delays before they
          happen, all in one place.
        </p>
        <div className="hero-actions">
          {loggedIn ? (
            <Link to="/shipments" className="btn btn-accent">
              Go to my shipments
            </Link>
          ) : (
            <>
              <Link to="/register" className="btn btn-accent">
                Create free account
              </Link>
              <Link to="/login" className="btn btn-outline">
                Login
              </Link>
            </>
          )}
        </div>
      </header>

      <section className="section">
        <h2>Everything you need to manage freight</h2>
        <p className="sub">
          From booking to delivery, with intelligence built in.
        </p>
        <div className="features">
          {features.map((f) => (
            <div className="feature" key={f.title}>
              <div className="icon">{f.icon}</div>
              <h3>{f.title}</h3>
              <p>{f.text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="about-section">
        <div className="about-overlay">
          <div className="about-content">
            <span className="about-label">ABOUT OUR PROJECT</span>

            <h2>
              Making Freight Logistics
              <span> Smarter with AI</span>
            </h2>

            <p>
              AI-Assisted Freight Logistics and Shipment Intelligence System is
              designed to simplify shipment management through digital booking,
              milestone tracking, intelligent alerts, and AI-based delay
              prediction.
            </p>

            <p>
              Our goal is to improve shipment visibility, reduce manual effort,
              and help users make informed transportation decisions.
            </p>

            <Link to="/register" className="btn btn-accent">
              Get Started →
            </Link>
          </div>
        </div>
      </section>

      <footer className="footer">
        AI-Assisted Freight Logistics and Shipment Intelligence System ·
      </footer>
    </>
  );
}
