from __future__ import annotations

from types import TracebackType

from sqlalchemy.orm import Session, sessionmaker

from manhwa_ocr.infrastructure.database.batch_repositories import (
    SqlAlchemyBatchJobRepository,
    SqlAlchemyChapterPageRepository,
)
from manhwa_ocr.infrastructure.database.repositories import (
    SqlAlchemyArtifactRepository,
    SqlAlchemyChapterRepository,
    SqlAlchemyProcessingRunRepository,
    SqlAlchemyProjectRepository,
    SqlAlchemySourceImageRepository,
)
from manhwa_ocr.infrastructure.database.review_repositories import (
    SqlAlchemyPageReviewRepository,
)


class SqlAlchemyUnitOfWork:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._session: Session | None = None

    def __enter__(self) -> SqlAlchemyUnitOfWork:
        self._session = self._session_factory()
        self.projects = SqlAlchemyProjectRepository(self._session)
        self.chapters = SqlAlchemyChapterRepository(self._session)
        self.source_images = SqlAlchemySourceImageRepository(self._session)
        self.runs = SqlAlchemyProcessingRunRepository(self._session)
        self.artifacts = SqlAlchemyArtifactRepository(self._session)
        self.chapter_pages = SqlAlchemyChapterPageRepository(self._session)
        self.batch_jobs = SqlAlchemyBatchJobRepository(self._session)
        self.reviews = SqlAlchemyPageReviewRepository(self._session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        if self._session is None:
            return
        try:
            if exc_type is not None:
                self.rollback()
        finally:
            self._session.close()
            self._session = None

    def commit(self) -> None:
        if self._session is None:
            raise RuntimeError("UnitOfWork session is not active.")
        self._session.commit()

    def flush(self) -> None:
        if self._session is None:
            raise RuntimeError("UnitOfWork session is not active.")
        self._session.flush()

    def rollback(self) -> None:
        if self._session is None:
            return
        self._session.rollback()
