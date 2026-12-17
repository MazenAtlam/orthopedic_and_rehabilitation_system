"""Service exceptions. Each maps to one HTTP status from plan section B6.

Error body (Phase 1 convention, code + readable message):
    {"error": {"code": "UNSUPPORTED_IMAGE", "message": "..."}}

Messages must never contain patient data, pixel values or report text,
because the backend passes 422 messages through to the user.
"""

from __future__ import annotations


class ServiceError(Exception):
    status: int = 500
    code: str = "INTERNAL_ERROR"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ValidationFailed(ServiceError):
    status = 422
    code = "VALIDATION_ERROR"


class Unauthorized(ServiceError):
    status = 401
    code = "UNAUTHORIZED"


class StudyNotFound(ServiceError):
    status = 404
    code = "STUDY_NOT_FOUND"


class UnsupportedImage(ServiceError):
    """Not DICOM, wrong modality, multi-frame, multi-instance, undecodable."""

    status = 422
    code = "UNSUPPORTED_IMAGE"


class OrthancUnavailable(ServiceError):
    status = 502
    code = "ORTHANC_UNAVAILABLE"


class StorageUnavailable(ServiceError):
    status = 502
    code = "STORAGE_UNAVAILABLE"


class ConfigError(RuntimeError):
    """Raised at startup. The service refuses to start (plan B3)."""
