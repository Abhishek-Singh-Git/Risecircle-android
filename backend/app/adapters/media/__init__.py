"""Isolated media inspection and sanitization adapters (S47)."""

from app.adapters.media.sanitizer import (
    MediaValidationError,
    SanitizedMedia,
    sanitize_media,
)

__all__ = ["MediaValidationError", "SanitizedMedia", "sanitize_media"]
