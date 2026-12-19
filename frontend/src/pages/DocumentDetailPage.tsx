import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useParams } from "react-router-dom";
import { errorMessage } from "../api/client";
import { categories, docs, type DocDetail, type ReviewBody, type ReviewEntry } from "../api/endpoints";
import { StatusBadge } from "../components/StatusBadge";

interface CorrectionForm { label: string; reason: string; comment: string }

const REVIEWABLE = ["auto", "review", "unknown", "reviewed"];

export default function DocumentDetailPage() {
  const docId = Number(useParams().id);
  const [doc, setDoc] = useState<DocDetail | null>(null);
  const [history, setHistory] = useState<ReviewEntry[]>([]);
  const [options, setOptions] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const { register, handleSubmit, reset } = useForm<CorrectionForm>();

  const load = async () => {
    try {
      const [detail, cats, past] = await Promise.all([
        docs.get(docId),
        categories.list(),
        docs.reviews(docId).catch(() => [] as ReviewEntry[]),
      ]);
      setDoc(detail);
      setHistory(past);
      setOptions([...cats.map((c) => c.name), "Other"]);
      reset({ label: "", reason: "", comment: "" });
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  useEffect(() => { void load(); }, [docId]); // eslint-disable-line react-hooks/exhaustive-deps

  const submit = async (body: ReviewBody) => {
    setError("");
    setMessage("");
    setBusy(true);
    try {
      const saved = await docs.review(docId, body);
      setMessage(`Saved. ${saved.filename} is filed as ${saved.final_label}.`);
      await load();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  // Mirrors the server's rules, so the person sees the reason before a round trip.
  const correct = async (v: CorrectionForm) => {
    const predicted = doc?.label ?? "";
    if (!v.label) return setError("Choose a category.");
    if (v.label === predicted) return setError("That is the classifier's answer. Approve it instead.");
    if (predicted && !v.reason.trim()) return setError("Give a reason when you correct the classifier's label.");
    return submit({ label: v.label, decision: "correct", reason: v.reason.trim(), comment: v.comment });
  };

  const download = async () => {
    try {
      const blob = await docs.download(docId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = doc?.filename ?? "document";
      link.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  if (!doc) {
    return error ? <div className="alert alert-danger">{error}</div> : <p className="text-secondary">Loading…</p>;
  }

  const predicted = doc.label || "";
  const canReview = REVIEWABLE.includes(doc.status);

  return (
    <>
      <div className="d-flex flex-wrap align-items-center gap-3 mb-1">
        <h1 className="page-title mb-0">{doc.filename}</h1>
        <StatusBadge status={doc.status} />
        <button type="button" className="btn btn-sm btn-outline-dark ms-auto" onClick={download}>Download original</button>
      </div>
      <p className="muted small mb-3">
        Method {doc.method || "none"}, confidence {Math.round(doc.confidence * 100)}%, model version {doc.model_version ?? "none"}
      </p>
      {doc.reason && <p className="mb-3">{doc.reason}</p>}
      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}

      <div className="row g-4">
        <div className="col-lg-7">
          <h2 className="h6 mb-2">Extracted text</h2>
          <div className="reading">{doc.excerpt || "No text was extracted from this document."}</div>
          {doc.evidence && <blockquote className="evidence mb-0">{doc.evidence}</blockquote>}
        </div>
        <div className="col-lg-5">
          <div className="panel mb-4">
            <h2 className="h6 mb-3">Decision</h2>
            {doc.status === "reviewed" && <p className="small">Filed as {doc.final_label}.</p>}
            {canReview && predicted && predicted !== "Other" && (
              <button type="button" className="btn btn-primary w-100 mb-3" disabled={busy}
                      onClick={() => submit({ decision: "approve" })}>
                Approve {predicted}
              </button>
            )}
            {canReview && (
              <form onSubmit={handleSubmit(correct)} noValidate>
                <label className="form-label" htmlFor="label">{predicted ? "Correct to" : "Category"}</label>
                <select id="label" className="form-select mb-3" {...register("label", { required: true })}>
                  <option value="">Choose a category</option>
                  {options.map((o) => <option key={o} value={o}>{o}</option>)}
                </select>
                {predicted && (
                  <>
                    <label className="form-label" htmlFor="reason">Reason for the correction</label>
                    <textarea id="reason" className="form-control mb-3" rows={2} {...register("reason")} />
                  </>
                )}
                <label className="form-label" htmlFor="comment">Comment (optional)</label>
                <textarea id="comment" className="form-control mb-3" rows={2} {...register("comment")} />
                <button type="submit" className="btn btn-outline-dark w-100" disabled={busy}>
                  {predicted ? "Save correction" : "Save category"}
                </button>
              </form>
            )}
          </div>
          <div className="panel mb-4">
            <h2 className="h6 mb-2">Classification steps</h2>
            {doc.stages.length === 0 && <p className="small text-secondary mb-0">No steps were recorded.</p>}
            <ol className="small ps-3 mb-0">
              {doc.stages.map((s, i) => (
                <li key={i}>{s.method}: {s.label || "no label"}, {Math.round(s.confidence * 100)}%</li>
              ))}
            </ol>
          </div>
          <div className="panel">
            <h2 className="h6 mb-2">Review history</h2>
            {history.length === 0 && <p className="small text-secondary mb-0">No decisions yet.</p>}
            <ul className="list-unstyled small mb-0">
              {history.map((h) => (
                <li key={h.id} className="mb-2">
                  <strong>{h.reviewer_email}</strong> {h.decision === "approve" ? "approved" : "corrected"} to {h.label}
                  {h.decision === "correct" && h.previous_label && <> (classifier said {h.previous_label})</>}
                  {h.reason && <div className="text-secondary">Reason: {h.reason}</div>}
                  {h.comment && <div className="text-secondary">Comment: {h.comment}</div>}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
      <Link to="/documents" className="d-inline-block mt-4">Back to documents</Link>
    </>
  );
}
