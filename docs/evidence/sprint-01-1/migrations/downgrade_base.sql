-- Running downgrade 0001_initial_schema -> 

DROP TABLE artifacts;

DROP TABLE text_associations;

DROP TABLE dialogue_candidates;

DROP TABLE text_regions;

DROP TABLE panels;

DROP TABLE processing_runs;

DROP TABLE source_images;

DROP TABLE chapters;

DROP TABLE projects;

DELETE FROM alembic_version WHERE alembic_version.version_num = '0001_initial_schema';

