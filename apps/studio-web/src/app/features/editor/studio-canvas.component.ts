import {
  AfterViewInit,
  Component,
  ElementRef,
  EventEmitter,
  Input,
  OnChanges,
  OnDestroy,
  Output,
  SimpleChanges,
  ViewChild,
} from '@angular/core';
import Konva from 'konva';
import {
  clampBBoxToImage,
  computeFitScale,
  rectPointsToBBox,
  stageToImagePoint,
} from '../../core/canvas-math';
import {
  DialogueCandidateSnapshot,
  ReviewedBBox,
  ReviewedPanel,
  ReviewedRegion,
} from '../../models/studio.models';

export type CanvasTool = 'select' | 'pan' | 'draw';
export type SelectionKind = 'region' | 'panel';

export interface CanvasSelection {
  kind: SelectionKind;
  id: string;
}

@Component({
  selector: 'app-studio-canvas',
  standalone: true,
  template: `
    <div #host class="canvas-stage-host">
      @if (!imageUrl) {
        <div class="canvas-placeholder">
          <div>
            <div style="font-size: 14px; font-weight: 600; margin-bottom: 6px;">
              Sin página seleccionada
            </div>
            <div>Crea o selecciona un proyecto, capítulo e importa imágenes locales.</div>
          </div>
        </div>
      }
    </div>
  `,
})
export class StudioCanvasComponent implements AfterViewInit, OnChanges, OnDestroy {
  @ViewChild('host', { static: true }) private hostRef!: ElementRef<HTMLDivElement>;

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

  private stage: Konva.Stage | null = null;
  private imageLayer: Konva.Layer | null = null;
  private overlayLayer: Konva.Layer | null = null;
  private transformer: Konva.Transformer | null = null;
  private resizeObserver: ResizeObserver | null = null;
  private loadedImageUrl: string | null = null;
  private imageElement: HTMLImageElement | null = null;
  private drawStart: { x: number; y: number } | null = null;
  private draftRect: Konva.Rect | null = null;
  private nodeMap = new Map<string, Konva.Rect>();
  private lastFitTrigger = 0;

  ngAfterViewInit(): void {
    const el = this.hostRef.nativeElement;
    this.stage = new Konva.Stage({
      container: el,
      width: Math.max(300, el.clientWidth),
      height: Math.max(300, el.clientHeight),
      draggable: this.tool === 'pan',
    });
    this.imageLayer = new Konva.Layer();
    this.overlayLayer = new Konva.Layer();
    this.transformer = new Konva.Transformer({
      rotateEnabled: false,
      keepRatio: false,
      anchorStroke: '#f59e0b',
      anchorFill: '#151822',
      anchorSize: 8,
      borderStroke: '#f59e0b',
      borderStrokeWidth: 2,
      ignoreStroke: true,
      boundBoxFunc: (oldBox, newBox) => {
        if (Math.abs(newBox.width) < 8 || Math.abs(newBox.height) < 8) {
          return oldBox;
        }
        return newBox;
      },
    });
    this.stage.add(this.imageLayer);
    this.stage.add(this.overlayLayer);
    this.bindStageEvents();

    this.resizeObserver = new ResizeObserver(() => {
      if (!this.stage) {
        return;
      }
      this.stage.width(Math.max(200, el.clientWidth));
      this.stage.height(Math.max(200, el.clientHeight));
      this.stage.batchDraw();
    });
    this.resizeObserver.observe(el);

    this.syncImage();
    this.renderOverlays();
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (!this.stage) {
      return;
    }
    if (changes['tool'] || changes['disabled']) {
      this.stage.draggable(!this.disabled && this.tool === 'pan');
      this.hostRef.nativeElement.style.cursor = this.disabled
        ? 'wait'
        : this.tool === 'pan'
          ? 'grab'
          : this.tool === 'draw'
            ? 'crosshair'
            : 'default';
    }
    if (changes['imageUrl']) {
      this.syncImage();
    }
    if (changes['zoom'] && !changes['imageUrl']) {
      this.applyZoom(this.zoom);
    }
    if (changes['fitTrigger'] && this.fitTrigger !== this.lastFitTrigger) {
      this.lastFitTrigger = this.fitTrigger;
      this.fitImageToViewport();
    }
    if (
      changes['panels'] ||
      changes['regions'] ||
      changes['dialogues'] ||
      changes['selection'] ||
      changes['tool'] ||
      changes['disabled']
    ) {
      this.renderOverlays();
    }
  }

