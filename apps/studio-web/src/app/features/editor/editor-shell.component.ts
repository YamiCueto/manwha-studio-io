import { CommonModule } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, HostListener, OnDestroy, OnInit, computed, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Subscription } from 'rxjs';
import { polygonToBBox } from '../../core/canvas-math';
import { StudioApiService } from '../../core/studio-api.service';
import {
  BatchJob,
  BatchMode,
  Chapter,
  ChapterPage,
  DialogueCandidateSnapshot,
  HealthResponse,
  Project,
  ReadingDirection,
  ReviewedBBox,
  ReviewedPanel,
  ReviewedRegion,
  SupportedLanguage,
  TextClassification,
} from '../../models/studio.models';
import {
  CanvasSelection,
  CanvasTool,
  StudioCanvasComponent,
} from './studio-canvas.component';

interface PendingNavigation {
  kind: 'page' | 'chapter' | 'project';
  id: string;
}

interface ConflictState {
  pageId: string;
  message: string;
}

export function buildReviewSnapshot(panels: ReviewedPanel[], regions: ReviewedRegion[]): string {
  const sortedPanels = [...panels].sort((a, b) => a.id.localeCompare(b.id));
  const sortedRegions = [...regions].sort((a, b) => a.id.localeCompare(b.id));
  return JSON.stringify({ panels: sortedPanels, regions: sortedRegions });
}

