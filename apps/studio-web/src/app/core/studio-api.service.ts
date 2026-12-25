import { HttpClient } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';
import {
  BatchJob,
  BatchMode,
  Chapter,
  ChapterExportResponse,
  ChapterImportResponse,
  HealthResponse,
  PageEditorPayload,
  PageReview,
  PaginatedJobsResponse,
  PaginatedPagesResponse,
  Project,
  ReadingDirection,
  SavePageReviewPayload,
  SupportedLanguage,
} from '../models/studio.models';

@Injectable({ providedIn: 'root' })
export class StudioApiService {
  private readonly http = inject(HttpClient);
  readonly origin = 'http://127.0.0.1:8000';
  readonly baseUrl = `${this.origin}/api/v1`;

  resolveMediaUrl(relativeApiUrl: string): string {
    if (relativeApiUrl.startsWith('http://') || relativeApiUrl.startsWith('https://')) {
      return relativeApiUrl;
    }
    return `${this.origin}${relativeApiUrl}`;
  }

  health(): Observable<HealthResponse> {
    return this.http.get<HealthResponse>(`${this.baseUrl}/health`);
  }

  listProjects(): Observable<Project[]> {
    return this.http.get<Project[]>(`${this.baseUrl}/projects`);
  }

  createProject(name: string, slug: string, description: string | null): Observable<Project> {
    return this.http.post<Project>(`${this.baseUrl}/projects`, { name, slug, description });
  }

  listChapters(projectId: string): Observable<Chapter[]> {
    return this.http.get<Chapter[]>(`${this.baseUrl}/projects/${projectId}/chapters`);
  }

  createChapter(
    projectId: string,
    chapterNumber: string,
    title: string | null,
  ): Observable<Chapter> {
    return this.http.post<Chapter>(`${this.baseUrl}/projects/${projectId}/chapters`, {
      chapter_number: chapterNumber,
      title,
    });
  }

  listPages(chapterId: string, limit = 200, offset = 0): Observable<PaginatedPagesResponse> {
    return this.http.get<PaginatedPagesResponse>(
      `${this.baseUrl}/chapters/${chapterId}/pages?limit=${limit}&offset=${offset}`,
    );
  }

  importFiles(chapterId: string, files: File[]): Observable<ChapterImportResponse> {
    const form = new FormData();
    for (const file of files) {
      form.append('files', file, file.name);
    }
    return this.http.post<ChapterImportResponse>(
      `${this.baseUrl}/chapters/${chapterId}/import`,
      form,
    );
  }

  createJob(payload: {
    project_id: string;
    chapter_id: string;
    mode: BatchMode;
    language: SupportedLanguage | null;
    reading_order: ReadingDirection;
    min_confidence: number;
    offline: boolean;
  }): Observable<BatchJob> {
    return this.http.post<BatchJob>(`${this.baseUrl}/jobs`, payload);
  }

  listJobs(chapterId: string): Observable<PaginatedJobsResponse> {
    return this.http.get<PaginatedJobsResponse>(
      `${this.baseUrl}/jobs?chapter_id=${chapterId}&limit=20&offset=0`,
    );
  }

  cancelJob(jobId: string): Observable<{ job_id: string; status: string; message: string }> {
    return this.http.post<{ job_id: string; status: string; message: string }>(
      `${this.baseUrl}/jobs/${jobId}/cancel`,
      {},
    );
  }

  resumeJob(jobId: string): Observable<BatchJob> {
    return this.http.post<BatchJob>(`${this.baseUrl}/jobs/${jobId}/resume`, {});
  }

  retryJob(jobId: string): Observable<BatchJob> {
    return this.http.post<BatchJob>(`${this.baseUrl}/jobs/${jobId}/retry`, {});
  }

  recoverJob(jobId: string): Observable<{ job_id: string; reconciled_items: number }> {
    return this.http.post<{ job_id: string; reconciled_items: number }>(
      `${this.baseUrl}/jobs/${jobId}/recover`,
      {},
    );
  }

  getPageEditor(pageId: string): Observable<PageEditorPayload> {
    return this.http.get<PageEditorPayload>(`${this.baseUrl}/pages/${pageId}/editor`);
  }

  getPageReview(pageId: string): Observable<PageReview | null> {
    return this.http.get<PageReview | null>(`${this.baseUrl}/pages/${pageId}/review`);
  }

  savePageReview(pageId: string, payload: SavePageReviewPayload): Observable<PageReview> {
    return this.http.put<PageReview>(`${this.baseUrl}/pages/${pageId}/review`, payload);
  }

  exportChapter(chapterId: string, jobId?: string | null): Observable<ChapterExportResponse> {
    const query = jobId ? `?job_id=${jobId}` : '';
    return this.http.post<ChapterExportResponse>(
      `${this.baseUrl}/chapters/${chapterId}/export${query}`,
      {},
    );
  }
}
