-- Running upgrade 0002_chapter_batch_processing -> 0003_worker_ownership_leases

ALTER TABLE batch_jobs ADD COLUMN lease_owner VARCHAR(128);

ALTER TABLE batch_jobs ADD COLUMN lease_expires_at DATETIME;

ALTER TABLE batch_jobs ADD COLUMN heartbeat_at DATETIME;

ALTER TABLE batch_jobs ADD COLUMN owner_generation INTEGER NOT NULL DEFAULT '0';

ALTER TABLE batch_jobs ADD CONSTRAINT ck_batch_jobs_owner_gen_nonneg CHECK (owner_generation >= 0);

CREATE INDEX ix_batch_jobs_lease_expires ON batch_jobs (status, lease_expires_at);

ALTER TABLE batch_job_items ADD COLUMN owner_generation INTEGER NOT NULL DEFAULT '0';

ALTER TABLE batch_job_items ADD CONSTRAINT ck_batch_items_owner_gen_nonneg CHECK (owner_generation >= 0);

UPDATE alembic_version SET version_num='0003_worker_ownership_leases' WHERE alembic_version.version_num = '0002_chapter_batch_processing';