@Component({
  selector: 'app-editor-shell',
  standalone: true,
  imports: [CommonModule, ReactiveFormsModule, StudioCanvasComponent],
  template: `
    <div class="studio-shell">
      <header class="topbar">
        <div class="brand">
          <div class="brand-mark">M</div>
          <span>MANHWA STUDIO</span>
          <span class="pill-local">Local</span>
        </div>

        <div class="topbar-selectors">
          <select
            class="select"
            aria-label="Proyecto"
            [disabled]="saving()"
            [value]="activeProjectId() ?? ''"
            (change)="requestSelectProject($any($event.target).value)"
          >
            @if (!projects().length) {
              <option value="">Sin proyectos</option>
            }
            @for (project of projects(); track project.id) {
              <option [value]="project.id">{{ project.name }}</option>
            }
          </select>
          <button class="btn btn-sm" [disabled]="saving()" (click)="openProjectModal.set(true)">+ Proyecto</button>

          <select
            class="select"
            aria-label="Capítulo"
            [disabled]="saving()"
            [value]="activeChapterId() ?? ''"
            (change)="requestSelectChapter($any($event.target).value)"
          >
            @if (!chapters().length) {
              <option value="">Sin capítulos</option>
            }
            @for (chapter of chapters(); track chapter.id) {
              <option [value]="chapter.id">
                Cap. {{ chapter.chapter_number }}{{ chapter.title ? ' — ' + chapter.title : '' }}
              </option>
            }
          </select>
          <button
            class="btn btn-sm"
            [disabled]="!activeProjectId() || saving()"
            (click)="openChapterModal.set(true)"
          >
            + Capítulo
          </button>
        </div>

        <div class="topbar-actions">
          <input
            #fileInput
            type="file"
            multiple
            accept=".png,.jpg,.jpeg,.webp,.zip"
            style="display:none"
            (change)="onFilesPicked($event)"
          />
          <button
            class="btn"
            [disabled]="!activeChapterId() || saving()"
            (click)="fileInput.click()"
          >
            Importar
          </button>
          <button
            class="btn"
            [disabled]="!activeChapterId() || saving()"
            (click)="exportManifest()"
          >
            Exportar
          </button>
          <button
            class="btn btn-primary"
            [disabled]="!activeChapterId() || !pages().length || saving()"
            (click)="openProcessModal.set(true)"
          >
            Procesar capítulo
          </button>
        </div>
      </header>

      <div class="studio-body">
        <aside class="sidebar-left">
          <div class="sidebar-header">
            <span>Páginas</span>
            <span class="mono">{{ pages().length }}</span>
          </div>
          <div class="thumb-list">
            @for (page of pages(); track page.id) {
              <button
                class="thumb-card"
                [class.active]="page.id === activePageId()"
                [disabled]="saving()"
                (click)="requestSelectPage(page.id)"
              >
                <div class="thumb-img-wrap">
                  <img [src]="api.resolveMediaUrl(page.image_url)" [alt]="page.original_filename" />
                </div>
                <div class="thumb-meta">
                  <span>Página {{ page.page_number.toString().padStart(3, '0') }}</span>
                  <span
                    class="status-dot"
                    [ngClass]="page.latest_item_status ?? ''"
                    [title]="page.latest_item_status ?? 'pendiente'"
                  ></span>
                </div>
                <div class="row-gap" style="flex-wrap: wrap;">
                  @if (page.has_review) {
                    <span class="badge badge-ok">Rev v{{ page.review_version }}</span>
                  }
                  @if (page.pending_review_count > 0) {
                    <span class="badge badge-warn">{{ page.pending_review_count }} revisar</span>
                  }
                  @if (page.is_duplicate) {
                    <span class="badge badge-muted">dup</span>
                  }
                </div>
              </button>
            } @empty {
              <div style="color: var(--text-muted); font-size: 12px; padding: 12px;">
                Importa imágenes PNG, JPG, WebP o un archivo ZIP autorizado.
              </div>
            }
          </div>
        </aside>

        <main class="canvas-column">
          <div class="canvas-toolbar">
            <button
              class="btn btn-sm btn-tool"
              [class.active]="tool() === 'select'"
              [disabled]="isBusy()"
              (click)="tool.set('select')"
            >
              Seleccionar
            </button>
            <button
              class="btn btn-sm btn-tool"
              [class.active]="tool() === 'pan'"
              [disabled]="isBusy()"
              (click)="tool.set('pan')"
            >
              Mano
            </button>
            <button
              class="btn btn-sm btn-tool"
              [class.active]="tool() === 'draw'"
              [disabled]="!activePage() || isBusy()"
              (click)="tool.set('draw')"
            >
              Crear región
            </button>
            <span style="width: 1px; height: 18px; background: var(--border-subtle); margin: 0 4px;"></span>
            <button class="btn btn-sm" [disabled]="loadingPage()" (click)="adjustZoom(0.85)">−</button>
            <span class="mono" style="min-width: 48px; text-align: center;">{{ zoomPercent() }}%</span>
            <button class="btn btn-sm" [disabled]="loadingPage()" (click)="adjustZoom(1.18)">+</button>
            <button class="btn btn-sm" [disabled]="loadingPage()" (click)="triggerFit()">Ajustar</button>
          </div>

          <app-studio-canvas
            style="display: contents;"
            [imageUrl]="activeImageUrl()"
            [imageWidth]="activeImageWidth()"
            [imageHeight]="activeImageHeight()"
            [panels]="panels()"
            [regions]="regions()"
            [dialogues]="dialogues()"
            [selection]="selection()"
            [tool]="tool()"
            [zoom]="zoom()"
            [fitTrigger]="fitTrigger()"
            [disabled]="isBusy()"
            (selectionChange)="onCanvasSelection($event)"
            (zoomChange)="zoom.set($event)"
            (regionBBoxChanged)="onRegionBBoxChanged($event)"
            (panelBBoxChanged)="onPanelBBoxChanged($event)"
            (manualRegionCreated)="onManualRegionCreated($event)"
          />
        </main>

        <aside class="inspector-right">
          @if (bannerMessage()) {
            <div class="alert" [class.alert-error]="bannerKind() === 'error'" [class.alert-ok]="bannerKind() === 'ok'">
              {{ bannerMessage() }}
            </div>
          }

          @if (conflictState(); as conflict) {
            <section class="panel-card" style="border-color: rgba(251, 113, 133, 0.55);">
              <div class="panel-title" style="color: var(--rose);">Conflicto de versión (409)</div>
              <div style="font-size: 12px;">{{ conflict.message }}</div>
              <div class="row-gap" style="flex-wrap: wrap;">
                <button class="btn btn-sm btn-primary" (click)="resolveConflictKeepLocal()">
                  Conservar local y reintentar
                </button>
                <button class="btn btn-sm btn-danger" (click)="resolveConflictReloadServer()">
                  Recargar servidor
                </button>
              </div>
            </section>
          }

          @if (newerRunAvailable()) {
            <div class="alert alert-ok" style="display:flex; align-items:center; justify-content:space-between; gap:8px;">
              <span>Existe una ejecución más reciente para esta página.</span>
              <button class="btn btn-sm" (click)="reloadActivePageFromServer()">Recargar</button>
            </div>
          }

          <div class="tab-row">
            <button
              class="btn btn-sm btn-tool"
              [class.active]="rightTab() === 'inspector'"
              (click)="rightTab.set('inspector')"
            >
              Inspector
            </button>
            <button
              class="btn btn-sm btn-tool"
              [class.active]="rightTab() === 'jobs'"
              (click)="rightTab.set('jobs')"
            >
              Trabajos ({{ jobs().length }})
            </button>
          </div>

          @if (rightTab() === 'inspector') {
            <section class="panel-card">
              <div class="panel-title-row">
                <span class="panel-title">Inspector</span>
                <div class="row-gap">
                  @if (isDirty()) {
                    <span class="badge badge-warn">sin guardar</span>
                  }
                  @if (selectedRegion(); as region) {
                    <span
                      class="badge"
                      [class.badge-warn]="region.confidence < 0.8 || region.requires_review"
                      [class.badge-ok]="region.confidence >= 0.8 && !region.requires_review"
                    >
                      {{ (region.confidence * 100).toFixed(0) }}%
                    </span>
                  }
                </div>
              </div>

              @if (loadingPage()) {
                <div style="color: var(--text-secondary); font-size: 12px;">
                  Cargando página... edición y guardado deshabilitados temporalmente.
                </div>
              } @else if (selectedRegion(); as region) {
                <form [formGroup]="regionForm" (ngSubmit)="applyRegionEdits()" style="display:flex; flex-direction:column; gap:10px;">
                  <div style="font-weight: 700;">
                    {{ region.id }}
                    @if (region.is_manual) {
                      <span class="badge badge-muted" style="margin-left: 6px;">manual</span>
                    }
                  </div>
                  <div class="field">
                    <label>Texto detectado</label>
                    <input class="input" [value]="region.original_text || '(manual)'" readonly />
                  </div>
                  <div class="field">
                    <label for="correctedText">Texto corregido</label>
                    <textarea id="correctedText" class="textarea" formControlName="correctedText" (input)="commitActiveRegionForm()"></textarea>
                  </div>
                  <div class="field">
                    <label for="classification">Tipo</label>
                    <select id="classification" class="select" formControlName="classification" (change)="commitActiveRegionForm()">
                      <option value="dialogue">Diálogo</option>
                      <option value="narration">Narración</option>
                      <option value="sfx">Onomatopeya</option>
                      <option value="unclassified">Sin clasificar</option>
                    </select>
                  </div>
                  <label class="row-gap" style="font-size:12px; color: var(--text-secondary);">
                    <input type="checkbox" formControlName="requiresReview" (change)="commitActiveRegionForm()" />
                    Requiere revisión
                  </label>
                  <div class="coords-grid mono">
                    <div class="coords-cell">x1: {{ region.bbox.x1 }}</div>
                    <div class="coords-cell">y1: {{ region.bbox.y1 }}</div>
                    <div class="coords-cell">x2: {{ region.bbox.x2 }}</div>
                    <div class="coords-cell">y2: {{ region.bbox.y2 }}</div>
                  </div>
                  <div class="row-gap">
                    <button type="submit" class="btn btn-sm" [disabled]="isBusy()" style="flex:1;">Aplicar cambio</button>
                    <button type="button" class="btn btn-sm btn-danger" [disabled]="isBusy()" (click)="toggleDeleteSelectedRegion()">
                      {{ region.deleted ? 'Restaurar' : 'Eliminar' }}
                    </button>
                  </div>
                </form>
              } @else if (selectedPanel(); as panel) {
                <div style="display:flex; flex-direction:column; gap:8px;">
                  <div style="font-weight: 700;">Viñeta {{ panel.id }} (orden #{{ panel.reading_order }})</div>
                  <div class="coords-grid mono">
                    <div class="coords-cell">x1: {{ panel.bbox.x1 }}</div>
                    <div class="coords-cell">y1: {{ panel.bbox.y1 }}</div>
                    <div class="coords-cell">x2: {{ panel.bbox.x2 }}</div>
                    <div class="coords-cell">y2: {{ panel.bbox.y2 }}</div>
                  </div>
                  <button class="btn btn-sm btn-danger" [disabled]="isBusy()" (click)="toggleDeleteSelectedPanel()">
                    {{ panel.deleted ? 'Restaurar viñeta' : 'Ocultar viñeta' }}
                  </button>
                </div>
              } @else {
                <div style="color: var(--text-muted); font-size: 12px;">
                  Selecciona una región o viñeta en el lienzo, o usa «Crear región».
                </div>
              }

              <button
                class="btn btn-primary"
                [disabled]="!activePageId() || isBusy()"
                (click)="saveReview()"
              >
                {{ saving() ? 'Guardando...' : 'Guardar corrección' }}
              </button>
              <div style="font-size: 11px; color: var(--text-muted);" class="mono">
                Versión revisión: v{{ reviewVersion() }}
                @if (activeRunId(); as rid) {
                  · run {{ rid.slice(0, 8) }}
                }
              </div>
            </section>

            <section class="panel-card">
              <div class="panel-title-row">
                <span class="panel-title">Orden de lectura</span>
                <span class="badge badge-muted">{{ activeRegionsCount() }}</span>
              </div>
              <div class="order-list">
                @for (region of sortedRegions(); track region.id; let idx = $index) {
                  <div
                    class="order-item"
                    [class.active]="selection()?.kind === 'region' && selection()?.id === region.id"
                    [class.deleted]="region.deleted"
                    (click)="!isBusy() && focusRegion(region.id)"
                  >
                    <span class="mono" style="color: var(--text-muted);">{{ region.reading_order }}</span>
                    <span class="order-item-label">
                      {{ region.corrected_text || region.original_text || region.id }}
                    </span>
                    <button
                      class="btn btn-sm"
                      [disabled]="idx === 0 || isBusy()"
                      (click)="$event.stopPropagation(); moveRegion(region.id, -1)"
                    >
                      ↑
                    </button>
                    <button
                      class="btn btn-sm"
                      [disabled]="idx === sortedRegions().length - 1 || isBusy()"
                      (click)="$event.stopPropagation(); moveRegion(region.id, 1)"
                    >
                      ↓
                    </button>
                  </div>
                } @empty {
                  <div style="color: var(--text-muted); font-size: 12px;">Sin regiones registradas.</div>
                }
              </div>
            </section>
          } @else {
            <section class="panel-card">
              <div class="panel-title-row">
                <span class="panel-title">Cola de trabajos</span>
                <button class="btn btn-sm" [disabled]="!activeChapterId()" (click)="refreshJobs()">
                  Actualizar
                </button>
              </div>
              @for (job of jobs(); track job.id) {
                <div class="job-card">
                  <div class="panel-title-row">
                    <strong>{{ job.mode }}</strong>
                    <span
                      class="badge"
                      [class.badge-ok]="job.status === 'completed'"
                      [class.badge-warn]="job.status === 'failed' || job.status === 'partial' || job.status === 'interrupted'"
                      [class.badge-muted]="job.status === 'pending' || job.status === 'running' || job.status === 'cancelled'"
                    >
                      {{ job.status }}
                    </span>
                  </div>
                  <div class="progress-track">
                    <div
                      class="progress-fill"
                      [style.width.%]="job.total_pages ? (job.processed_pages / job.total_pages) * 100 : 0"
                    ></div>
                  </div>
                  <div class="mono" style="color: var(--text-secondary);">
                    {{ job.processed_pages }}/{{ job.total_pages }} · ok={{ job.succeeded_pages }} fail={{ job.failed_pages }}
                    @if (job.cancel_requested) {
                      · cancelando
                    }
                  </div>
                  <div class="row-gap" style="flex-wrap: wrap;">
                    @if (job.status === 'pending' || job.status === 'running') {
                      <button class="btn btn-sm btn-danger" (click)="cancelJob(job.id)">Cancelar</button>
                    }
                    @if (job.status === 'interrupted' || job.status === 'cancelled') {
                      <button class="btn btn-sm" (click)="resumeJob(job.id)">Reanudar</button>
                    }
                    @if (job.status === 'failed' || job.status === 'partial') {
                      <button class="btn btn-sm" (click)="retryJob(job.id)">Reintentar</button>
                    }
                    <button class="btn btn-sm" (click)="recoverJob(job.id)">Recuperar</button>
                  </div>
                </div>
              } @empty {
                <div style="color: var(--text-muted); font-size: 12px;">Sin trabajos en este capítulo.</div>
              }
            </section>
          }
        </aside>
      </div>

      <footer class="statusbar">
        <div class="status-group">
          <span
            class="status-dot"
            [class.completed]="health()?.database_connected"
            [class.failed]="!health()?.database_connected"
          ></span>
          <span>
            {{ health()?.database_connected ? 'MariaDB conectado' : 'MariaDB desconectado' }}
            @if (health()?.alembic_revision) {
              · {{ health()?.alembic_revision }}
            }
          </span>
        </div>
        <div class="status-group">
          @if (activeJob(); as job) {
            <span>Trabajo {{ job.status }}: {{ job.processed_pages }}/{{ job.total_pages }}</span>
          }
          <span>{{ zoomPercent() }}%</span>
          @if (activePage(); as page) {
            <span>Página {{ page.page_number.toString().padStart(3, '0') }}</span>
          }
          <span>CPU · OCR local</span>
        </div>
      </footer>

      @if (pendingNavigation()) {
        <div class="modal-backdrop">
          <div class="modal-card">
            <h3 class="modal-title">Cambios sin guardar</h3>
            <div style="font-size: 12px; color: var(--text-secondary);">
              Hay correcciones pendientes en esta página. ¿Qué deseas hacer antes de cambiar de contexto?
            </div>
            <div class="modal-actions">
              <button type="button" class="btn" (click)="cancelPendingNavigation()">Cancelar</button>
              <button type="button" class="btn btn-danger" (click)="discardAndContinue()">Descartar</button>
              <button type="button" class="btn btn-primary" (click)="saveAndContinue()">Guardar y continuar</button>
            </div>
          </div>
        </div>
      }

      @if (openProjectModal()) {
        <div class="modal-backdrop" (click)="openProjectModal.set(false)">
          <form class="modal-card" [formGroup]="projectForm" (ngSubmit)="submitProject()" (click)="$event.stopPropagation()">
            <h3 class="modal-title">Nuevo proyecto</h3>
            <div class="field">
              <label for="pName">Nombre</label>
              <input id="pName" class="input" formControlName="name" />
            </div>
            <div class="field">
              <label for="pSlug">Slug (minúsculas, guiones)</label>
              <input id="pSlug" class="input mono" formControlName="slug" />
            </div>
            <div class="field">
              <label for="pDesc">Descripción</label>
              <input id="pDesc" class="input" formControlName="description" />
            </div>
            <div class="modal-actions">
              <button type="button" class="btn" (click)="openProjectModal.set(false)">Cancelar</button>
              <button type="submit" class="btn btn-primary" [disabled]="projectForm.invalid">Crear</button>
            </div>
          </form>
        </div>
      }

      @if (openChapterModal()) {
        <div class="modal-backdrop" (click)="openChapterModal.set(false)">
          <form class="modal-card" [formGroup]="chapterForm" (ngSubmit)="submitChapter()" (click)="$event.stopPropagation()">
            <h3 class="modal-title">Nuevo capítulo</h3>
            <div class="field">
              <label for="cNum">Número</label>
              <input id="cNum" class="input mono" formControlName="chapterNumber" />
            </div>
            <div class="field">
              <label for="cTitle">Título</label>
              <input id="cTitle" class="input" formControlName="title" />
            </div>
            <div class="modal-actions">
              <button type="button" class="btn" (click)="openChapterModal.set(false)">Cancelar</button>
              <button type="submit" class="btn btn-primary" [disabled]="chapterForm.invalid">Crear</button>
            </div>
          </form>
        </div>
      }

      @if (openProcessModal()) {
        <div class="modal-backdrop" (click)="openProcessModal.set(false)">
          <form class="modal-card" [formGroup]="processForm" (ngSubmit)="submitProcessJob()" (click)="$event.stopPropagation()">
            <h3 class="modal-title">Procesar capítulo</h3>
            <div class="field">
              <label for="jMode">Modo</label>
              <select id="jMode" class="select" formControlName="mode">
                <option value="segment_dialogue_ocr">Segmentación + globos + OCR</option>
                <option value="segment_ocr">Segmentación + OCR</option>
                <option value="segment_only">Solo segmentación</option>
                <option value="ocr_only">Solo OCR</option>
              </select>
            </div>
            <div class="field">
              <label for="jLang">Idioma OCR</label>
              <select id="jLang" class="select" formControlName="language">
                <option value="es">Español (es)</option>
                <option value="en">Inglés (en)</option>
                <option value="korean">Coreano (korean)</option>
                <option value="japan">Japonés (japan)</option>
              </select>
            </div>
            <div class="field">
              <label for="jOrder">Orden de lectura</label>
              <select id="jOrder" class="select" formControlName="readingOrder">
                <option value="ltr">Izquierda a derecha (LTR)</option>
                <option value="rtl">Derecha a izquierda (RTL)</option>
              </select>
            </div>
            <div class="field">
              <label for="jConf">Confianza mínima</label>
              <input id="jConf" class="input mono" type="number" step="0.05" min="0" max="1" formControlName="minConfidence" />
            </div>
            <label class="row-gap" style="font-size: 12px;">
              <input type="checkbox" formControlName="offline" />
              Modo offline estricto
            </label>
            <div class="modal-actions">
              <button type="button" class="btn" (click)="openProcessModal.set(false)">Cancelar</button>
              <button type="submit" class="btn btn-primary">Encolar trabajo</button>
            </div>
          </form>
        </div>
      }
    </div>
  `,
})
export class EditorShellComponent implements OnInit, OnDestroy {
  readonly api = inject(StudioApiService);
  private readonly fb = inject(FormBuilder);

