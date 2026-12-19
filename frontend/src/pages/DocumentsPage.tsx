import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { errorMessage } from "../api/client";
import { docs, type Doc } from "../api/endpoints";
import { StatusBadge } from "../components/StatusBadge";

const NEEDS_PERSON = ["review", "unknown"];
const STATUSES = ["auto", "review", "unknown", "reviewed", "failed", "duplicate"];

export default function DocumentsPage({ mode }: { mode: "all" | "review" }) {
  const [rows, setRows] = useState<Doc[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");

  useEffect(() => {
    docs.list().then(setRows).catch((e) => setError(errorMessage(e))).finally(() => setLoading(false));
  }, []);

  const visible = useMemo(
    () =>
      rows.filter((d) => {
        if (mode === "review" && !NEEDS_PERSON.includes(d.status)) return false;
        if (status && d.status !== status) return false;
        return d.filename.toLowerCase().includes(search.trim().toLowerCase());
      }),
    [rows, mode, status, search],
  );

  return (
    <>
      <div className="d-flex flex-wrap justify-content-between align-items-end gap-3 mb-3">
        <h1 className="page-title mb-0">{mode === "review" ? "Review queue" : "Documents"}</h1>
        <div className="d-flex gap-2">
          {mode === "all" && (
            <select className="form-select form-select-sm" aria-label="Filter by status"
              value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All statuses</option>
              {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          )}
          <input className="form-control form-control-sm" placeholder="Search by file name"
            aria-label="Search by file name" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
      </div>
      {error && <div className="alert alert-danger">{error}</div>}
      {loading && <p className="text-secondary">Loading…</p>}
      {!loading && visible.length === 0 && (
        <p className="text-secondary">
          {mode === "review" ? "Nothing is waiting for a person." : "No documents yet. Upload some to start."}
        </p>
      )}
      {visible.length > 0 && (
        <table className="table table-hover align-middle">
          <thead>
            <tr><th>File</th><th>Status</th><th>Label</th><th className="text-end">Confidence</th><th>Method</th></tr>
          </thead>
          <tbody>
            {visible.map((d) => (
              <tr key={d.id}>
                <td><Link to={`/documents/${d.id}`}>{d.filename}</Link></td>
                <td><StatusBadge status={d.status} /></td>
                <td>{d.final_label || d.label || "—"}</td>
                <td className="text-end tabular">{Math.round(d.confidence * 100)}%</td>
                <td>{d.method || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
