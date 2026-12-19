import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { errorMessage } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { analytics, review, type ReviewSummary, type Summary } from "../api/endpoints";

function AdminDashboard() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    analytics.summary().then(setSummary).catch((e) => setError(errorMessage(e)));
  }, []);

  if (error) return <div className="alert alert-warning">{error}</div>;
  if (!summary) return <p className="text-secondary">Loading…</p>;

  const counts = summary.by_status;
  const stats: [string, string | number][] = [
    ["Documents", summary.total],
    ["Classified automatically", counts.auto ?? 0],
    ["Waiting for a person", (counts.review ?? 0) + (counts.unknown ?? 0)],
    ["Failed", counts.failed ?? 0],
    [
      "Reviewer agreement",
      summary.reviewer_agreement === null ? "No reviews yet" : `${Math.round(summary.reviewer_agreement * 100)}%`,
    ],
  ];
  const chart = Object.entries(counts).map(([name, count]) => ({ name, count }));

  return (
    <>
      <h1 className="page-title">Overview</h1>
      <div className="stat-row">
        {stats.map(([label, value]) => (
          <div key={label}>
            <div className="stat-value">{value}</div>
            <div className="stat-label">{label}</div>
          </div>
        ))}
      </div>
      {summary.total === 0 ? (
        <div className="panel text-center py-5">
          <h2 className="h5 mb-2">No documents yet</h2>
          <p className="text-secondary mb-3">Upload a PDF, scan, image, Word file or text file to see it classified here.</p>
          <Link to="/upload" className="btn btn-primary">Upload your first document</Link>
        </div>
      ) : (
      <>
      <h2 className="h6 mb-2">Documents by status</h2>
      <div style={{ height: 260 }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={chart}>
            <XAxis dataKey="name" />
            <YAxis allowDecimals={false} />
            <Tooltip />
            <Bar dataKey="count" fill="#1f6b5c" />
          </BarChart>
        </ResponsiveContainer>
      </div>
      </>
      )}
    </>
  );
}

export default function DashboardPage() {
  const { me } = useAuth();
  return me?.role === "reviewer" ? <ReviewerDashboard /> : <AdminDashboard />;
}

function ReviewerDashboard() {
  const [summary, setSummary] = useState<ReviewSummary | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    review.summary().then(setSummary).catch((e) => setError(errorMessage(e)));
  }, []);

  if (error) return <div className="alert alert-warning">{error}</div>;
  if (!summary) return <p className="text-secondary">Loading…</p>;
  return (
    <div>
      <h1 className="page-title">Your review queue</h1>
      <div className="row g-3">
        <div className="col-sm-6">
          <div className="card p-3">
            <div className="stat-value">{summary.pending}</div>
            <div className="stat-label">Waiting for a person</div>
          </div>
        </div>
        <div className="col-sm-6">
          <div className="card p-3">
            <div className="stat-value">{summary.reviewed_by_me}</div>
            <div className="stat-label">Reviewed by you</div>
          </div>
        </div>
      </div>
    </div>
  );
}
