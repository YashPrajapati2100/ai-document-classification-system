import { useEffect, useState } from "react";
import { errorMessage } from "../api/client";
import { users, type ManagedUser } from "../api/endpoints";

const ROLES = ["org_admin", "document_manager", "reviewer"];

export default function UsersPage() {
  const [rows, setRows] = useState<ManagedUser[] | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    users.list().then(setRows).catch((e) => setError(errorMessage(e)));
  }, []);

  const change = async (u: ManagedUser, body: { role?: string; is_active?: boolean }) => {
    setError("");
    setMessage("");
    try {
      const saved = await users.update(u.id, body);
      setRows((current) => (current ?? []).map((r) => (r.id === saved.id ? saved : r)));
      setMessage(`Saved ${saved.email}.`);
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  if (!rows) return error ? <div className="alert alert-danger">{error}</div> : <p className="text-secondary">Loading…</p>;

  return (
    <div>
      <h1 className="page-title">Users</h1>
      <p className="text-secondary">People who can sign in to this organization. Changes take effect at once.</p>
      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}
      <div className="table-responsive">
        <table className="table align-middle">
          <thead>
            <tr><th>Email</th><th>Role</th><th>Status</th><th className="text-end">Action</th></tr>
          </thead>
          <tbody>
            {rows.map((u) => (
              <tr key={u.id}>
                <td>{u.email}</td>
                <td>
                  <select aria-label={`Role for ${u.email}`} className="form-select form-select-sm" value={u.role}
                          onChange={(e) => change(u, { role: e.target.value })}>
                    {ROLES.map((r) => <option key={r} value={r}>{r.replace("_", " ")}</option>)}
                  </select>
                </td>
                <td>{u.is_active ? "Active" : "Deactivated"}</td>
                <td className="text-end">
                  <button type="button" className="btn btn-sm btn-outline-dark" onClick={() => change(u, { is_active: !u.is_active })}>
                    {u.is_active ? "Deactivate" : "Activate"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
