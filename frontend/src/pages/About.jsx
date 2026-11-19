import { Link } from "react-router-dom";

export default function About() {
  return (
    <div className="page">
      <div className="panel prose">
        <h2 style={{ marginTop: 0 }}>About FreightAI</h2>
        <p>
          FreightAI is a web application for booking and following rail freight.
          It was built as a main project, around one idea: a freight system
          should be understandable to someone who has never booked freight
          before, and should help people make better decisions, not just record
          what happened.
        </p>

        <h2>How a shipment moves through the system</h2>
        <ul>
          <li>
            <b>Request.</b> A customer picks their goods from pictures, enters
            quantity and weight, compares available services, and submits a
            request.
          </li>
          <li>
            <b>Approval.</b> An administrator reviews the request, checks
            capacity and any service disruptions, then approves it or rejects it
            with a written reason.
          </li>
          <li>
            <b>Tracking.</b> An approved booking becomes a shipment with a
            detailed timeline that depends on its route and cargo. The
            operations team records each step and explains any delay.
          </li>
          <li>
            <b>Prediction.</b> A machine-learning model estimates the chance and
            size of a delay, and shows which factors drive it.
          </li>
          <li>
            <b>Support.</b> Customers and administrators talk in one place, with
            alerts for the events that matter.
          </li>
        </ul>

        <h2>Confirmed information and predictions are kept apart</h2>
        <p>
          The plan and the latest estimate are recorded by people. The AI
          prediction is a separate estimate from a model and is always labelled
          that way. A booking approval is never rewritten when something goes
          wrong later. Problems during transport are recorded as separate
          issues.
        </p>

        <h2>What is simulated</h2>
        <p>
          Routes, prices, capacity, past delays and the training data for the
          model are sample data made for this prototype. There is no connection
          to live railway systems, train positions, weather or track conditions.
          The model's accuracy on simulated data shows that it can learn the
          patterns it was given, not that it predicts real-world delays.
        </p>

        <p style={{ marginTop: 24 }}>
          <Link to="/" className="btn btn-secondary">
            Back to home
          </Link>
        </p>
      </div>
    </div>
  );
}