  ngOnDestroy(): void {
    this.resizeObserver?.disconnect();
    this.stage?.destroy();
    this.stage = null;
  }

  private bindStageEvents(): void {
    if (!this.stage || !this.overlayLayer) {
      return;
    }
    const stage = this.stage;
    stage.on('wheel', (event) => {
      event.evt.preventDefault();
      const pointer = stage.getPointerPosition();
      if (!pointer) {
        return;
      }
      const oldScale = stage.scaleX();
      const direction = event.evt.deltaY > 0 ? 1 / 1.12 : 1.12;
      const nextScale = Math.max(0.1, Math.min(4.0, oldScale * direction));
      const mousePointTo = stageToImagePoint(pointer, stage.position(), oldScale);
      stage.scale({ x: nextScale, y: nextScale });
      stage.position({
        x: pointer.x - mousePointTo.x * nextScale,
        y: pointer.y - mousePointTo.y * nextScale,
      });
      stage.batchDraw();
      this.zoomChange.emit(Number(nextScale.toFixed(3)));
    });

    stage.on('mousedown touchstart', (event) => {
      if (this.disabled) {
        return;
      }
      if (this.tool === 'draw' && this.imageWidth > 0 && this.imageHeight > 0) {
        const pointer = stage.getPointerPosition();
        if (!pointer) {
          return;
        }
        const imgPt = stageToImagePoint(pointer, stage.position(), stage.scaleX());
        this.drawStart = imgPt;
        this.draftRect?.destroy();
        this.draftRect = new Konva.Rect({
          x: imgPt.x,
          y: imgPt.y,
          width: 1,
          height: 1,
          stroke: '#7c6af6',
          strokeWidth: 2,
          dash: [6, 4],
          fill: 'rgba(124, 106, 246, 0.16)',
        });
        this.overlayLayer?.add(this.draftRect);
        this.overlayLayer?.batchDraw();
        return;
      }
      if (event.target === stage && this.tool === 'select') {
        this.selectionChange.emit(null);
      }
    });

    stage.on('mousemove touchmove', () => {
      if (this.tool !== 'draw' || !this.drawStart || !this.draftRect) {
        return;
      }
      const pointer = stage.getPointerPosition();
      if (!pointer) {
        return;
      }
      const current = stageToImagePoint(pointer, stage.position(), stage.scaleX());
      this.draftRect.setAttrs({
        x: Math.min(this.drawStart.x, current.x),
        y: Math.min(this.drawStart.y, current.y),
        width: Math.abs(current.x - this.drawStart.x),
        height: Math.abs(current.y - this.drawStart.y),
      });
      this.overlayLayer?.batchDraw();
    });

    stage.on('mouseup touchend', () => {
      if (this.tool !== 'draw' || !this.drawStart || !this.draftRect) {
        return;
      }
      const pointer = stage.getPointerPosition();
      const start = this.drawStart;
      this.drawStart = null;
      this.draftRect.destroy();
      this.draftRect = null;
      this.overlayLayer?.batchDraw();
      if (!pointer) {
        return;
      }
      const end = stageToImagePoint(pointer, stage.position(), stage.scaleX());
      if (Math.abs(end.x - start.x) < 10 || Math.abs(end.y - start.y) < 10) {
        return;
      }
      const bbox = rectPointsToBBox(start, end, this.imageWidth, this.imageHeight);
      this.manualRegionCreated.emit(bbox);
    });
  }

