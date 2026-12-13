from alembic import context

from apps.api.compliance_schema import metadata as compliance_metadata
from apps.api.config import settings
from apps.api.cyber_schema import metadata as cyber_metadata
from apps.api.db import database
from apps.api.iam_schema_v1 import metadata as iam_metadata
from apps.api.regulatory_change_schema import metadata as change_metadata
from apps.api.regulatory_schema_v1 import metadata as regulatory_metadata
from apps.api.schema_v3 import metadata as workspace_metadata

metadata = [
    workspace_metadata,
    iam_metadata,
    regulatory_metadata,
    compliance_metadata,
    change_metadata,
    cyber_metadata,
]


def sqlite_objects(obj, _name, type_, _reflected, _compare_to):
    return type_ != "index" or obj.dialect_options["postgresql"].get("using") != "hnsw"


url = settings().database_url
if context.is_offline_mode():
    context.configure(url=url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with database(url).connect() as connection:
        if connection.dialect.name == "sqlite":
            # Batch migrations rebuild tables, including tables with incoming references.
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
            try:
                with connection.begin():
                    connection.exec_driver_sql("BEGIN IMMEDIATE")
                    context.configure(
                        connection=connection,
                        target_metadata=metadata,
                        render_as_batch=True,
                        include_object=sqlite_objects,
                    )
                    context.run_migrations()
                    if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
                        raise RuntimeError("Migration would leave an invalid foreign key")
            finally:
                connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        else:
            context.configure(connection=connection, target_metadata=metadata)
            with context.begin_transaction():
                context.run_migrations()
