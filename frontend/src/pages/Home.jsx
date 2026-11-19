import { Link } from "react-router-dom";
import { getRole, isLoggedIn } from "../auth";

const features = [
  {
    icon: "🖼️",
    title: "Pick your goods by picture",
    text: "Choose cargo from image cards with plain-language examples. No freight jargon needed.",
  },
  {
    icon: "⚖️",
    title: "Compare routes side by side",
    text: "See price, scheduled time, past delays and capacity for each service before you decide.",
  },
  {
    icon: "✅",
    title: "Clear approval",
    text: "Every request is reviewed by an administrator. You see the decision and the reason.",
  },
  {
    icon: "📍",
    title: "Step-by-step tracking",
    text: "Follow a detailed timeline built for your route, with updates written by the operations team.",
  },
  {
    icon: "🤖",
    title: "AI delay prediction",
    text: "A machine-learning model estimates delay risk and says what is driving it. A prediction, never a promise.",
  },
  {
    icon: "💬",
    title: "Talk to support",
    text: "Ask about a booking or a delay in one place, and get replies with notifications.",
  },
];
const steps = [
  ["Choose cargo", "Pick the goods and enter quantity and weight"],
  ["Compare", "Review services by price, time and delay history"],
  ["Request", "Submit. An administrator approves or explains why not"],
  ["Track", "Follow every milestone with confirmed updates"],
  ["Stay informed", "Get alerts, predictions and replies"],
];

export default function Home() {
  const loggedIn = isLoggedIn();
  const admin = getRole() === "admin";

  return (
    <>
      <header className="hero">
        <div className="hero-inner">
          <span className="eyebrow">AI-assisted freight logistics</span>
          <h1>
            Freight booking and tracking that <span>makes sense</span>, powered
            by AI.
          </h1>
          <p className="lead">
            Book rail freight without needing to know the jargon, compare your
            options, and follow your shipment milestone by milestone, with delay
            predictions you can see the reasons for.
          </p>
          <div className="hero-actions">
            {loggedIn ? (
              <>
                <Link to="/dashboard" className="btn btn-accent">
                  Go to my dashboard
                </Link>
                {!admin && (
                  <Link to="/book" className="btn btn-outline">
                    Book freight
                  </Link>
                )}
              </>
            ) : (
              <>
                <Link to="/register" className="btn btn-accent">
                  Create a free account
                </Link>
                <Link to="/login" className="btn btn-outline">
                  Login
                </Link>
              </>
            )}
          </div>
          <div className="hero-stats">
            <div>
              <b>10</b>
              <span>cargo categories</span>
            </div>
            <div>
              <b>5 steps</b>
              <span>to a booking request</span>
            </div>
            <div>
              <b>20+</b>
              <span>tracked milestones per journey</span>
            </div>
          </div>
        </div>
      </header>

      <section className="section">
        <div className="panel">
          <h2>Everything from request to delivery</h2>
          <p className="sub">
            One place for customers and the operations team.
          </p>
          <div className="features">
            {features.map((f) => (
              <div className="feature" key={f.title}>
                <div className="icon" aria-hidden="true">
                  {f.icon}
                </div>
                <h3>{f.title}</h3>
                <p>{f.text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="section">
        <div className="panel">
          <h2>How it works</h2>
          <p className="sub">Five simple steps.</p>
          <div className="steps">
            {steps.map(([title, text], i) => (
              <div className="step" key={title}>
                <div className="num">{i + 1}</div>
                <h3>{title}</h3>
                <p>{text}</p>
              </div>
            ))}
          </div>
          {!loggedIn && (
            <div className="cta-band">
              <h3>Ready to try it?</h3>
              <p>Create an account to request your first booking.</p>
              <Link to="/register" className="btn btn-accent">
                Get started
              </Link>
            </div>
          )}
        </div>
      </section>

      <div className="note-strip">
        <div className="notice">
          <b>About the data:</b> this is a prototype. Routes, prices, capacity
          and past delays are clearly labelled sample data, and the delay model
          is trained on simulated shipments. Nothing here is live railway
          information. <Link to="/about">Read more</Link>
        </div>
      </div>
    </>
  );
}
