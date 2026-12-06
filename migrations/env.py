from alembic import context

from app.db.database import make_engine
from app.db.models import Base


engine = make_engine(context.config.attributes.get("database_url"))
try:
    if context.is_offline_mode():
        context.configure(url=engine.url, target_metadata=Base.metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
    else:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
finally:
    engine.dispose()
