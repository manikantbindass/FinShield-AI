from alembic import context

from apps.api.config import settings
from apps.api.db import database
from apps.api.iam_schema_v1 import metadata as iam_metadata
from apps.api.schema_v1 import metadata as base_metadata

metadata = [base_metadata, iam_metadata]

url = settings().database_url
if context.is_offline_mode():
    context.configure(url=url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with database(url).connect() as connection:
        context.configure(connection=connection, target_metadata=metadata)
        with context.begin_transaction():
            context.run_migrations()