  readonly health = signal<HealthResponse | null>(null);
  readonly projects = signal<Project[]>([]);
  readonly chapters = signal<Chapter[]>([]);
  readonly pages = signal<ChapterPage[]>([]);
  readonly jobs = signal<BatchJob[]>([]);
  readonly activeProjectId = signal<string | null>(null);
  readonly activeChapterId = signal<string | null>(null);
  readonly activePageId = signal<string | null>(null);
  readonly activeImageUrl = signal<string | null>(null);
  readonly activeImageWidth = signal(0);
  readonly activeImageHeight = signal(0);
  readonly activeRunId = signal<string | null>(null);
  readonly panels = signal<ReviewedPanel[]>([]);
  readonly regions = signal<ReviewedRegion[]>([]);
  readonly dialogues = signal<DialogueCandidateSnapshot[]>([]);
  readonly reviewVersion = signal(0);
  readonly selection = signal<CanvasSelection | null>(null);
  readonly tool = signal<CanvasTool>('select');
  readonly rightTab = signal<'inspector' | 'jobs'>('inspector');
  readonly zoom = signal(1);
  readonly fitTrigger = signal(0);
  readonly loadingPage = signal(false);
  readonly saving = signal(false);
  readonly newerRunAvailable = signal(false);
  readonly conflictState = signal<ConflictState | null>(null);
  readonly pendingNavigation = signal<PendingNavigation | null>(null);
  readonly bannerMessage = signal<string | null>(null);
  readonly bannerKind = signal<'ok' | 'error'>('ok');

