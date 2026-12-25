-- Running upgrade 0003_worker_ownership_leases -> 0004_human_reviews

CREATE TABLE page_reviews (
    id CHAR(36) NOT NULL, 
    project_id CHAR(36) NOT NULL, 
    chapter_id CHAR(36) NOT NULL, 
    chapter_page_id CHAR(36) NOT NULL, 
    processing_run_id CHAR(36), 
    version INTEGER NOT NULL DEFAULT '1', 
    panels_json LONGTEXT NOT NULL, 
    regions_json LONGTEXT NOT NULL, 
    notes TEXT, 
    updated_by VARCHAR(128), 
    created_at DATETIME NOT NULL, 
    updated_at DATETIME NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_page_reviews_version_pos CHECK (version >= 1), 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE RESTRICT, 
    FOREIGN KEY(chapter_id) REFERENCES chapters (id) ON DELETE RESTRICT, 
    FOREIGN KEY(chapter_page_id) REFERENCES chapter_pages (id) ON DELETE RESTRICT, 
    FOREIGN KEY(processing_run_id) REFERENCES processing_runs (id) ON DELETE SET NULL, 
    CONSTRAINT uq_page_reviews_chapter_page UNIQUE (chapter_page_id)
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_page_reviews_chapter_id ON page_reviews (chapter_id);

CREATE INDEX ix_page_reviews_run_id ON page_reviews (processing_run_id);

CREATE TABLE page_review_revisions (
    id CHAR(36) NOT NULL, 
    review_id CHAR(36) NOT NULL, 
    version INTEGER NOT NULL, 
    processing_run_id CHAR(36), 
    panels_json LONGTEXT NOT NULL, 
    regions_json LONGTEXT NOT NULL, 
    notes TEXT, 
    updated_by VARCHAR(128), 
    created_at DATETIME NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_review_revisions_version_pos CHECK (version >= 1), 
    FOREIGN KEY(review_id) REFERENCES page_reviews (id) ON DELETE CASCADE, 
    FOREIGN KEY(processing_run_id) REFERENCES processing_runs (id) ON DELETE SET NULL, 
    CONSTRAINT uq_review_revisions_review_ver UNIQUE (review_id, version)
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_review_revisions_review_id ON page_review_revisions (review_id);

UPDATE alembic_version SET version_num='0004_human_reviews' WHERE alembic_version.version_num = '0003_worker_ownership_leases';

