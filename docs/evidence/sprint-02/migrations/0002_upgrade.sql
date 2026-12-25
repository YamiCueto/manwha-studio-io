-- Running upgrade 0001_initial_schema -> 0002_chapter_batch_processing

CREATE TABLE chapter_pages (
    id CHAR(36) NOT NULL, 
    chapter_id CHAR(36) NOT NULL, 
    source_image_id CHAR(36) NOT NULL, 
    page_number INTEGER NOT NULL, 
    original_filename VARCHAR(255) NOT NULL, 
    source_kind VARCHAR(32) NOT NULL, 
    is_duplicate BOOL NOT NULL, 
    created_at DATETIME NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_chapter_pages_num_pos CHECK (page_number >= 1), 
    CONSTRAINT ck_chapter_pages_source_kind CHECK (source_kind IN ('directory', 'zip', 'files')), 
    FOREIGN KEY(chapter_id) REFERENCES chapters (id) ON DELETE RESTRICT, 
    FOREIGN KEY(source_image_id) REFERENCES source_images (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_chapter_pages_chapter_num UNIQUE (chapter_id, page_number)
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_chapter_pages_chapter_id ON chapter_pages (chapter_id);

CREATE INDEX ix_chapter_pages_source_image_id ON chapter_pages (source_image_id);

CREATE TABLE batch_jobs (
    id CHAR(36) NOT NULL, 
    project_id CHAR(36) NOT NULL, 
    chapter_id CHAR(36) NOT NULL, 
    mode VARCHAR(32) NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    config_json LONGTEXT NOT NULL, 
    total_pages INTEGER NOT NULL, 
    processed_pages INTEGER NOT NULL, 
    succeeded_pages INTEGER NOT NULL, 
    failed_pages INTEGER NOT NULL, 
    cancel_requested BOOL NOT NULL, 
    worker_id VARCHAR(128), 
    error_message TEXT, 
    started_at DATETIME, 
    completed_at DATETIME, 
    duration_ms INTEGER, 
    created_at DATETIME NOT NULL, 
    updated_at DATETIME NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_batch_jobs_mode CHECK (mode IN ('ocr_only', 'segment_only', 'segment_ocr', 'segment_dialogue_ocr')), 
    CONSTRAINT ck_batch_jobs_status CHECK (status IN ('pending', 'running', 'completed', 'partial', 'failed', 'cancelled', 'interrupted')), 
    CONSTRAINT ck_batch_jobs_total_nonneg CHECK (total_pages >= 0), 
    CONSTRAINT ck_batch_jobs_proc_nonneg CHECK (processed_pages >= 0), 
    CONSTRAINT ck_batch_jobs_ok_nonneg CHECK (succeeded_pages >= 0), 
    CONSTRAINT ck_batch_jobs_fail_nonneg CHECK (failed_pages >= 0), 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE RESTRICT, 
    FOREIGN KEY(chapter_id) REFERENCES chapters (id) ON DELETE RESTRICT
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_batch_jobs_chapter_id ON batch_jobs (chapter_id);

CREATE INDEX ix_batch_jobs_status ON batch_jobs (status);

CREATE INDEX ix_batch_jobs_created_at ON batch_jobs (created_at);

CREATE TABLE batch_job_items (
    id CHAR(36) NOT NULL, 
    job_id CHAR(36) NOT NULL, 
    chapter_page_id CHAR(36) NOT NULL, 
    source_image_id CHAR(36) NOT NULL, 
    page_number INTEGER NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    attempts INTEGER NOT NULL, 
    processing_run_id CHAR(36), 
    worker_id VARCHAR(128), 
    started_at DATETIME, 
    completed_at DATETIME, 
    duration_ms INTEGER, 
    error_message TEXT, 
    updated_at DATETIME NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_batch_items_page_pos CHECK (page_number >= 1), 
    CONSTRAINT ck_batch_items_attempts_nonneg CHECK (attempts >= 0), 
    CONSTRAINT ck_batch_items_status CHECK (status IN ('pending', 'running', 'completed', 'failed', 'cancelled', 'interrupted')), 
    FOREIGN KEY(job_id) REFERENCES batch_jobs (id) ON DELETE CASCADE, 
    FOREIGN KEY(chapter_page_id) REFERENCES chapter_pages (id) ON DELETE RESTRICT, 
    FOREIGN KEY(source_image_id) REFERENCES source_images (id) ON DELETE RESTRICT, 
    FOREIGN KEY(processing_run_id) REFERENCES processing_runs (id) ON DELETE SET NULL, 
    CONSTRAINT uq_batch_items_job_page UNIQUE (job_id, chapter_page_id)
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_batch_items_job_status_page ON batch_job_items (job_id, status, page_number);

CREATE INDEX ix_batch_items_run_id ON batch_job_items (processing_run_id);

UPDATE alembic_version SET version_num='0002_chapter_batch_processing' WHERE alembic_version.version_num = '0001_initial_schema';