  readonly openProjectModal = signal(false);
  readonly openChapterModal = signal(false);
  readonly openProcessModal = signal(false);

  private readonly baselineSnapshot = signal<string>(buildReviewSnapshot([], []));
  private readonly formDirtySignal = signal(false);

  readonly isBusy = computed(() => this.loadingPage() || this.saving());
  readonly isDirty = computed(
    () =>
      !this.loadingPage() &&
      this.activePageId() !== null &&
      (this.formDirtySignal() ||
        buildReviewSnapshot(this.panels(), this.regions()) !== this.baselineSnapshot()),
  );

  readonly activePage = computed(
    () => this.pages().find((p) => p.id === this.activePageId()) ?? null,
  );
  readonly zoomPercent = computed(() => Math.round(this.zoom() * 100));
  readonly sortedRegions = computed(() =>
    [...this.regions()].sort((a, b) => a.reading_order - b.reading_order),
  );
  readonly activeRegionsCount = computed(
    () => this.regions().filter((r) => !r.deleted).length,
  );
  readonly selectedRegion = computed(() => {
    const sel = this.selection();
    if (!sel || sel.kind !== 'region') {
      return null;
    }
    return this.regions().find((r) => r.id === sel.id) ?? null;
  });
  readonly selectedPanel = computed(() => {
    const sel = this.selection();
    if (!sel || sel.kind !== 'panel') {
      return null;
    }
    return this.panels().find((p) => p.id === sel.id) ?? null;
  });
  readonly activeJob = computed(
    () =>
      this.jobs().find((j) => j.status === 'running' || j.status === 'pending') ??
      this.jobs()[0] ??
      null,
  );

  readonly regionForm = this.fb.nonNullable.group({
    correctedText: [''],
    classification: ['unclassified' as TextClassification],
    requiresReview: [false],
  });

