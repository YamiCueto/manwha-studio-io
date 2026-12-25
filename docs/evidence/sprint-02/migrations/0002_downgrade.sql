-- Running downgrade 0002_chapter_batch_processing -> 0001_initial_schema

DROP TABLE batch_job_items;

DROP TABLE batch_jobs;

DROP TABLE chapter_pages;

UPDATE alembic_version SET version_num='0001_initial_schema' WHERE alembic_version.version_num = '0002_chapter_batch_processing';

