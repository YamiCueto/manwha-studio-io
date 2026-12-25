import { Component, EventEmitter, Input, Output } from '@angular/core';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import {
  Chapter,
  ChapterPage,
  DialogueCandidateSnapshot,
  PageEditorPayload,
  Project,
  ReviewedBBox,
  ReviewedPanel,
  ReviewedRegion,
} from '../../models/studio.models';
import { CanvasSelection, CanvasTool, StudioCanvasComponent } from './studio-canvas.component';
import { EditorShellComponent } from './editor-shell.component';

@Component({
  selector: 'app-studio-canvas',
  standalone: true,
  template: '',
})
class StubStudioCanvasComponent {
  @Input() imageUrl: string | null = null;
  @Input() imageWidth = 0;
  @Input() imageHeight = 0;
  @Input() panels: ReviewedPanel[] = [];
  @Input() regions: ReviewedRegion[] = [];
  @Input() dialogues: DialogueCandidateSnapshot[] = [];
  @Input() selection: CanvasSelection | null = null;
  @Input() tool: CanvasTool = 'select';
  @Input() zoom = 1;
  @Input() fitTrigger = 0;
  @Input() disabled = false;

  @Output() selectionChange = new EventEmitter<CanvasSelection | null>();
  @Output() zoomChange = new EventEmitter<number>();
  @Output() regionBBoxChanged = new EventEmitter<{ id: string; bbox: ReviewedBBox }>();
  @Output() panelBBoxChanged = new EventEmitter<{ id: string; bbox: ReviewedBBox }>();
  @Output() manualRegionCreated = new EventEmitter<ReviewedBBox>();
}

const BASE = 'http://127.0.0.1:8000/api/v1';

const projectFixture: Project = {
  id: 'proj-1',
  name: 'Proyecto 1',
  slug: 'proyecto-1',
  description: null,
  created_at: '2026-12-25T00:00:00Z',
  updated_at: '2026-12-25T00:00:00Z',
};

const chapterFixture: Chapter = {
  id: 'chap-1',
  project_id: 'proj-1',
  chapter_number: '01',
  title: 'Inicio',
  created_at: '2026-12-25T00:00:00Z',
  updated_at: '2026-12-25T00:00:00Z',
};

function makePage(id: string, num: number): ChapterPage {
  return {
    id,
    chapter_id: 'chap-1',
    source_image_id: `img-${num}`,
    page_number: num,
    original_filename: `${num}.png`,
    source_kind: 'directory',
    is_duplicate: false,
    width: 600,
    height: 800,
    image_format: 'PNG',
    image_url: `/api/v1/images/img-${num}/content`,
    latest_run_id: `run-${num}`,
    latest_item_status: 'completed',
    has_review: false,
    review_version: 0,
    pending_review_count: 0,
    created_at: '2026-12-25T00:00:00Z',
  };
}

function makeEditorPayload(
  pageId: string,
  num: number,
  options?: { reviewRunId?: string; reviewVersion?: number; latestRunId?: string },
): PageEditorPayload {
  const page = makePage(pageId, num);
  const latestRunId = options?.latestRunId ?? `run-${num}`;
  return {
    page,
    image: {
      id: `img-${num}`,
      chapter_id: 'chap-1',
      filename: `${num}.png`,
      sha256: 'a'.repeat(64),
      image_format: 'PNG',
      width: 600,
      height: 800,
      content_url: `/api/v1/images/img-${num}/content`,
      created_at: '2026-12-25T00:00:00Z',
    },
    latest_run: {
      id: latestRunId,
      source_image_id: `img-${num}`,
      run_kind: 'segmentation',
      status: 'completed',
      panels: [
        {
          id: `p-uuid-${num}`,
          local_id: 'panel_001',
          reading_order: 1,
          bbox: { x1: 10, y1: 10, x2: 590, y2: 790 },
          confidence: 0.99,
          requires_review: false,
        },
      ],
      text_regions: [
        {
          id: `r-uuid-${num}-1`,
          local_id: 'region_001',
          reading_order: 1,
          text: `Original ${num}-1`,
          confidence: 0.92,
          polygon: [
            [40, 40],
            [200, 40],
            [200, 90],
            [40, 90],
          ],
          type: 'unclassified',
          requires_review: false,
        },
        {
          id: `r-uuid-${num}-2`,
          local_id: 'region_002',
          reading_order: 2,
          text: `Original ${num}-2`,
          confidence: 0.72,
          polygon: [
            [40, 140],
            [220, 140],
            [220, 190],
            [40, 190],
          ],
          type: 'unclassified',
          requires_review: true,
        },
      ],
      dialogue_candidates: [],
      text_associations: [],
    },
    review: options?.reviewRunId
      ? {
          id: `rev-${num}`,
          project_id: 'proj-1',
          chapter_id: 'chap-1',
          chapter_page_id: pageId,
          processing_run_id: options.reviewRunId,
          version: options.reviewVersion ?? 1,
          panels: [],
          regions: [
            {
              id: 'region_001',
              source_region_id: 'region_001',
              panel_id: null,
              dialogue_candidate_id: null,
              reading_order: 1,
              original_text: `Original ${num}-1`,
              corrected_text: `Corregido ${num}-1`,
              classification: 'dialogue',
              bbox: { x1: 40, y1: 40, x2: 201, y2: 91 },
              polygon: [],
              confidence: 0.92,
              requires_review: false,
              is_manual: false,
              deleted: false,
            },
          ],
          notes: null,
          updated_by: 'studio-web',
          created_at: '2026-12-25T00:00:00Z',
          updated_at: '2026-12-25T00:00:00Z',
        }
      : null,
  };
}

