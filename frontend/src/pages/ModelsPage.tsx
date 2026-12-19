import { useEffect, useState } from "react";
import { errorMessage } from "../api/client";
import { models, type ModelDetail, type ModelVersion } from "../api/endpoints";

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "n/a" : `${Math.round(v * 100)}%`);
const two = (v: number) => v.toFixed(2);

export default function ModelsPage() {
  const [versions, setVersions] = useState<ModelVersion[]>([]);
  const [selected, setSelected] = useState<ModelDetail | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const refresh = async (version?: number) => {
    try {
      const list = await models.list();
      setVersions(list);
      const target = version ?? list[0]?.version;
      setSelected(target === undefined ? null : await models.get(target));
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  useEffect(() => { void refresh(); }, []);

  const train = async () => {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const result = await models.train();
      setConfirming(false);
      setMessage(`Trained version ${result.version}. Review its metrics, then make it active.`);
      await refresh(result.version);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const activate = async (version: number) => {
    setError("");
    setMessage("");
    try {
      await models.activate(version);
      setMessage(`Version ${version} is now active.`);
      await refresh(version);
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  const m = selected?.metrics;
  return (
    <>
      <div className="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-3">
        <h1 className="page-title mb-0">Models</h1>
        {confirming ? (
          <div className="d-flex flex-wrap align-items-center gap-2">
            <span className="small">Training creates a new version. It becomes active only after you approve it.</span>
            <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={train}>Train now</button>
            <button type="button" className="btn btn-outline-secondary btn-sm" onClick={() => setConfirming(false)}>Cancel</button>
          </div>
        ) : (
          <button type="button" className="btn btn-outline-dark btn-sm" onClick={() => setConfirming(true)}>
            Train new version
          </button>
        )}
      </div>
      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}

      {versions.length === 0 ? (
        <p className="text-secondary">
          No models yet. Review at least three documents in each of two categories, then train the first version.
        </p>
      ) : (
        <div className="row g-4">
          <div className="col-md-4">
            <div className="list-group">
              {versions.map((v) => (
                <button key={v.version} type="button" onClick={() => refresh(v.version)}
                  className={`list-group-item list-group-item-action d-flex justify-content-between align-items-center${
                    selected?.version === v.version ? " active" : ""}`}>
                  <span>
                    Version {v.version}
                    <span className="d-block small opacity-75">{new Date(v.created_at).toLocaleString()}</span>
                  </span>
                  {v.is_active && <span className="badge bg-success">Active</span>}
                </button>
              ))}
            </div>
          </div>
          <div className="col-md-8">
            {selected && m && (
              <>
                <div className="stat-row">
                  <div><div className="stat-value">{pct(m.accuracy)}</div><div className="stat-label">Accuracy</div></div>
                  <div><div className="stat-value">{pct(m.macro_f1)}</div><div className="stat-label">Macro F1</div></div>
                  <div>
                    <div className="stat-value">{pct(m.auto_precision)}</div>
                    <div className="stat-label">Precision when auto-accepting (category thresholds)</div>
                  </div>
                  <div><div className="stat-value">{pct(m.auto_coverage)}</div><div className="stat-label">Share auto-accepted</div></div>
                </div>
                <p className="small text-secondary">
                  Trained on {m.n_train} documents and tested on {m.n_test}.{" "}
                  {m.calibration.method === "sigmoid"
                    ? `Calibration error fell from ${pct(m.calibration.ece_raw)} to ${pct(m.calibration.ece_calibrated)}.`
                    : "Not calibrated: each category needs more examples for cross-validation."}
                </p>

                <h2 className="h6 mt-4">Per category</h2>
                <table className="table table-sm align-middle">
                  <thead>
                    <tr>
                      <th>Category</th><th className="text-end">Precision</th><th className="text-end">Recall</th>
                      <th className="text-end">F1</th><th className="text-end">Examples</th>
                    </tr>
                  </thead>
                  <tbody>
                    {m.labels.map((label) => {
                      const row = m.per_class[label];
                      return (
                        <tr key={label}>
                          <td>{label}</td>
                          <td className="text-end tabular">{two(row.precision)}</td>
                          <td className="text-end tabular">{two(row.recall)}</td>
                          <td className="text-end tabular">{two(row["f1-score"])}</td>
                          <td className="text-end tabular">{row.support}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>

                <h2 className="h6 mt-4">Confusion matrix</h2>
                <p className="small text-secondary">Rows are the correct category. Columns are what the model predicted.</p>
                <table className="table table-sm text-center">
                  <thead>
                    <tr>
                      <th className="text-start">Actual / predicted</th>
                      {m.labels.map((l) => <th key={l}>{l}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {m.confusion_matrix.map((row, i) => (
                      <tr key={m.labels[i]}>
                        <th className="text-start">{m.labels[i]}</th>
                        {row.map((count, j) => (
                          <td key={j} className={`tabular ${i === j ? "fw-semibold" : count > 0 ? "matrix-miss" : ""}`}>
                            {count}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>

                {!selected.is_active && (
                  <button type="button" className="btn btn-primary" onClick={() => activate(selected.version)}>
                    Make version {selected.version} active
                  </button>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </>
  );
}
