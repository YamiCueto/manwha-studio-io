-- Running downgrade 0003_worker_ownership_leases -> 0002_chapter_batch_processing

ALTER TABLE batch_job_items DROP CHECK ck_batch_items_owner_gen_nonneg;

ALTER TABLE batch_job_items DROP COLUMN owner_generation;

DROP INDEX ix_batch_jobs_lease_expires ON batch_jobs;

ALTER TABLE batch_jobs DROP CHECK ck_batch_jobs_owner_gen_nonneg;

ALTER TABLE batch_jobs DROP COLUMN owner_generation;

ALTER TABLE batch_jobs DROP COLUMN heartbeat_at;

ALTER TABLE batch_jobs DROP COLUMN lease_expires_at;

ALTER TABLE batch_jobs DROP COLUMN lease_owner;

UPDATE alembic_version SET version_num='0002_chapter_batch_processing' WHERE alembic_version.version_num = '0003_worker_ownership_leases';