  readonly projectForm = this.fb.nonNullable.group({
    name: ['', Validators.required],
    slug: ['', [Validators.required, Validators.pattern(/^[a-z0-9][a-z0-9_-]*$/)]],
    description: [''],
  });

  readonly chapterForm = this.fb.nonNullable.group({
    chapterNumber: ['', Validators.required],
    title: [''],
  });

  readonly processForm = this.fb.nonNullable.group({
    mode: ['segment_dialogue_ocr' as BatchMode],
    language: ['es' as SupportedLanguage],
    readingOrder: ['ltr' as ReadingDirection],
    minConfidence: [0.8],
    offline: [true],
  });

  private pollTimer: ReturnType<typeof setInterval> | null = null;
  private projectsSub: Subscription | null = null;
  private chaptersSub: Subscription | null = null;
  private pagesSub: Subscription | null = null;
  private pageLoadSub: Subscription | null = null;
  private jobsSub: Subscription | null = null;
  private saveSub: Subscription | null = null;
  private projectReqSeq = 0;
  private chapterReqSeq = 0;
  private pagesReqSeq = 0;
  private pageLoadReqSeq = 0;
  private jobsReqSeq = 0;
  private saveReqSeq = 0;

  @HostListener('window:beforeunload', ['$event'])
  onBeforeUnload(event: BeforeUnloadEvent): void {
    if (this.isDirty()) {
      event.preventDefault();
    }
  }

  ngOnInit(): void {
    this.api.health().subscribe({
      next: (h) => this.health.set(h),
      error: () =>
        this.showBanner('No se pudo conectar con la API local en 127.0.0.1:8000.', 'error'),
    });
    this.loadProjects();
    this.pollTimer = setInterval(() => {
      if (
        this.activeChapterId() &&
        this.jobs().some((j) => j.status === 'pending' || j.status === 'running')
      ) {
        this.refreshJobs(true);
      }
    }, 2000);
  }

  ngOnDestroy(): void {
    if (this.pollTimer) {
      clearInterval(this.pollTimer);
    }
    this.projectsSub?.unsubscribe();
    this.chaptersSub?.unsubscribe();
    this.pagesSub?.unsubscribe();
    this.pageLoadSub?.unsubscribe();
    this.jobsSub?.unsubscribe();
    this.saveSub?.unsubscribe();
  }

  loadProjects(selectId?: string): void {
    this.projectsSub?.unsubscribe();
    const seq = ++this.projectReqSeq;
    this.projectsSub = this.api.listProjects().subscribe({
      next: (items) => {
        if (seq !== this.projectReqSeq) {
          return;
        }
        this.projects.set(items);
        const chosen = selectId ?? this.activeProjectId() ?? items[0]?.id ?? null;
        if (chosen) {
          this.onProjectSelected(chosen);
        }
      },
      error: (err) => this.handleHttpError(err),
    });
  }

  requestSelectProject(projectId: string): void {
    if (projectId === (this.activeProjectId() ?? '')) {
      return;
    }
    this.commitActiveRegionForm();
    if (this.isDirty()) {
      this.pendingNavigation.set({ kind: 'project', id: projectId });
      return;
    }
    this.onProjectSelected(projectId);
  }

  requestSelectChapter(chapterId: string): void {
    if (chapterId === (this.activeChapterId() ?? '')) {
      return;
    }
    this.commitActiveRegionForm();
    if (this.isDirty()) {
      this.pendingNavigation.set({ kind: 'chapter', id: chapterId });
      return;
    }
    this.onChapterSelected(chapterId);
  }

  requestSelectPage(pageId: string): void {
    if (pageId === this.activePageId()) {
      return;
    }
    this.commitActiveRegionForm();
    if (this.isDirty()) {
      this.pendingNavigation.set({ kind: 'page', id: pageId });
      return;
    }
    this.selectPage(pageId);
  }

  cancelPendingNavigation(): void {
    this.pendingNavigation.set(null);
  }

  discardAndContinue(): void {
    const nav = this.pendingNavigation();
    this.pendingNavigation.set(null);
    this.conflictState.set(null);
    this.formDirtySignal.set(false);
    this.regionForm.markAsPristine();
    if (!nav) {
      return;
    }
    this.executeNavigation(nav);
  }

  saveAndContinue(): void {
    const nav = this.pendingNavigation();
    if (!nav) {
      return;
    }
    this.saveReview(() => {
      this.pendingNavigation.set(null);
      this.executeNavigation(nav);
    });
  }

  private executeNavigation(nav: PendingNavigation): void {
    if (nav.kind === 'project') {
      this.onProjectSelected(nav.id);
    } else if (nav.kind === 'chapter') {
      this.onChapterSelected(nav.id);
    } else {
      this.selectPage(nav.id);
    }
  }

  onProjectSelected(projectId: string): void {
    this.chaptersSub?.unsubscribe();
    this.pagesSub?.unsubscribe();
    this.pageLoadSub?.unsubscribe();
    this.jobsSub?.unsubscribe();
    this.saveSub?.unsubscribe();
    this.saveReqSeq++;
    this.saving.set(false);
    const seq = ++this.chapterReqSeq;
    this.activeProjectId.set(projectId || null);
    this.activeChapterId.set(null);
    this.chapters.set([]);
    this.pages.set([]);
    this.jobs.set([]);
    this.clearEditor();
    if (!projectId) {
      return;
    }
    this.chaptersSub = this.api.listChapters(projectId).subscribe({
      next: (items) => {
        if (seq !== this.chapterReqSeq || this.activeProjectId() !== projectId) {
          return;
        }
        this.chapters.set(items);
        if (items[0]) {
          this.onChapterSelected(items[0].id);
        }
      },
      error: (err) => this.handleHttpError(err),
    });
  }

  onChapterSelected(chapterId: string): void {
    this.pagesSub?.unsubscribe();
    this.pageLoadSub?.unsubscribe();
    this.jobsSub?.unsubscribe();
    this.saveSub?.unsubscribe();
    this.saveReqSeq++;
    this.saving.set(false);
    this.activeChapterId.set(chapterId || null);
    this.pages.set([]);
    this.jobs.set([]);
    this.clearEditor();
    if (!chapterId) {
      return;
    }
    this.loadPages(chapterId);
    this.refreshJobs();
  }

