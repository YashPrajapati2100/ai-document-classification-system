from alembic import context

from app.models import Base, engine

target_metadata = Base.metadata


def run_migrations_online():
    # Use the application's engine, so the CLI and the app always read the same DATABASE_URL.
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=connection.dialect.name == "sqlite",
        )
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
