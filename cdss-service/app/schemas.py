"""Request and response schemas (plan B4, B5 steps 1 and 10, section 8 contract).

AnalyzeResponse enforces every rule the backend checks in C1 step 3, so a
response that would be rejected by the backend is never sent: the service
fails with 500 instead. The backend can reuse these validators verbatim.
"""

from __future__ import annotations

import re

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StrictStr,
    model_validator,
)

from app.config import MODEL_VERSION_PATTERN

# Orthanc identifiers are SHA-1 based: five groups of 8 lowercase hex digits.
# Enforcing this also prevents path tricks in the Orthanc URL ("../", "?").
ORTHANC_ID_PATTERN = r"^[0-9a-f]{8}(-[0-9a-f]{8}){4}$"
ORTHANC_ID_RE = re.compile(ORTHANC_ID_PATTERN)

REPORT_PREFIX = "AI-assisted result, requires clinician review."
NO_FRACTURE_FINDING = "No fracture detected"
NO_FRACTURE_REPORT_LINE = (
    "No fracture detected by AI. This does not exclude a fracture."
)
POSITIVE_FINDING_RE = re.compile(r"^Possible fracture \((\d+) regions?\)$")


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    # StrictInt rejects "12", 12.0 and true; gt=0 rejects 0 and negatives.
    scan_id: StrictInt = Field(gt=0)
    orthanc_id: StrictStr = Field(min_length=1, pattern=ORTHANC_ID_PATTERN)


class Detection(BaseModel):
    """One box. x, y = top-left corner; w, h = size. Fractions of the original
    image width and height, all in [0, 1], with x + w <= 1 and y + h <= 1."""

    model_config = ConfigDict(frozen=True)

    label: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    w: float = Field(ge=0.0, le=1.0)
    h: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _inside_image(self) -> Detection:
        if self.x + self.w > 1.0 or self.y + self.h > 1.0:
            raise ValueError("box extends outside the image (x + w or y + h > 1)")
        return self


class AnalyzeResponse(BaseModel):
    model_config = ConfigDict(frozen=True, protected_namespaces=())

    scan_id: int = Field(gt=0)
    model_version: str = Field(pattern=MODEL_VERSION_PATTERN, max_length=64)
    finding: str
    confidence: float | None = Field(ge=0.0, le=1.0)
    detections: list[Detection]
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    report_text: str

    @model_validator(mode="after")
    def _consistent(self) -> AnalyzeResponse:
        n = len(self.detections)
        if not self.report_text.startswith(REPORT_PREFIX):
            raise ValueError("report_text must start with the clinician-review line")
        if n == 0:
            if self.finding != NO_FRACTURE_FINDING:
                raise ValueError("finding must be 'No fracture detected' with no boxes")
            if self.confidence is not None:
                raise ValueError("confidence must be null when there are no boxes (D3)")
            if NO_FRACTURE_REPORT_LINE not in self.report_text:
                raise ValueError("report_text must say a fracture is not excluded")
            return self
        match = POSITIVE_FINDING_RE.fullmatch(self.finding)
        if match is None or int(match.group(1)) != n:
            raise ValueError("finding must be 'Possible fracture (N regions)' (D10)")
        expected_word = "region" if n == 1 else "regions"
        if not self.finding.endswith(f"{expected_word})"):
            raise ValueError("use '(1 region)' for one box and '(N regions)' otherwise")
        if self.confidence is None:
            raise ValueError("confidence is required when boxes exist")
        if self.confidence != max(d.confidence for d in self.detections):
            raise ValueError("confidence must equal the highest box confidence")
        confidences = [d.confidence for d in self.detections]
        if confidences != sorted(confidences, reverse=True):
            raise ValueError("detections must be sorted by confidence, descending")
        return self
