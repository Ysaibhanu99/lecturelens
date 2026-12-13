# SQLite schema history

## Version 1

The first run of `python -m app.main` creates `data/lecturelens.db` with the seven tables in [PRD section 9.1](../PRD.md#91-database-tables). There is no earlier LectureLens schema to migrate. The [schema script](../core/db/schema.sql) creates the tables and sets SQLite's `user_version` in one transaction.

Use `core.db.repo.connect` to enable foreign keys on each connection. Reopening a version 1 database preserves its rows. Future schema changes need an explicit migration for existing databases.

SQLite cascades deletions of related rows. Deleting files and rebuilding search indexes belong to the future course management code. Keep API keys out of the database.