  loadPages(chapterId: string, selectPageId?: string, reloadEditor = true): void {
    this.pagesSub?.unsubscribe();
    const seq = ++this.pagesReqSeq;
    this.pagesSub = this.api.listPages(chapterId).subscribe({
      next: (res) => {
        if (seq !== this.pagesReqSeq || this.activeChapterId() !== chapterId) {
          return;
        }
        this.pages.set(res.items);
        if (!reloadEditor) {
          return;
        }
        const target = selectPageId ?? this.activePageId() ?? res.items[0]?.id ?? null;
        if (target && res.items.some((p) => p.id === target)) {
          this.selectPage(target);
        } else if (res.items[0]) {
          this.selectPage(res.items[0].id);
        }
      },
      error: (err) => this.handleHttpError(err),
    });
  }

  selectPage(pageId: string): void {
    this.pageLoadSub?.unsubscribe();
    this.saveSub?.unsubscribe();
    this.saveReqSeq++;
    this.saving.set(false);
    const seq = ++this.pageLoadReqSeq;
    this.loadingPage.set(true);
    this.activePageId.set(pageId);
    this.activeImageUrl.set(null);
    this.activeImageWidth.set(0);
    this.activeImageHeight.set(0);
    this.activeRunId.set(null);
    this.panels.set([]);
    this.regions.set([]);
    this.dialogues.set([]);
    this.selection.set(null);
    this.conflictState.set(null);
    this.newerRunAvailable.set(false);
    this.formDirtySignal.set(false);
    this.regionForm.markAsPristine();

    this.pageLoadSub = this.api.getPageEditor(pageId).subscribe({
      next: (payload) => {
        if (seq !== this.pageLoadReqSeq || this.activePageId() !== pageId) {
          return;
        }
        this.activeImageUrl.set(this.api.resolveMediaUrl(payload.image.content_url));
        this.activeImageWidth.set(payload.image.width);
        this.activeImageHeight.set(payload.image.height);
        this.dialogues.set(payload.latest_run?.dialogue_candidates ?? []);

        let nextPanels: ReviewedPanel[] = [];
        let nextRegions: ReviewedRegion[] = [];

        if (payload.review) {
          const originRunId = payload.review.processing_run_id ?? payload.latest_run?.id ?? null;
          this.activeRunId.set(originRunId);
          this.reviewVersion.set(payload.review.version);
          nextPanels = payload.review.panels;
          nextRegions = payload.review.regions;
          if (
            payload.latest_run &&
            payload.review.processing_run_id &&
            payload.latest_run.id !== payload.review.processing_run_id
          ) {
            this.newerRunAvailable.set(true);
          }
        } else if (payload.latest_run) {
          this.activeRunId.set(payload.latest_run.id);
          this.reviewVersion.set(0);
          nextPanels = payload.latest_run.panels.map((p) => ({
            id: p.local_id,
            source_panel_id: p.local_id,
            reading_order: p.reading_order,
            bbox: p.bbox,
            confidence: p.confidence,
            requires_review: p.requires_review,
            is_manual: false,
            deleted: false,
          }));
          const assocByRegion = new Map(
            payload.latest_run.text_associations.map((a) => [a.text_region_id, a]),
          );
          nextRegions = payload.latest_run.text_regions.map((r) => {
            const assoc = assocByRegion.get(r.id);
            const bbox =
              assoc?.global_bbox ??
              polygonToBBox(r.polygon, payload.image.width, payload.image.height);
            return {
              id: r.local_id,
              source_region_id: r.local_id,
              panel_id: assoc?.panel_id ?? null,
              dialogue_candidate_id: assoc?.dialogue_candidate_id ?? null,
              reading_order: r.reading_order,
              original_text: r.text,
              corrected_text: r.text,
              classification: (['dialogue', 'narration', 'sfx', 'unclassified'].includes(r.type)
                ? r.type
                : 'unclassified') as TextClassification,
              bbox,
              polygon: r.polygon,
              confidence: r.confidence,
              requires_review: r.requires_review,
              is_manual: false,
              deleted: false,
            };
          });
        } else {
          this.activeRunId.set(null);
          this.reviewVersion.set(0);
        }

        this.panels.set(nextPanels);
        this.regions.set(nextRegions);
        this.baselineSnapshot.set(buildReviewSnapshot(nextPanels, nextRegions));
        this.formDirtySignal.set(false);
        this.loadingPage.set(false);
        this.triggerFit();
      },
      error: (err) => {
        if (seq !== this.pageLoadReqSeq || this.activePageId() !== pageId) {
          return;
        }
        this.loadingPage.set(false);
        this.handleHttpError(err);
      },
    });
  }

  reloadActivePageFromServer(): void {
    const pageId = this.activePageId();
    if (!pageId) {
      return;
    }
    this.selectPage(pageId);
  }

  commitActiveRegionForm(): void {
    const sel = this.selection();
    if (!sel || sel.kind !== 'region') {
      return;
    }
    if (!this.regionForm.dirty) {
      return;
    }
    const raw = this.regionForm.getRawValue();
    this.regions.update((list) =>
      list.map((r) =>
        r.id === sel.id
          ? {
              ...r,
              corrected_text: raw.correctedText,
              classification: raw.classification,
              requires_review: raw.requiresReview,
            }
          : r,
      ),
    );
    this.regionForm.markAsPristine();
    this.formDirtySignal.set(false);
  }

  onCanvasSelection(sel: CanvasSelection | null): void {
    if (this.isBusy()) {
      return;
    }
    this.commitActiveRegionForm();
    this.selection.set(sel);
    if (sel?.kind === 'region') {
      const region = this.regions().find((r) => r.id === sel.id);
      if (region) {
        this.regionForm.reset(
          {
            correctedText: region.corrected_text,
            classification: region.classification,
            requiresReview: region.requires_review,
          },
          { emitEvent: false },
        );
        this.regionForm.markAsPristine();
        this.rightTab.set('inspector');
      }
    }
  }

  focusRegion(regionId: string): void {
    this.onCanvasSelection({ kind: 'region', id: regionId });
  }

  onRegionBBoxChanged(event: { id: string; bbox: ReviewedBBox }): void {
    if (this.isBusy()) {
      return;
    }
    this.regions.update((list) =>
      list.map((r) => (r.id === event.id ? { ...r, bbox: event.bbox } : r)),
    );
  }

  onPanelBBoxChanged(event: { id: string; bbox: ReviewedBBox }): void {
    if (this.isBusy()) {
      return;
    }
    this.panels.update((list) =>
      list.map((p) => (p.id === event.id ? { ...p, bbox: event.bbox } : p)),
    );
  }

