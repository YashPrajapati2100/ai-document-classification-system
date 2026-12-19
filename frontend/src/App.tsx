import type { ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AuthProvider, useAuth } from "./context/AuthContext";
import AuditLogPage from "./pages/AuditLogPage";
import CategoriesPage from "./pages/CategoriesPage";
import DashboardPage from "./pages/DashboardPage";
import DocumentDetailPage from "./pages/DocumentDetailPage";
import DocumentsPage from "./pages/DocumentsPage";
import JobsPage from "./pages/JobsPage";
import ModelsPage from "./pages/ModelsPage";
import UploadPage from "./pages/UploadPage";
import UsersPage from "./pages/UsersPage";

const MANAGERS = ["org_admin", "document_manager"];
const ADMINS = ["org_admin"];

function Ready({ children }: { children: ReactNode }) {
  const { me, loading } = useAuth();
  if (loading) return <p className="p-4 text-secondary">Loading…</p>;
  if (!me) return <div className="alert alert-warning m-4">Cannot reach the server. Check that the API is running.</div>;
  return <>{children}</>;
}

function RequireRole({ roles, children }: { roles: string[]; children: ReactNode }) {
  const { me } = useAuth();
  return me && roles.includes(me.role) ? <>{children}</> : <Navigate to="/" replace />;
}

export default function App() {
  return (
    <AuthProvider>
      <Ready>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<DashboardPage />} />
            <Route path="upload" element={<UploadPage />} />
            <Route path="review" element={<DocumentsPage mode="review" />} />
            <Route path="documents" element={<DocumentsPage mode="all" />} />
            <Route path="documents/:id" element={<DocumentDetailPage />} />
            <Route path="processing" element={<RequireRole roles={MANAGERS}><JobsPage /></RequireRole>} />
            <Route path="categories" element={<RequireRole roles={ADMINS}><CategoriesPage /></RequireRole>} />
            <Route path="models" element={<RequireRole roles={ADMINS}><ModelsPage /></RequireRole>} />
            <Route path="audit" element={<RequireRole roles={ADMINS}><AuditLogPage /></RequireRole>} />
            <Route path="users" element={<RequireRole roles={ADMINS}><UsersPage /></RequireRole>} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Ready>
    </AuthProvider>
  );
}
