import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { errorMessage } from "../api/client";
import { docs, type Doc } from "../api/endpoints";
import { StatusBadge } from "../components/StatusBadge";

interface Item { key: number; name: string; progress: number; doc?: Doc; error?: string }

const FINAL = ["auto", "review", "unknown", "reviewed", "failed", "duplicate"];
const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export default function UploadPage() {
  const [items, setItems] = useState<Item[]>([]);
  const [dragging, setDragging] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const nextKey = useRef(0);

  const update = (key: number, patch: Partial<Item>) =>
    setItems((prev) => prev.map((item) => (item.key === key ? { ...item, ...patch } : item)));

  // Uploads are queued. Poll until a worker has classified the document.
  const watch = async (key: number, id: number) => {
    for (let attempt = 0; attempt < 120; attempt++) {
      await sleep(1000);
      try {
        const doc = await docs.get(id);
        update(key, { doc });
        if (FINAL.includes(doc.status)) return;
      } catch (e) {
        update(key, { error: errorMessage(e) });
        return;
      }
    }
  };

  const upload = async (files: File[]) => {
    for (const file of files) {
      const key = nextKey.current++;
      setItems((prev) => [{ key, name: file.name, progress: 0 }, ...prev]);
      try {
        const doc = await docs.upload(file, (progress) => update(key, { progress }));
        update(key, { doc, progress: 100 });
        if (!FINAL.includes(doc.status)) void watch(key, doc.id);
      } catch (e) {
        update(key, { error: errorMessage(e), progress: 100 });
      }
    }
  };

  const onFiles = (list: FileList | null) => {
    if (list && list.length > 0) void upload(Array.from(list));
  };

  return (
    <>
      <h1 className="page-title">Upload</h1>
      <div
        className={`drop-zone${dragging ? " active" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); onFiles(e.dataTransfer.files); }}
      >
        <p className="mb-3">Drop files here, or choose them from your computer.</p>
        <button type="button" className="btn btn-primary" onClick={() => picker.current?.click()}>
          Choose files
        </button>
        <input ref={picker} type="file" multiple hidden aria-label="Choose files"
          accept=".pdf,.jpg,.jpeg,.png,.docx,.txt,.csv,.json,.eml" onChange={(e) => onFiles(e.target.files)} />
        <p className="small text-secondary mt-3 mb-0">
          PDF, scanned PDF, JPG, PNG, DOCX, TXT, CSV, JSON, EML. Up to 20 MB each.
        </p>
      </div>

      {items.length > 0 && (
        <table className="table table-sm align-middle mt-4">
          <thead>
            <tr><th>File</th><th>Upload</th><th>Status</th><th>Label</th><th className="text-end">Confidence</th></tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.key}>
                <td>{item.doc ? <Link to={`/documents/${item.doc.id}`}>{item.name}</Link> : item.name}</td>
                <td style={{ minWidth: 120 }}>
                  <div className="progress" role="progressbar" aria-valuenow={item.progress} aria-valuemin={0} aria-valuemax={100}>
                    <div className="progress-bar bg-secondary" style={{ width: `${item.progress}%` }} />
                  </div>
                </td>
                <td>
                  {item.error ? (
                    <span className="text-danger small">{item.error}</span>
                  ) : item.doc ? (
                    <StatusBadge status={item.doc.status} />
                  ) : (
                    <span className="text-secondary small">Uploading</span>
                  )}
                </td>
                <td>{item.doc?.final_label || item.doc?.label || "—"}</td>
                <td className="text-end tabular">{item.doc ? `${Math.round(item.doc.confidence * 100)}%` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