  onManualRegionCreated(bbox: ReviewedBBox): void {
    if (this.isBusy()) {
      return;
    }
    this.commitActiveRegionForm();
    const nextNum = this.regions().length + 1;
    const id = `manual_${nextNum.toString().padStart(3, '0')}`;
    const created: ReviewedRegion = {
      id,
      source_region_id: null,
      panel_id: null,
      dialogue_candidate_id: null,
      reading_order: nextNum,
      original_text: '',
      corrected_text: '',
      classification: 'dialogue',
      bbox,
      polygon: [
        [bbox.x1, bbox.y1],
        [bbox.x2, bbox.y1],
        [bbox.x2, bbox.y2],
        [bbox.x1, bbox.y2],
      ],
      confidence: 1,
      requires_review: false,
      is_manual: true,
      deleted: false,
    };
    this.regions.update((list) => [...list, created]);
    this.tool.set('select');
    this.onCanvasSelection({ kind: 'region', id });
  }

  applyRegionEdits(): void {
    if (this.isBusy()) {
      return;
    }
    const sel = this.selection();
    if (!sel || sel.kind !== 'region') {
      return;
    }
    const raw = this.regionForm.getRawValue();
    this.regions.update((list) =>
      list.map((r) =>
        r.id === sel.id
          ? {
              ...r,
              corrected_text: raw.correctedText,
              classification: raw.classification,
              requires_review: raw.requiresReview,
            }
          : r,
      ),
    );
    this.regionForm.markAsPristine();
    this.formDirtySignal.set(false);
    this.showBanner('Cambio aplicado localmente. Pulsa «Guardar corrección».', 'ok');
  }

  toggleDeleteSelectedRegion(): void {
    if (this.isBusy()) {
      return;
    }
    const sel = this.selection();
    if (!sel || sel.kind !== 'region') {
      return;
    }
    this.regions.update((list) =>
      list.map((r) => (r.id === sel.id ? { ...r, deleted: !r.deleted } : r)),
    );
  }

  toggleDeleteSelectedPanel(): void {
    if (this.isBusy()) {
      return;
    }
    const sel = this.selection();
    if (!sel || sel.kind !== 'panel') {
      return;
    }
    this.panels.update((list) =>
      list.map((p) => (p.id === sel.id ? { ...p, deleted: !p.deleted } : p)),
    );
  }

  moveRegion(regionId: string, delta: number): void {
    if (this.isBusy()) {
      return;
    }
    this.commitActiveRegionForm();
    const ordered = this.sortedRegions();
    const index = ordered.findIndex((r) => r.id === regionId);
    const swapIndex = index + delta;
    if (index < 0 || swapIndex < 0 || swapIndex >= ordered.length) {
      return;
    }
    const next = [...ordered];
    const [moved] = next.splice(index, 1);
    next.splice(swapIndex, 0, moved);
    this.regions.set(next.map((r, idx) => ({ ...r, reading_order: idx + 1 })));
  }

  saveReview(onSuccess?: () => void): void {
    const pageId = this.activePageId();
    if (!pageId || this.isBusy()) {
      return;
    }
    this.commitActiveRegionForm();
    const panelsSnapshot = this.panels();
    const regionsSnapshot = this.regions();
    const expectedVersion = this.reviewVersion();
    const originRunId = this.activeRunId();
    const targetLoadSeq = this.pageLoadReqSeq;
    const targetSaveSeq = ++this.saveReqSeq;

    this.saving.set(true);
    this.conflictState.set(null);
    this.saveSub?.unsubscribe();
    this.saveSub = this.api
      .savePageReview(pageId, {
        expected_version: expectedVersion,
        processing_run_id: originRunId,
        panels: panelsSnapshot,
        regions: regionsSnapshot,
        notes: null,
        updated_by: 'studio-web',
      })
      .subscribe({
        next: (saved) => {
          if (
            targetSaveSeq !== this.saveReqSeq ||
            targetLoadSeq !== this.pageLoadReqSeq ||
            this.activePageId() !== pageId
          ) {
            return;
          }
          this.saving.set(false);
          this.reviewVersion.set(saved.version);
          this.baselineSnapshot.set(buildReviewSnapshot(panelsSnapshot, regionsSnapshot));
          this.formDirtySignal.set(false);
          this.conflictState.set(null);
          this.showBanner(`Corrección guardada (v${saved.version}).`, 'ok');
          const chId = this.activeChapterId();
          if (chId) {
            this.loadPages(chId, pageId, false);
          }
          onSuccess?.();
        },
        error: (err) => {
          if (
            targetSaveSeq !== this.saveReqSeq ||
            targetLoadSeq !== this.pageLoadReqSeq ||
            this.activePageId() !== pageId
          ) {
            return;
          }
          this.saving.set(false);
          if (err instanceof HttpErrorResponse && err.status === 409) {
            this.conflictState.set({
              pageId,
              message:
                err.error?.error?.message ??
                'La revisión cambió en el servidor. Tus cambios locales siguen intactos.',
            });
            return;
          }
          this.handleHttpError(err);
        },
      });
  }

  resolveConflictReloadServer(): void {
    const conflict = this.conflictState();
    this.conflictState.set(null);
    if (!conflict) {
      return;
    }
    this.selectPage(conflict.pageId);
  }

  resolveConflictKeepLocal(): void {
    const conflict = this.conflictState();
    if (!conflict || this.activePageId() !== conflict.pageId || this.isBusy()) {
      return;
    }
    this.saving.set(true);
    const targetLoadSeq = this.pageLoadReqSeq;
    const targetSaveSeq = ++this.saveReqSeq;
    this.api.getPageReview(conflict.pageId).subscribe({
      next: (latest) => {
        if (
          targetSaveSeq !== this.saveReqSeq ||
          targetLoadSeq !== this.pageLoadReqSeq ||
          this.activePageId() !== conflict.pageId
        ) {
          return;
        }
        this.reviewVersion.set(latest?.version ?? 0);
        this.saving.set(false);
        this.conflictState.set(null);
        this.saveReview();
      },
      error: (err) => {
        if (targetSaveSeq !== this.saveReqSeq) {
          return;
        }
        this.saving.set(false);
        this.handleHttpError(err);
      },
    });
  }

  submitProject(): void {
    if (this.projectForm.invalid) {
      return;
    }
    const { name, slug, description } = this.projectForm.getRawValue();
    this.api.createProject(name, slug, description || null).subscribe({
      next: (created) => {
        this.openProjectModal.set(false);
        this.projectForm.reset();
        this.loadProjects(created.id);
        this.showBanner(`Proyecto «${created.name}» creado.`, 'ok');
      },
      error: (err) => this.handleHttpError(err),
    });
  }

