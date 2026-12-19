import { useEffect, useState } from "react";
import { errorMessage } from "../api/client";
import { jobs, type Job } from "../api/endpoints";

const TONE: Record<string, string> = { succeeded: "accept", failed: "fail", running: "neutral", queued: "neutral" };
const STATES = ["queued", "running", "succeeded", "failed"];

export default function JobsPage() {
  const [rows, setRows] = useState<Job[]>([]);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = () =>
    jobs.list().then(setRows).catch((e) => setError(errorMessage(e))).finally(() => setLoading(false));

  useEffect(() => { void load(); }, []);

  const retry = async (id: number) => {
    setError("");
    try {
      await jobs.retry(id);
      await load();
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  const visible = filter ? rows.filter((j) => j.state === filter) : rows;

  return (
    <>
      <div className="d-flex flex-wrap justify-content-between align-items-end gap-3 mb-3">
        <h1 className="page-title mb-0">Processing</h1>
        <select className="form-select form-select-sm w-auto" aria-label="Filter by state"
          value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="">All states</option>
          {STATES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
      </div>
      {error && <div className="alert alert-danger">{error}</div>}
      {loading && <p className="text-secondary">Loading…</p>}
      {!loading && visible.length === 0 && <p className="text-secondary">No processing jobs match this filter.</p>}
      {visible.length > 0 && (
        <table className="table align-middle">
          <thead>
            <tr><th>File</th><th>State</th><th className="text-end">Attempts</th><th>Error</th><th /></tr>
          </thead>
          <tbody>
            {visible.map((j) => (
              <tr key={j.id}>
                <td>{j.filename}</td>
                <td><span className={`status status-${TONE[j.state] ?? "neutral"}`}>{j.state}</span></td>
                <td className="text-end tabular">{j.attempts}</td>
                <td className="small text-secondary">{j.error || "None"}</td>
                <td className="text-end">
                  {j.state === "failed" && (
                    <button type="button" className="btn btn-sm btn-outline-dark" onClick={() => retry(j.id)}>
                      Retry
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
