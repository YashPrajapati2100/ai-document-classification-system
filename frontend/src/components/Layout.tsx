import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export function Layout() {
  const { me } = useAuth();
  const role = me?.role ?? "";

  const links: [string, string][] = [
    ["/", "Overview"],
    ["/upload", "Upload"],
    ["/review", "Review queue"],
    ["/documents", "Documents"],
  ];
  if (role === "org_admin" || role === "document_manager") links.push(["/processing", "Processing"]);
  if (role === "org_admin") links.push(["/categories", "Categories"], ["/models", "Models"], ["/audit", "Audit log"], ["/users", "Users"]);

  return (
    <div className="app-shell">
      <aside className="app-sidebar">
        <div className="brand">Documents</div>
        <nav className="nav flex-column gap-1">
          {links.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"} className="nav-link">
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot small px-2">
          <div className="text-truncate">{me?.email}</div>
          <div className="text-secondary mb-2">{role.replace("_", " ")}</div>
        </div>
      </aside>
      <main className="app-main">
        <Outlet />
      </main>
    </div>
  );
}
