import { useEffect, useState } from "react";
import { errorMessage } from "../api/client";
import { audit, type AuditEntry } from "../api/endpoints";

export default function AuditLogPage() {
  const [entries, setEntries] = useState<AuditEntry[] | null>(null);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  const [loadingMore, setLoadingMore] = useState(false);
  const [exhausted, setExhausted] = useState(false);

  useEffect(() => {
    audit.list().then(setEntries).catch((e) => setError(errorMessage(e)));
  }, []);

  const loadOlder = () => {
    if (!entries || entries.length === 0) return;
    setLoadingMore(true);
    audit
      .list(entries[entries.length - 1].id)
      .then((older) => {
        setEntries([...entries, ...older]);
        if (older.length < 50) setExhausted(true);
      })
      .catch((e) => setError(errorMessage(e)))
      .finally(() => setLoadingMore(false));
  };

  if (error) return <div className="alert alert-warning">{error}</div>;
  if (!entries) return <p className="text-secondary">Loading…</p>;

  const needle = filter.trim().toLowerCase();
  const shown = needle
    ? entries.filter((e) => `${e.action} ${e.detail} ${e.user_email}`.toLowerCase().includes(needle))
    : entries;

  return (
    <div>
      <h1 className="page-title">Audit log</h1>
      <p className="text-secondary">Sensitive actions in your organization, newest first.</p>
      <label className="form-label" htmlFor="audit-filter">Filter loaded entries</label>
      <input id="audit-filter" className="form-control mb-3" value={filter} onChange={(e) => setFilter(e.target.value)} />
      <div className="table-responsive">
        <table className="table align-middle">
          <thead>
            <tr><th>When</th><th>Who</th><th>Action</th><th>Detail</th></tr>
          </thead>
          <tbody>
            {shown.map((e) => (
              <tr key={e.id}>
                <td className="tabular small">{new Date(e.created_at).toLocaleString()}</td>
                <td>{e.user_email}</td>
                <td><code>{e.action}</code></td>
                <td>{e.detail}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!exhausted && (
        <button type="button" className="btn btn-outline-secondary" onClick={loadOlder} disabled={loadingMore}>
          {loadingMore ? "Loading…" : "Load older entries"}
        </button>
      )}
    </div>
  );
}
