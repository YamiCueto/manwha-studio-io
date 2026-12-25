class ManhwaOcrError(Exception):
    """Base error for domain and application failures."""


class InvalidImageError(ManhwaOcrError):
    """Raised when an input image is missing, unreadable, corrupt, or unsupported."""


class UnsupportedLanguageError(ManhwaOcrError):
    """Raised when an OCR language code is not supported."""


class OcrInferenceError(ManhwaOcrError):
    """Raised when local OCR inference fails."""


class PersistenceError(ManhwaOcrError):
    """Raised when writing OCR outputs fails."""
