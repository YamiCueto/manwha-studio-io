-- Running downgrade 0004_human_reviews -> 0003_worker_ownership_leases

DROP TABLE page_review_revisions;

DROP TABLE page_reviews;

UPDATE alembic_version SET version_num='0003_worker_ownership_leases' WHERE alembic_version.version_num = '0004_human_reviews';

