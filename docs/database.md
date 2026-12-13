# SQLite schema history

## Version 1

The first run of `python -m app.main` creates `data/lecturelens.db` with the seven tables in [PRD section 9.1](../PRD.md#91-database-tables). There is no earlier LectureLens schema to migrate. The [schema script](../core/db/schema.sql) creates the tables and sets SQLite's `user_version` in one transaction.

Use `core.db.repo.connect` to enable foreign keys on each connection. Reopening a version 1 database preserves its rows. Future schema changes need an explicit migration for existing databases.

SQLite cascades deletions of related rows. Confirmed course deletion also removes the managed course folder. Keep API keys out of the database.

Phase 1 uses the original schema unchanged. Source paths are relative to the database folder. Import progress is visible between transactions. The final write replaces a source's chunks and marks it ready in one transaction. Failed and interrupted imports can retry on the same source ID.