  submitChapter(): void {
    const projectId = this.activeProjectId();
    if (!projectId || this.chapterForm.invalid) {
      return;
    }
    const { chapterNumber, title } = this.chapterForm.getRawValue();
    this.api.createChapter(projectId, chapterNumber, title || null).subscribe({
      next: (created) => {
        this.openChapterModal.set(false);
        this.chapterForm.reset();
        this.chapters.update((list) => [...list, created]);
        this.onChapterSelected(created.id);
        this.showBanner(`Capítulo ${created.chapter_number} creado.`, 'ok');
      },
      error: (err) => this.handleHttpError(err),
    });
  }

  onFilesPicked(event: Event): void {
    const input = event.target as HTMLInputElement;
    const files = input.files ? Array.from(input.files) : [];
    const chapterId = this.activeChapterId();
    input.value = '';
    if (!files.length || !chapterId) {
      return;
    }
    this.api.importFiles(chapterId, files).subscribe({
      next: (res) => {
        this.showBanner(
          `Importadas: ${res.pages_imported} · Omitidas: ${res.pages_skipped_existing} · Duplicadas: ${res.duplicates_detected}.`,
          'ok',
        );
        this.loadPages(chapterId, undefined, !this.isDirty());
      },
      error: (err) => this.handleHttpError(err),
    });
  }

  submitProcessJob(): void {
    const projectId = this.activeProjectId();
    const chapterId = this.activeChapterId();
    if (!projectId || !chapterId) {
      return;
    }
    const raw = this.processForm.getRawValue();
    this.api
      .createJob({
        project_id: projectId,
        chapter_id: chapterId,
        mode: raw.mode,
        language: raw.mode === 'segment_only' ? null : raw.language,
        reading_order: raw.readingOrder,
        min_confidence: Number(raw.minConfidence),
        offline: raw.offline,
      })
      .subscribe({
        next: () => {
          this.openProcessModal.set(false);
          this.rightTab.set('jobs');
          this.refreshJobs();
          this.showBanner('Trabajo encolado para el trabajador local.', 'ok');
        },
        error: (err) => this.handleHttpError(err),
      });
  }

  refreshJobs(reloadPagesOnFinish = false): void {
    const chapterId = this.activeChapterId();
    if (!chapterId) {
      return;
    }
    this.jobsSub?.unsubscribe();
    const seq = ++this.jobsReqSeq;
    const hadActive = this.jobs().some((j) => j.status === 'pending' || j.status === 'running');
    this.jobsSub = this.api.listJobs(chapterId).subscribe({
      next: (res) => {
        if (seq !== this.jobsReqSeq || this.activeChapterId() !== chapterId) {
          return;
        }
        this.jobs.set(res.items);
        const nowActive = res.items.some((j) => j.status === 'pending' || j.status === 'running');
        if (reloadPagesOnFinish && hadActive && !nowActive) {
          if (this.isDirty()) {
            this.newerRunAvailable.set(true);
            this.showBanner(
              'El trabajo finalizó. Tus cambios locales sin guardar se conservaron intactos.',
              'ok',
            );
            this.loadPages(chapterId, this.activePageId() ?? undefined, false);
          } else {
            this.loadPages(chapterId, this.activePageId() ?? undefined, true);
          }
        }
      },
      error: (err) => this.handleHttpError(err),
    });
  }

  cancelJob(jobId: string): void {
    this.api.cancelJob(jobId).subscribe({
      next: () => this.refreshJobs(),
      error: (err) => this.handleHttpError(err),
    });
  }

  resumeJob(jobId: string): void {
    this.api.resumeJob(jobId).subscribe({
      next: () => this.refreshJobs(),
      error: (err) => this.handleHttpError(err),
    });
  }

  retryJob(jobId: string): void {
    this.api.retryJob(jobId).subscribe({
      next: () => this.refreshJobs(),
      error: (err) => this.handleHttpError(err),
    });
  }

  recoverJob(jobId: string): void {
    this.api.recoverJob(jobId).subscribe({
      next: (res) => {
        this.showBanner(`Ítems reconciliados: ${res.reconciled_items}.`, 'ok');
        this.refreshJobs();
      },
      error: (err) => this.handleHttpError(err),
    });
  }

  exportManifest(): void {
    const chapterId = this.activeChapterId();
    if (!chapterId) {
      return;
    }
    this.api.exportChapter(chapterId, this.activeJob()?.id ?? null).subscribe({
      next: (res) => {
        const blob = new Blob([JSON.stringify(res.manifest, null, 2)], {
          type: 'application/json',
        });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = res.manifest_filename;
        a.click();
        URL.revokeObjectURL(url);
        this.showBanner(`Manifiesto exportado: ${res.manifest_filename}.`, 'ok');
      },
      error: (err) => this.handleHttpError(err),
    });
  }

  adjustZoom(factor: number): void {
    this.zoom.update((z) => Math.max(0.1, Math.min(4.0, Number((z * factor).toFixed(3)))));
  }

  triggerFit(): void {
    this.fitTrigger.update((n) => n + 1);
  }

  private clearEditor(): void {
    this.pageLoadReqSeq++;
    this.loadingPage.set(false);
    this.activePageId.set(null);
    this.activeImageUrl.set(null);
    this.activeImageWidth.set(0);
    this.activeImageHeight.set(0);
    this.activeRunId.set(null);
    this.panels.set([]);
    this.regions.set([]);
    this.dialogues.set([]);
    this.selection.set(null);
    this.reviewVersion.set(0);
    this.baselineSnapshot.set(buildReviewSnapshot([], []));
    this.formDirtySignal.set(false);
    this.regionForm.markAsPristine();
    this.conflictState.set(null);
    this.newerRunAvailable.set(false);
  }

  private showBanner(message: string, kind: 'ok' | 'error'): void {
    this.bannerMessage.set(message);
    this.bannerKind.set(kind);
  }

  private handleHttpError(err: unknown): void {
    if (err instanceof HttpErrorResponse) {
      const apiMsg = err.error?.error?.message;
      const prefix = err.status === 409 ? 'Conflicto (409): ' : '';
      this.showBanner(`${prefix}${apiMsg ?? err.message}`, 'error');
      return;
    }
    this.showBanner('Error inesperado al comunicarse con la API local.', 'error');
  }
}