describe('EditorShellComponent hardening', () => {
  let http: HttpTestingController;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [EditorShellComponent],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    })
      .overrideComponent(EditorShellComponent, {
        remove: { imports: [StudioCanvasComponent] },
        add: { imports: [StubStudioCanvasComponent] },
      })
      .compileComponents();
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    http.verify();
  });

  function bootstrapInitialData(comp: EditorShellComponent): void {
    comp.ngOnInit();
    http.expectOne(`${BASE}/health`).flush({
      status: 'ok',
      database_connected: true,
      alembic_revision: '0004_human_reviews',
      storage_root_configured: true,
      ocr_device: 'cpu',
      offline_ready: true,
    });
    http.expectOne(`${BASE}/projects`).flush([projectFixture]);
    http.expectOne(`${BASE}/projects/proj-1/chapters`).flush([chapterFixture]);
    http.expectOne(`${BASE}/chapters/chap-1/pages?limit=200&offset=0`).flush({
      items: [makePage('page-1', 1), makePage('page-2', 2)],
      total: 2,
      limit: 200,
      offset: 0,
    });
    http.expectOne(`${BASE}/jobs?chapter_id=chap-1&limit=20&offset=0`).flush({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });
    http.expectOne(`${BASE}/pages/page-1/editor`).flush(makeEditorPayload('page-1', 1));
  }

  it('cancels stale page request and keeps save disabled while loading', () => {
    const fixture = TestBed.createComponent(EditorShellComponent);
    const comp = fixture.componentInstance;
    bootstrapInitialData(comp);

    comp.requestSelectPage('page-2');
    expect(comp.loadingPage()).toBe(true);
    expect(comp.isBusy()).toBe(true);
    comp.saveReview();

    const firstReq = http.expectOne(`${BASE}/pages/page-2/editor`);
    comp.selectPage('page-1');
    expect(firstReq.cancelled).toBe(true);

    http.expectOne(`${BASE}/pages/page-1/editor`).flush(makeEditorPayload('page-1', 1));
    expect(comp.activePageId()).toBe('page-1');
    expect(comp.loadingPage()).toBe(false);
    expect(comp.regions()[0].original_text).toBe('Original 1-1');
    comp.ngOnDestroy();
  });

  it('preserves form edits when switching regions and guards navigation', () => {
    const fixture = TestBed.createComponent(EditorShellComponent);
    const comp = fixture.componentInstance;
    bootstrapInitialData(comp);

    comp.focusRegion('region_001');
    comp.regionForm.controls.correctedText.setValue('Texto editado manualmente');
    comp.regionForm.controls.correctedText.markAsDirty();
    comp.commitActiveRegionForm();

    comp.focusRegion('region_002');
    expect(comp.regions().find((r) => r.id === 'region_001')?.corrected_text).toBe(
      'Texto editado manualmente',
    );
    expect(comp.regions().find((r) => r.id === 'region_001')?.original_text).toBe('Original 1-1');
    expect(comp.isDirty()).toBe(true);

    comp.requestSelectPage('page-2');
    expect(comp.pendingNavigation()).toEqual({ kind: 'page', id: 'page-2' });
    expect(comp.activePageId()).toBe('page-1');

    comp.cancelPendingNavigation();
    expect(comp.pendingNavigation()).toBeNull();
    expect(comp.isDirty()).toBe(true);

    comp.requestSelectPage('page-2');
    comp.discardAndContinue();
    http.expectOne(`${BASE}/pages/page-2/editor`).flush(makeEditorPayload('page-2', 2));
    expect(comp.activePageId()).toBe('page-2');
    expect(comp.isDirty()).toBe(false);
    comp.ngOnDestroy();
  });

  it('protects pending edits when a background job completes', () => {
    const fixture = TestBed.createComponent(EditorShellComponent);
    const comp = fixture.componentInstance;
    bootstrapInitialData(comp);

    comp.jobs.set([
      {
        id: 'job-1',
        project_id: 'proj-1',
        chapter_id: 'chap-1',
        mode: 'segment_dialogue_ocr',
        status: 'running',
        config_json: {},
        total_pages: 2,
        processed_pages: 1,
        succeeded_pages: 1,
        failed_pages: 0,
        cancel_requested: false,
        worker_id: 'w-1',
        lease_owner: 'w-1',
        lease_expires_at: null,
        heartbeat_at: null,
        owner_generation: 1,
        error_message: null,
        duration_ms: null,
        created_at: '2026-12-25T00:00:00Z',
        updated_at: '2026-12-25T00:00:00Z',
      },
    ]);

    comp.focusRegion('region_001');
    comp.regionForm.controls.correctedText.setValue('Edición protegida');
    comp.regionForm.controls.correctedText.markAsDirty();
    comp.commitActiveRegionForm();

    comp.refreshJobs(true);
    http.expectOne(`${BASE}/jobs?chapter_id=chap-1&limit=20&offset=0`).flush({
      items: [{ ...comp.jobs()[0], status: 'completed', processed_pages: 2, succeeded_pages: 2 }],
      total: 1,
      limit: 20,
      offset: 0,
    });
    http.expectOne(`${BASE}/chapters/chap-1/pages?limit=200&offset=0`).flush({
      items: [makePage('page-1', 1), makePage('page-2', 2)],
      total: 2,
      limit: 200,
      offset: 0,
    });

    expect(comp.newerRunAvailable()).toBe(true);
    expect(comp.regions().find((r) => r.id === 'region_001')?.corrected_text).toBe(
      'Edición protegida',
    );
    comp.ngOnDestroy();
  });

  it('keeps review bound to its origin run and resolves HTTP 409 explicitly', () => {
    const fixture = TestBed.createComponent(EditorShellComponent);
    const comp = fixture.componentInstance;
    comp.ngOnInit();
    http.expectOne(`${BASE}/health`).flush({
      status: 'ok',
      database_connected: true,
      alembic_revision: '0004_human_reviews',
      storage_root_configured: true,
      ocr_device: 'cpu',
      offline_ready: true,
    });
    http.expectOne(`${BASE}/projects`).flush([projectFixture]);
    http.expectOne(`${BASE}/projects/proj-1/chapters`).flush([chapterFixture]);
    http.expectOne(`${BASE}/chapters/chap-1/pages?limit=200&offset=0`).flush({
      items: [makePage('page-1', 1)],
      total: 1,
      limit: 200,
      offset: 0,
    });
    http.expectOne(`${BASE}/jobs?chapter_id=chap-1&limit=20&offset=0`).flush({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });
    http
      .expectOne(`${BASE}/pages/page-1/editor`)
      .flush(
        makeEditorPayload('page-1', 1, {
          reviewRunId: 'run-origin-1',
          reviewVersion: 1,
          latestRunId: 'run-newer-2',
        }),
      );

    expect(comp.activeRunId()).toBe('run-origin-1');
    expect(comp.newerRunAvailable()).toBe(true);
    expect(comp.reviewVersion()).toBe(1);

    comp.focusRegion('region_001');
    comp.regionForm.controls.correctedText.setValue('Mi versión local');
    comp.regionForm.controls.correctedText.markAsDirty();
    comp.commitActiveRegionForm();

    comp.saveReview();
    http
      .expectOne(`${BASE}/pages/page-1/review`)
      .flush(
        { error: { code: 'conflict', message: 'Expected 1, current 2', details: {} } },
        { status: 409, statusText: 'Conflict' },
      );

    expect(comp.conflictState()).not.toBeNull();
    expect(comp.regions()[0].corrected_text).toBe('Mi versión local');

    comp.resolveConflictKeepLocal();
    http.expectOne(`${BASE}/pages/page-1/review`).flush({
      id: 'rev-1',
      project_id: 'proj-1',
      chapter_id: 'chap-1',
      chapter_page_id: 'page-1',
      processing_run_id: 'run-origin-1',
      version: 2,
      panels: [],
      regions: [],
      notes: null,
      updated_by: 'other',
      created_at: '2026-12-25T00:00:00Z',
      updated_at: '2026-12-25T00:00:00Z',
    });

    const retryPut = http.expectOne(`${BASE}/pages/page-1/review`);
    expect(retryPut.request.method).toBe('PUT');
    expect(retryPut.request.body.expected_version).toBe(2);
    expect(retryPut.request.body.processing_run_id).toBe('run-origin-1');
    expect(retryPut.request.body.regions[0].corrected_text).toBe('Mi versión local');
    expect(retryPut.request.body.regions[0].original_text).toBe('Original 1-1');
    retryPut.flush({
      ...retryPut.request.body,
      id: 'rev-1',
      project_id: 'proj-1',
      chapter_id: 'chap-1',
      chapter_page_id: 'page-1',
      version: 3,
      created_at: '2026-12-25T00:00:00Z',
      updated_at: '2026-12-25T00:00:00Z',
    });
    http.expectOne(`${BASE}/chapters/chap-1/pages?limit=200&offset=0`).flush({
      items: [makePage('page-1', 1)],
      total: 1,
      limit: 200,
      offset: 0,
    });

    expect(comp.reviewVersion()).toBe(3);
    expect(comp.conflictState()).toBeNull();
    expect(comp.isDirty()).toBe(false);
    comp.ngOnDestroy();
  });
});
