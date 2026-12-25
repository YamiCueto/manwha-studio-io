CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001_initial_schema

CREATE TABLE projects (
    id CHAR(36) NOT NULL, 
    name VARCHAR(200) NOT NULL, 
    slug VARCHAR(120) NOT NULL, 
    description TEXT, 
    created_at DATETIME NOT NULL, 
    updated_at DATETIME NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_projects_slug UNIQUE (slug)
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE chapters (
    id CHAR(36) NOT NULL, 
    project_id CHAR(36) NOT NULL, 
    chapter_number VARCHAR(64) NOT NULL, 
    title VARCHAR(255), 
    created_at DATETIME NOT NULL, 
    updated_at DATETIME NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(project_id) REFERENCES projects (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_chapters_project_number UNIQUE (project_id, chapter_number)
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_chapters_project_id ON chapters (project_id);

CREATE TABLE source_images (
    id CHAR(36) NOT NULL, 
    chapter_id CHAR(36) NOT NULL, 
    filename VARCHAR(255) NOT NULL, 
    relative_path VARCHAR(1024), 
    sha256 VARCHAR(64) NOT NULL, 
    image_format VARCHAR(16) NOT NULL, 
    width INTEGER NOT NULL, 
    height INTEGER NOT NULL, 
    created_at DATETIME NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_source_images_width_pos CHECK (width > 0), 
    CONSTRAINT ck_source_images_height_pos CHECK (height > 0), 
    FOREIGN KEY(chapter_id) REFERENCES chapters (id) ON DELETE RESTRICT, 
    CONSTRAINT uq_source_images_chapter_sha256 UNIQUE (chapter_id, sha256)
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_source_images_chapter_id ON source_images (chapter_id);

CREATE INDEX ix_source_images_sha256 ON source_images (sha256);

CREATE TABLE processing_runs (
    id CHAR(36) NOT NULL, 
    source_image_id CHAR(36) NOT NULL, 
    run_kind VARCHAR(32) NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    schema_version VARCHAR(32) NOT NULL, 
    engine_name VARCHAR(64), 
    engine_model VARCHAR(128), 
    engine_device VARCHAR(32), 
    engine_language VARCHAR(32), 
    config_json LONGTEXT NOT NULL, 
    warnings_json LONGTEXT NOT NULL, 
    metrics_json LONGTEXT NOT NULL, 
    error_message TEXT, 
    started_at DATETIME, 
    completed_at DATETIME, 
    created_at DATETIME NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_runs_kind CHECK (run_kind IN ('ocr', 'segmentation')), 
    CONSTRAINT ck_runs_status CHECK (status IN ('pending', 'running', 'completed', 'failed')), 
    FOREIGN KEY(source_image_id) REFERENCES source_images (id) ON DELETE RESTRICT
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_processing_runs_source_image_id ON processing_runs (source_image_id);

CREATE INDEX ix_processing_runs_status ON processing_runs (status);

CREATE INDEX ix_processing_runs_created_at ON processing_runs (created_at);

CREATE TABLE panels (
    id CHAR(36) NOT NULL, 
    run_id CHAR(36) NOT NULL, 
    local_id VARCHAR(64) NOT NULL, 
    reading_order INTEGER NOT NULL, 
    x1 INTEGER NOT NULL, 
    y1 INTEGER NOT NULL, 
    x2 INTEGER NOT NULL, 
    y2 INTEGER NOT NULL, 
    confidence FLOAT NOT NULL, 
    detection_method VARCHAR(128) NOT NULL, 
    has_clear_border BOOL NOT NULL, 
    requires_review BOOL NOT NULL, 
    crop_relative_path VARCHAR(1024), 
    PRIMARY KEY (id), 
    CONSTRAINT ck_panels_bbox_valid CHECK (x2 > x1 AND y2 > y1), 
    CONSTRAINT ck_panels_conf CHECK (confidence >= 0.0 AND confidence <= 1.0), 
    CONSTRAINT ck_panels_order CHECK (reading_order >= 1), 
    FOREIGN KEY(run_id) REFERENCES processing_runs (id) ON DELETE CASCADE, 
    CONSTRAINT uq_panels_run_id_id UNIQUE (run_id, id), 
    CONSTRAINT uq_panels_run_local_id UNIQUE (run_id, local_id)
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_panels_run_order ON panels (run_id, reading_order);

CREATE TABLE text_regions (
    id CHAR(36) NOT NULL, 
    run_id CHAR(36) NOT NULL, 
    local_id VARCHAR(64) NOT NULL, 
    reading_order INTEGER NOT NULL, 
    text TEXT NOT NULL, 
    confidence FLOAT NOT NULL, 
    polygon_json LONGTEXT NOT NULL, 
    region_type VARCHAR(64) NOT NULL, 
    speaker_id VARCHAR(128), 
    requires_review BOOL NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_text_regions_conf CHECK (confidence >= 0.0 AND confidence <= 1.0), 
    CONSTRAINT ck_text_regions_order CHECK (reading_order >= 1), 
    FOREIGN KEY(run_id) REFERENCES processing_runs (id) ON DELETE CASCADE, 
    CONSTRAINT uq_text_regions_run_id_id UNIQUE (run_id, id), 
    CONSTRAINT uq_text_regions_run_local_id UNIQUE (run_id, local_id)
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_text_regions_run_order ON text_regions (run_id, reading_order);

CREATE TABLE dialogue_candidates (
    id CHAR(36) NOT NULL, 
    run_id CHAR(36) NOT NULL, 
    panel_id CHAR(36), 
    local_id VARCHAR(64) NOT NULL, 
    kind VARCHAR(64) NOT NULL, 
    x1 INTEGER NOT NULL, 
    y1 INTEGER NOT NULL, 
    x2 INTEGER NOT NULL, 
    y2 INTEGER NOT NULL, 
    local_x1 INTEGER, 
    local_y1 INTEGER, 
    local_x2 INTEGER, 
    local_y2 INTEGER, 
    confidence FLOAT NOT NULL, 
    detection_method VARCHAR(128) NOT NULL, 
    requires_review BOOL NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_dialogue_bbox_valid CHECK (x2 > x1 AND y2 > y1), 
    CONSTRAINT ck_dialogue_conf CHECK (confidence >= 0.0 AND confidence <= 1.0), 
    FOREIGN KEY(run_id) REFERENCES processing_runs (id) ON DELETE CASCADE, 
    CONSTRAINT fk_dialogue_same_run_panel FOREIGN KEY(run_id, panel_id) REFERENCES panels (run_id, id) ON DELETE CASCADE, 
    CONSTRAINT uq_dialogue_run_id_id UNIQUE (run_id, id), 
    CONSTRAINT uq_dialogue_run_local_id UNIQUE (run_id, local_id)
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_dialogue_candidates_run_id ON dialogue_candidates (run_id);

CREATE TABLE text_associations (
    id CHAR(36) NOT NULL, 
    run_id CHAR(36) NOT NULL, 
    text_region_id CHAR(36) NOT NULL, 
    panel_id CHAR(36), 
    dialogue_candidate_id CHAR(36), 
    status VARCHAR(32) NOT NULL, 
    reading_order INTEGER NOT NULL, 
    overlap_ratio FLOAT NOT NULL, 
    global_x1 INTEGER NOT NULL, 
    global_y1 INTEGER NOT NULL, 
    global_x2 INTEGER NOT NULL, 
    global_y2 INTEGER NOT NULL, 
    local_x1 INTEGER, 
    local_y1 INTEGER, 
    local_x2 INTEGER, 
    local_y2 INTEGER, 
    local_polygon_json LONGTEXT, 
    candidate_panel_local_ids_json LONGTEXT NOT NULL, 
    requires_review BOOL NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_assoc_status CHECK (status IN ('assigned', 'unassigned', 'ambiguous')), 
    CONSTRAINT ck_assoc_gbbox CHECK (global_x2 > global_x1 AND global_y2 > global_y1), 
    CONSTRAINT ck_assoc_overlap CHECK (overlap_ratio >= 0.0 AND overlap_ratio <= 1.0), 
    CONSTRAINT ck_assoc_order CHECK (reading_order >= 1), 
    FOREIGN KEY(run_id) REFERENCES processing_runs (id) ON DELETE CASCADE, 
    CONSTRAINT fk_assoc_same_run_region FOREIGN KEY(run_id, text_region_id) REFERENCES text_regions (run_id, id) ON DELETE CASCADE, 
    CONSTRAINT fk_assoc_same_run_panel FOREIGN KEY(run_id, panel_id) REFERENCES panels (run_id, id) ON DELETE CASCADE, 
    CONSTRAINT fk_assoc_same_run_dialogue FOREIGN KEY(run_id, dialogue_candidate_id) REFERENCES dialogue_candidates (run_id, id) ON DELETE CASCADE, 
    CONSTRAINT uq_text_associations_region UNIQUE (text_region_id)
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_text_associations_run_order ON text_associations (run_id, reading_order);

CREATE INDEX ix_text_associations_panel_id ON text_associations (panel_id);

CREATE TABLE artifacts (
    id CHAR(36) NOT NULL, 
    run_id CHAR(36) NOT NULL, 
    artifact_type VARCHAR(64) NOT NULL, 
    relative_path VARCHAR(1024) NOT NULL, 
    sha256 VARCHAR(64) NOT NULL, 
    size_bytes BIGINT NOT NULL, 
    mime_type VARCHAR(128), 
    created_at DATETIME NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT ck_artifacts_size_nonneg CHECK (size_bytes >= 0), 
    FOREIGN KEY(run_id) REFERENCES processing_runs (id) ON DELETE CASCADE, 
    CONSTRAINT uq_artifacts_run_path UNIQUE (run_id, relative_path)
)ENGINE=InnoDB CHARSET=utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE INDEX ix_artifacts_run_type ON artifacts (run_id, artifact_type);

INSERT INTO alembic_version (version_num) VALUES ('0001_initial_schema');

