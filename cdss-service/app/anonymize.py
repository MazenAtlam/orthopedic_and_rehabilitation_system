"""Second-line anonymization with PyDICOM (plan B5 step 3, Phase 1 security 6).

Orthanc already anonymizes the copy. This removes the identifying tags again
so a misconfigured Orthanc can never feed identified data into the pipeline.
The dataset only lives in memory; only the pixel overlay is written to disk.
"""

from __future__ import annotations

from pydicom.dataset import Dataset

# Patient, physician, institution and date tags. Dates are quasi-identifiers.
IDENTIFYING_KEYWORDS: tuple[str, ...] = (
    "PatientName",
    "PatientID",
    "PatientBirthDate",
    "PatientBirthTime",
    "PatientSex",
    "PatientAge",
    "PatientSize",
    "PatientWeight",
    "PatientAddress",
    "PatientTelephoneNumbers",
    "PatientMotherBirthName",
    "PatientComments",
    "OtherPatientIDs",
    "OtherPatientIDsSequence",
    "OtherPatientNames",
    "IssuerOfPatientID",
    "MedicalRecordLocator",
    "EthnicGroup",
    "Occupation",
    "AdditionalPatientHistory",
    "ReferringPhysicianName",
    "PerformingPhysicianName",
    "PhysiciansOfRecord",
    "NameOfPhysiciansReadingStudy",
    "RequestingPhysician",
    "OperatorsName",
    "InstitutionName",
    "InstitutionAddress",
    "InstitutionalDepartmentName",
    "StationName",
    "DeviceSerialNumber",
    "AccessionNumber",
    "StudyID",
    "RequestAttributesSequence",
    "StudyDate",
    "SeriesDate",
    "AcquisitionDate",
    "ContentDate",
    "StudyTime",
    "SeriesTime",
    "AcquisitionTime",
    "ContentTime",
    "AcquisitionDateTime",
)


def scrub(ds: Dataset) -> Dataset:
    """Remove identifying and private tags in place and return the dataset."""
    for keyword in IDENTIFYING_KEYWORDS:
        if keyword in ds:
            delattr(ds, keyword)
    ds.remove_private_tags()
    return ds


def remaining_identifiers(ds: Dataset) -> list[str]:
    """Keywords from IDENTIFYING_KEYWORDS still present (used by tests)."""
    return [k for k in IDENTIFYING_KEYWORDS if k in ds]
