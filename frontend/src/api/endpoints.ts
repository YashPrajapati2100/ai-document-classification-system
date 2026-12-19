import { api } from "./client";

export interface Me { id: number; email: string; role: string; tenant_id: number }

export interface Doc {
  id: number;
  filename: string;
  status: string;
  label: string;
  confidence: number;
  method: string;
  evidence: string;
  reason: string;
  final_label: string;
  excerpt: string;
  model_version: number | null;
  duplicate?: boolean;
}

export interface ReviewBody {
  label?: string;
  decision?: "approve" | "correct";
  reason?: string;
  comment?: string;
}

export interface ReviewEntry {
  id: number;
  reviewer_email: string;
  decision: string;
  previous_label: string;
  label: string;
  reason: string;
  comment: string;
  created_at: string;
}

export interface Stage { method: string; label: string; confidence: number; detail: string }
export interface DocDetail extends Doc { stages: Stage[] }

export interface Summary {
  total: number;
  by_status: Record<string, number>;
  by_method: Record<string, number>;
  reviewed: number;
  reviewer_agreement: number | null;
}

export interface Category {
  name: string;
  description: string;
  keywords: string[];
  auto_threshold: number;
  unknown_below: number;
  always_review: boolean;
}

export interface ModelVersion {
  version: number;
  is_active: boolean;
  created_at: string;
  accuracy: number | null;
  macro_f1: number | null;
  labels: string[];
}

export interface PerClass { precision: number; recall: number; "f1-score": number; support: number }

export interface ModelMetrics {
  n_train: number;
  n_test: number;
  labels: string[];
  accuracy: number;
  macro_f1: number;
  per_class: Record<string, PerClass>;
  confusion_matrix: number[][];
  auto_threshold: number;
  auto_precision: number | null;
  auto_coverage: number;
  calibration: { method: string; cv: number | null; ece_raw: number; ece_calibrated: number };
}

export interface ModelDetail extends ModelVersion { metrics: ModelMetrics }

export interface Job {
  id: number;
  document_id: number;
  filename: string;
  state: string;
  attempts: number;
  error: string;
  status: string;
}

export const auth = {
  login: (email: string, password: string) =>
    api.post<{ access_token: string }>("/api/v1/auth/login", { email, password }).then((r) => r.data.access_token),
  register: (org_name: string, email: string, password: string) =>
    api.post<{ access_token: string }>("/api/v1/auth/register", { org_name, email, password }).then((r) => r.data.access_token),
  me: () => api.get<Me>("/api/v1/me").then((r) => r.data),
  logout: () => api.post("/api/v1/auth/logout", {}).then((r) => r.data),
};

export const docs = {
  list: () => api.get<Doc[]>("/api/v1/documents").then((r) => r.data),
  get: (id: number) => api.get<DocDetail>(`/api/v1/documents/${id}`).then((r) => r.data),
  upload: (file: File, onProgress: (percent: number) => void) => {
    const form = new FormData();
    form.append("file", file);
    return api
      .post<Doc>("/api/v1/documents", form, {
        onUploadProgress: (e) => onProgress(e.total ? Math.round((e.loaded / e.total) * 100) : 0),
      })
      .then((r) => r.data);
  },
  review: (id: number, body: ReviewBody) =>
    api.post<Doc>(`/api/v1/documents/${id}/review`, body).then((r) => r.data),
  reviews: (id: number) => api.get<ReviewEntry[]>(`/api/v1/documents/${id}/reviews`).then((r) => r.data),
  download: (id: number) => api.get<Blob>(`/api/v1/documents/${id}/file`, { responseType: "blob" }).then((r) => r.data),
};

export interface ReviewSummary {
  pending: number;
  reviewed_by_me: number;
}

export const review = {
  summary: () => api.get<ReviewSummary>("/api/v1/review/summary").then((r) => r.data),
};

export interface AuditEntry {
  id: number;
  action: string;
  detail: string;
  user_email: string;
  created_at: string;
}

export const audit = {
  list: (beforeId?: number) =>
    api.get<AuditEntry[]>("/api/v1/audit", { params: { limit: 50, before_id: beforeId } }).then((r) => r.data),
};

export interface ManagedUser {
  id: number;
  email: string;
  role: string;
  is_active: boolean;
}

export const users = {
  list: () => api.get<ManagedUser[]>("/api/v1/users").then((r) => r.data),
  update: (id: number, body: { role?: string; is_active?: boolean }) =>
    api.patch<ManagedUser>(`/api/v1/users/${id}`, body).then((r) => r.data),
};

export const passwordReset = {
  request: (email: string) => api.post("/api/v1/auth/password-reset", { email }).then((r) => r.data),
  confirm: (token: string, password: string) =>
    api.post("/api/v1/auth/password-reset/confirm", { token, password }).then((r) => r.data),
};

export const analytics = {
  summary: () => api.get<Summary>("/api/v1/analytics/summary").then((r) => r.data),
};

export const categories = {
  list: () => api.get<Category[]>("/api/v1/categories").then((r) => r.data),
  create: (c: Category) => api.post<{ name: string }>("/api/v1/categories", c).then((r) => r.data),
  update: (c: Category) => api.put<Category>(`/api/v1/categories/${encodeURIComponent(c.name)}`, c).then((r) => r.data),
  remove: (name: string) =>
    api.delete<{ deleted: string }>(`/api/v1/categories/${encodeURIComponent(name)}`).then((r) => r.data),
};

export const models = {
  list: () => api.get<ModelVersion[]>("/api/v1/model/versions").then((r) => r.data),
  get: (version: number) => api.get<ModelDetail>(`/api/v1/model/versions/${version}`).then((r) => r.data),
  train: () => api.post<{ version: number; metrics: ModelMetrics }>("/api/v1/model/train").then((r) => r.data),
  activate: (version: number) => api.post<ModelVersion>(`/api/v1/model/versions/${version}/activate`).then((r) => r.data),
};

export const jobs = {
  list: () => api.get<Job[]>("/api/v1/jobs").then((r) => r.data),
  retry: (id: number) => api.post<Job>(`/api/v1/jobs/${id}/retry`).then((r) => r.data),
};
