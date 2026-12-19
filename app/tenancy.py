"""Row-level security for PostgreSQL. Every session carries its tenant, and the database itself refuses to show or
write another tenant's documents, even if application code forgets a filter.

The tenant is stored on the session and applied to every transaction, not to the pooled connection, so a reused
connection can't carry one request's tenant into the next. A session with no tenant sees no documents.
"""
from sqlalchemy import event, text
from sqlalchemy.orm import Session


def _is_postgres(session):
    return session.get_bind().dialect.name == "postgresql"


def apply_tenant(session, tenant_id):
    """Limit this session to one organization's documents, for the rest of the session."""
    session.info["tenant_id"] = tenant_id
    session.info.pop("bypass_rls", None)
    if _is_postgres(session):
        session.execute(text("SELECT set_config('app.tenant_id', :t, true), set_config('app.bypass_rls', 'off', true)"),
                        {"t": str(tenant_id)})


def allow_all_tenants(session):
    """Only for operator views that count across organizations (for example /metrics). Never for request handling."""
    session.info["bypass_rls"] = True
    if _is_postgres(session):
        session.execute(text("SELECT set_config('app.tenant_id', '', true), set_config('app.bypass_rls', 'on', true)"))


@event.listens_for(Session, "after_begin")
def _apply_context(session, transaction, connection):
    if connection.dialect.name != "postgresql":
        return
    tid = session.info.get("tenant_id")
    connection.execute(
        text("SELECT set_config('app.tenant_id', :t, true), set_config('app.bypass_rls', :b, true)"),
        {"t": "" if tid is None else str(tid), "b": "on" if session.info.get("bypass_rls") else "off"},
    )
