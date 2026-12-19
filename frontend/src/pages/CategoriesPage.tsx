import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { errorMessage } from "../api/client";
import { categories, type Category } from "../api/endpoints";

interface Form {
  name: string;
  description: string;
  keywords: string;
  auto: number;
  unknown: number;
  always: boolean;
}

const BLANK: Form = { name: "", description: "", keywords: "", auto: 90, unknown: 50, always: false };

const toForm = (c: Category): Form => ({
  name: c.name,
  description: c.description,
  keywords: c.keywords.join(", "),
  auto: Math.round(c.auto_threshold * 100),
  unknown: Math.round(c.unknown_below * 100),
  always: c.always_review,
});

export default function CategoriesPage() {
  const [rows, setRows] = useState<Category[]>([]);
  const [editing, setEditing] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const {
    register, handleSubmit, reset, getValues, formState: { errors, isSubmitting },
  } = useForm<Form>({ defaultValues: BLANK });

  const load = () => categories.list().then(setRows).catch((e) => setError(errorMessage(e)));
  useEffect(() => { void load(); }, []);

  const startEdit = (c: Category) => {
    setEditing(c.name);
    setMessage("");
    setError("");
    reset(toForm(c));
  };

  const stopEdit = () => {
    setEditing(null);
    reset(BLANK);
  };

  const onSubmit = async (v: Form) => {
    setError("");
    setMessage("");
    const body: Category = {
      name: v.name.trim(),
      description: v.description.trim(),
      keywords: v.keywords.split(",").map((k) => k.trim()).filter(Boolean),
      auto_threshold: v.auto / 100,
      unknown_below: v.unknown / 100,
      always_review: v.always,
    };
    try {
      if (editing) await categories.update(body);
      else await categories.create(body);
      setMessage(editing ? `Saved ${body.name}.` : `Created ${body.name}.`);
      stopEdit();
      await load();
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  const remove = async (name: string) => {
    setError("");
    setPendingDelete(null);
    try {
      await categories.remove(name);
      setMessage(`Deleted ${name}.`);
      await load();
    } catch (e) {
      setError(errorMessage(e));
    }
  };

  return (
    <>
      <h1 className="page-title">Categories</h1>
      {error && <div className="alert alert-danger">{error}</div>}
      {message && <div className="alert alert-success">{message}</div>}
      <table className="table align-middle mb-4">
        <thead>
          <tr>
            <th>Name</th><th>Keywords</th><th className="text-end">Auto-accept</th>
            <th className="text-end">Unknown below</th><th>Always review</th><th><span className="visually-hidden">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((c) => (
            <tr key={c.name}>
              <td>{c.name}</td>
              <td className="small text-secondary">{c.keywords.join(", ") || "None"}</td>
              <td className="text-end tabular">{Math.round(c.auto_threshold * 100)}%</td>
              <td className="text-end tabular">{Math.round(c.unknown_below * 100)}%</td>
              <td>{c.always_review ? "Yes" : "No"}</td>
              <td className="text-end text-nowrap">
                {pendingDelete === c.name ? (
                  <>
                    <span className="small me-2">Documents that use it block deletion.</span>
                    <button type="button" className="btn btn-sm btn-danger me-1" onClick={() => remove(c.name)}>
                      Delete {c.name}
                    </button>
                    <button type="button" className="btn btn-sm btn-outline-secondary" onClick={() => setPendingDelete(null)}>
                      Keep
                    </button>
                  </>
                ) : (
                  <>
                    <button type="button" className="btn btn-sm btn-outline-dark me-1" onClick={() => startEdit(c)}>
                      Edit
                    </button>
                    <button type="button" className="btn btn-sm btn-outline-danger" onClick={() => setPendingDelete(c.name)}>
                      Delete
                    </button>
                  </>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="panel" style={{ maxWidth: 640 }}>
        <h2 className="h6 mb-3">{editing ? `Edit ${editing}` : "New category"}</h2>
        <form onSubmit={handleSubmit(onSubmit)} noValidate>
          <div className="row g-3">
            <div className="col-md-6">
              <label className="form-label" htmlFor="cat-name">Name</label>
              <input id="cat-name" className="form-control" readOnly={editing !== null}
                {...register("name", { required: "Enter a name" })} />
              {errors.name && <div className="invalid-feedback d-block">{errors.name.message}</div>}
            </div>
            <div className="col-12">
              <label className="form-label" htmlFor="cat-desc">Description</label>
              <input id="cat-desc" className="form-control" {...register("description")} />
            </div>
            <div className="col-12">
              <label className="form-label" htmlFor="cat-keywords">Keywords (comma separated)</label>
              <input id="cat-keywords" className="form-control" {...register("keywords")} />
            </div>
            <div className="col-md-6">
              <label className="form-label" htmlFor="cat-auto">Auto-accept at (%)</label>
              <input id="cat-auto" type="number" min={50} max={100} className="form-control"
                {...register("auto", { valueAsNumber: true, required: true, min: 50, max: 100 })} />
            </div>
            <div className="col-md-6">
              <label className="form-label" htmlFor="cat-unknown">Unknown below (%)</label>
              <input id="cat-unknown" type="number" min={0} max={100} className="form-control"
                {...register("unknown", {
                  valueAsNumber: true,
                  required: true,
                  min: 0,
                  max: 100,
                  validate: (u) => u <= getValues("auto") || "Unknown must be at most the auto-accept value",
                })} />
              {errors.unknown && <div className="invalid-feedback d-block">{errors.unknown.message}</div>}
            </div>
            <div className="col-12 form-check">
              <input id="cat-always" type="checkbox" className="form-check-input" {...register("always")} />
              <label className="form-check-label" htmlFor="cat-always">Always send to a person</label>
            </div>
          </div>
          <div className="d-flex gap-2 mt-3">
            <button type="submit" className="btn btn-primary" disabled={isSubmitting}>
              {editing ? "Save changes" : "Create category"}
            </button>
            {editing && (
              <button type="button" className="btn btn-outline-secondary" onClick={stopEdit}>
                Cancel edit
              </button>
            )}
          </div>
        </form>
      </div>
    </>
  );
}