  private syncImage(): void {
    if (!this.imageLayer) {
      return;
    }
    if (!this.imageUrl) {
      this.loadedImageUrl = null;
      this.imageElement = null;
      this.imageLayer.destroyChildren();
      this.imageLayer.batchDraw();
      this.renderOverlays();
      return;
    }
    if (this.loadedImageUrl === this.imageUrl && this.imageElement) {
      this.renderImageNode();
      return;
    }
    const url = this.imageUrl;
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      if (this.imageUrl !== url) {
        return;
      }
      this.loadedImageUrl = url;
      this.imageElement = img;
      this.renderImageNode();
      this.fitImageToViewport();
      this.renderOverlays();
    };
    img.src = url;
  }

  private renderImageNode(): void {
    if (!this.imageLayer || !this.imageElement) {
      return;
    }
    this.imageLayer.destroyChildren();
    const konvaImg = new Konva.Image({
      image: this.imageElement,
      x: 0,
      y: 0,
      width: this.imageWidth || this.imageElement.naturalWidth,
      height: this.imageHeight || this.imageElement.naturalHeight,
      listening: false,
    });
    this.imageLayer.add(konvaImg);
    this.imageLayer.batchDraw();
  }

  private fitImageToViewport(): void {
    if (!this.stage) {
      return;
    }
    const w = this.imageWidth || this.imageElement?.naturalWidth || 0;
    const h = this.imageHeight || this.imageElement?.naturalHeight || 0;
    if (!w || !h) {
      return;
    }
    const scale = computeFitScale(this.stage.width(), this.stage.height(), w, h, 28);
    this.stage.scale({ x: scale, y: scale });
    this.stage.position({
      x: (this.stage.width() - w * scale) / 2,
      y: Math.max(16, (this.stage.height() - h * scale) / 2),
    });
    this.stage.batchDraw();
    this.zoomChange.emit(Number(scale.toFixed(3)));
  }

  private applyZoom(nextScale: number): void {
    if (!this.stage) {
      return;
    }
    const stage = this.stage;
    const safeScale = Math.max(0.1, Math.min(4.0, nextScale));
    const center = { x: stage.width() / 2, y: stage.height() / 2 };
    const focus = stageToImagePoint(center, stage.position(), stage.scaleX());
    stage.scale({ x: safeScale, y: safeScale });
    stage.position({
      x: center.x - focus.x * safeScale,
      y: center.y - focus.y * safeScale,
    });
    stage.batchDraw();
  }

  private regionStroke(region: ReviewedRegion): string {
    if (this.selection?.kind === 'region' && this.selection.id === region.id) {
      return '#f59e0b';
    }
    if (region.requires_review || region.confidence < 0.8) {
      return '#f59e0b';
    }
    if (region.classification === 'dialogue') {
      return '#34d399';
    }
    if (region.classification === 'narration') {
      return '#a78bfa';
    }
    if (region.classification === 'sfx') {
      return '#fb7185';
    }
    return '#94a3b8';
  }

  private renderOverlays(): void {
    if (!this.overlayLayer || !this.transformer) {
      return;
    }
    const layer = this.overlayLayer;
    layer.destroyChildren();
    this.nodeMap.clear();
    const canEdit = !this.disabled && this.tool === 'select';

    for (const panel of this.panels) {
      if (panel.deleted) {
        continue;
      }
      const isSelected = this.selection?.kind === 'panel' && this.selection.id === panel.id;
      const rect = new Konva.Rect({
        x: panel.bbox.x1,
        y: panel.bbox.y1,
        width: panel.bbox.x2 - panel.bbox.x1,
        height: panel.bbox.y2 - panel.bbox.y1,
        stroke: isSelected ? '#f59e0b' : '#60a5fa',
        strokeWidth: isSelected ? 4 : 3,
        fill: isSelected ? 'rgba(245, 158, 11, 0.08)' : 'rgba(96, 165, 250, 0.05)',
        draggable: canEdit,
      });
      rect.on('click tap', (ev) => {
        if (this.tool !== 'select') {
          return;
        }
        ev.cancelBubble = true;
        this.selectionChange.emit({ kind: 'panel', id: panel.id });
      });
      rect.on('dragend transformend', () => {
        const bbox = clampBBoxToImage(
          {
            x1: rect.x(),
            y1: rect.y(),
            x2: rect.x() + rect.width() * rect.scaleX(),
            y2: rect.y() + rect.height() * rect.scaleY(),
          },
          this.imageWidth,
          this.imageHeight,
        );
        rect.scale({ x: 1, y: 1 });
        this.panelBBoxChanged.emit({ id: panel.id, bbox });
      });
      layer.add(rect);
      this.nodeMap.set(`panel:${panel.id}`, rect);

      const badge = new Konva.Label({
        x: panel.bbox.x1 + 6,
        y: panel.bbox.y1 + 6,
        listening: false,
      });
      badge.add(new Konva.Tag({ fill: '#3b82f6', cornerRadius: 5 }));
      badge.add(
        new Konva.Text({
          text: String(panel.reading_order),
          fontSize: 16,
          fontStyle: 'bold',
          fill: '#ffffff',
          padding: 6,
        }),
      );
      layer.add(badge);
    }

    for (const cand of this.dialogues) {
      layer.add(
        new Konva.Rect({
          x: cand.bbox.x1,
          y: cand.bbox.y1,
          width: cand.bbox.x2 - cand.bbox.x1,
          height: cand.bbox.y2 - cand.bbox.y1,
          stroke: 'rgba(52, 211, 153, 0.65)',
          strokeWidth: 2,
          dash: [8, 6],
          listening: false,
        }),
      );
    }

    for (const region of this.regions) {
      if (region.deleted) {
        continue;
      }
      const stroke = this.regionStroke(region);
      const isSelected = this.selection?.kind === 'region' && this.selection.id === region.id;
      const rect = new Konva.Rect({
        x: region.bbox.x1,
        y: region.bbox.y1,
        width: region.bbox.x2 - region.bbox.x1,
        height: region.bbox.y2 - region.bbox.y1,
        stroke,
        strokeWidth: isSelected ? 3.5 : 2.5,
        dash: isSelected ? [] : [8, 5],
        fill: isSelected ? 'rgba(245, 158, 11, 0.14)' : 'rgba(52, 211, 153, 0.08)',
        draggable: canEdit,
      });
      rect.on('click tap', (ev) => {
        if (this.tool !== 'select') {
          return;
        }
        ev.cancelBubble = true;
        this.selectionChange.emit({ kind: 'region', id: region.id });
      });
      rect.on('dragend transformend', () => {
        const bbox = clampBBoxToImage(
          {
            x1: rect.x(),
            y1: rect.y(),
            x2: rect.x() + rect.width() * rect.scaleX(),
            y2: rect.y() + rect.height() * rect.scaleY(),
          },
          this.imageWidth,
          this.imageHeight,
        );
        rect.scale({ x: 1, y: 1 });
        this.regionBBoxChanged.emit({ id: region.id, bbox });
      });
      layer.add(rect);
      this.nodeMap.set(`region:${region.id}`, rect);

      const tag = new Konva.Label({
        x: region.bbox.x1,
        y: Math.max(0, region.bbox.y1 - 22),
        listening: false,
      });
      tag.add(new Konva.Tag({ fill: stroke, cornerRadius: 4 }));
      tag.add(
        new Konva.Text({
          text: `#${region.reading_order}`,
          fontSize: 12,
          fontStyle: 'bold',
          fill: '#0d0f15',
          padding: 4,
        }),
      );
      layer.add(tag);
    }

    layer.add(this.transformer);
    const activeKey = this.selection ? `${this.selection.kind}:${this.selection.id}` : null;
    const activeNode = activeKey ? this.nodeMap.get(activeKey) : undefined;
    this.transformer.nodes(activeNode && canEdit ? [activeNode] : []);
    layer.batchDraw();
  }
}
