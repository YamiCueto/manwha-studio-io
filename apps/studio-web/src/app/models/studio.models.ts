export type BatchMode = 'ocr_only' | 'segment_only' | 'segment_ocr' | 'segment_dialogue_ocr';
export type ReadingDirection = 'ltr' | 'rtl';
export type SupportedLanguage = 'es' | 'en' | 'korean' | 'japan';
export type TextClassification = 'dialogue' | 'narration' | 'sfx' | 'unclassified';

export interface HealthResponse {
  status: string;
  database_connected: boolean;
  alembic_revision: string | null;
  storage_root_configured: boolean;
  ocr_device: string;
  offline_ready: boolean;
}

export interface Project {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export interface Chapter {
  id: string;
  project_id: string;
  chapter_number: string;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface SourceImage {
  id: string;
  chapter_id: string;
  filename: string;
  sha256: string;
  image_format: string;
  width: number;
  height: number;
  content_url: string;
  created_at: string;
}

export interface ChapterPage {
  id: string;
  chapter_id: string;
  source_image_id: string;
  page_number: number;
  original_filename: string;
  source_kind: string;
  is_duplicate: boolean;
  width: number;
  height: number;
  image_format: string;
  image_url: string;
  latest_run_id: string | null;
  latest_item_status: string | null;
  has_review: boolean;
  review_version: number;
  pending_review_count: number;
  created_at: string;
}

export interface PaginatedPagesResponse {
  items: ChapterPage[];
  total: number;
  limit: number;
  offset: number;
}

export interface ChapterImportResponse {
  chapter_id: string;
  source_kind: string;
  pages_total: number;
  pages_imported: number;
  pages_skipped_existing: number;
  duplicates_detected: number;
}

export interface BatchJob {
  id: string;
  project_id: string;
  chapter_id: string;
  mode: BatchMode;
  status: string;
  config_json: Record<string, unknown>;
  total_pages: number;
  processed_pages: number;
  succeeded_pages: number;
  failed_pages: number;
  cancel_requested: boolean;
  worker_id: string | null;
  lease_owner: string | null;
  lease_expires_at: string | null;
  heartbeat_at: string | null;
  owner_generation: number;
  error_message: string | null;
  duration_ms: number | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedJobsResponse {
  items: BatchJob[];
  total: number;
  limit: number;
  offset: number;
}

export interface ReviewedBBox {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export interface ReviewedPanel {
  id: string;
  source_panel_id: string | null;
  reading_order: number;
  bbox: ReviewedBBox;
  confidence: number;
  requires_review: boolean;
  is_manual: boolean;
  deleted: boolean;
}

export interface ReviewedRegion {
  id: string;
  source_region_id: string | null;
  panel_id: string | null;
  dialogue_candidate_id: string | null;
  reading_order: number;
  original_text: string;
  corrected_text: string;
  classification: TextClassification;
  bbox: ReviewedBBox;
  polygon: number[][];
  confidence: number;
  requires_review: boolean;
  is_manual: boolean;
  deleted: boolean;
}

export interface PageReview {
  id: string;
  project_id: string;
  chapter_id: string;
  chapter_page_id: string;
  processing_run_id: string | null;
  version: number;
  panels: ReviewedPanel[];
  regions: ReviewedRegion[];
  notes: string | null;
  updated_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface DialogueCandidateSnapshot {
  id: string;
  local_id: string;
  panel_id: string | null;
  kind: string;
  bbox: ReviewedBBox;
  confidence: number;
  detection_method: string;
  requires_review: boolean;
}

export interface RunDetail {
  id: string;
  source_image_id: string;
  run_kind: string;
  status: string;
  panels: Array<{
    id: string;
    local_id: string;
    reading_order: number;
    bbox: ReviewedBBox;
    confidence: number;
    requires_review: boolean;
  }>;
  text_regions: Array<{
    id: string;
    local_id: string;
    reading_order: number;
    text: string;
    confidence: number;
    polygon: number[][];
    type: string;
    requires_review: boolean;
  }>;
  dialogue_candidates: DialogueCandidateSnapshot[];
  text_associations: Array<{
    id: string;
    text_region_id: string;
    panel_id: string | null;
    dialogue_candidate_id: string | null;
    status: string;
    reading_order: number;
    global_bbox: ReviewedBBox;
    requires_review: boolean;
  }>;
}

export interface PageEditorPayload {
  page: ChapterPage;
  image: SourceImage;
  latest_run: RunDetail | null;
  review: PageReview | null;
}

export interface SavePageReviewPayload {
  expected_version: number;
  processing_run_id: string | null;
  panels: ReviewedPanel[];
  regions: ReviewedRegion[];
  notes: string | null;
  updated_by: string;
}

export interface ChapterExportResponse {
  chapter_id: string;
  job_id: string | null;
  manifest_filename: string;
  is_partial: boolean;
  manifest: Record<string, unknown>;
}
