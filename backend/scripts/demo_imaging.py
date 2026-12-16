"""Real CT, MR and X-ray studies for the imaging and CDSS pages (demo mode only).

    flask --app wsgi demo-imaging      (also run at the end of ``flask demo-data``)

Each case is one clinical story told through the same HTTP routes the web pages
use: the doctor sees the patient (encounter, note, problem, coded diagnosis,
medical record), orders the study, the radiology desk schedules it, the images
arrive in the PACS with the order's accession number (which completes the
order), the radiologist writes the report, the doctor runs the AI fracture
check and accepts or rejects it, and measurements are saved on the images.

The images are real: CT, MR and X-ray files from Wikimedia Commons
(``cdss-service/demo/commons``, see SOURCES.md for authors and licences) and
radiographs from the FracAtlas set. They are converted to DICOM for fictional
demo patients. After the API steps one direct database step dates each story
(visit, order, study, report, AI result) in the past, like ``demo-data`` does.

Running it twice does nothing the second time: every study has a fixed UID.
"""

from __future__ import annotations

import base64
import copy
import io
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import click
import numpy as np
from flask import Flask, current_app
from flask.cli import with_appcontext
from PIL import Image, ImageDraw
from sqlalchemy import text

from app.utils.common import db
from scripts.demo_data import (
    CLINIC_TZ,
    ORTHO_RELEASE,
    PASSWORD,
    ROOT,
    STEP_HOURS,
    Api,
    StepFailed,
    backdate,
)

COMMONS = ROOT / "cdss-service" / "demo" / "commons"
FRACATLAS = ROOT / "cdss-service" / "demo" / "fracatlas"
RADIOLOGIST = "radiologist1@hcis.test"
ADMIN = "admin@hcis.test"
DR_SALEH = "doctor1@hcis.test"
DR_HASSAN = "dr.hassan@hcis.test"
DR_MARIAM = "dr.mariam@hcis.test"
DEVICES = {"DX": "DX-ROOM-1", "CT": "CT-1", "MR": "MR-1"}

# New demo patients for the imaging stories (fictional; e-mails end in @hcis.test).
NEW_PATIENTS = [
    ("Hany Abdelaziz", "1969-04-11", "male"),
    ("Walid Sabry", "1983-09-27", "male"),
    ("Mariam Fouad", "1999-02-08", "female"),
    ("Nadia Kamel", "1956-03-19", "female"),
    ("Laila Hassan", "1971-06-30", "female"),
    ("Omar Gamal", "2004-12-01", "male"),
]

# The orthopedic terminology release, extended with the imaging diagnoses
# (real WHO ICD-10 codes; local concept identifiers, not SNOMED CT).
IMAGING_RELEASE: dict[str, Any] = copy.deepcopy(ORTHO_RELEASE)
IMAGING_RELEASE["version"] = "2026-12-ortho-imaging"
IMAGING_RELEASE["notes"] = (
    ORTHO_RELEASE["notes"] + " Adds the fracture and soft-tissue diagnoses of "
    "the imaging demo studies."
)
IMAGING_RELEASE["codes"] += [
    {"code": "S82.1", "description": "Fracture of upper end of tibia"},
    {"code": "S82.6", "description": "Fracture of lateral malleolus"},
    {"code": "S82.8", "description": "Fractures of other parts of lower leg"},
    {"code": "S92.0", "description": "Fracture of calcaneus"},
    {"code": "S32.4", "description": "Fracture of acetabulum"},
    {"code": "S83.2", "description": "Tear of meniscus, current"},
    {"code": "S60.2", "description": "Contusion of other parts of wrist and hand"},
    {"code": "M75.4", "description": "Impingement syndrome of shoulder"},
    {"code": "M72.2", "description": "Plantar fascial fibromatosis"},
]
_NEW_CONCEPTS = [
    ("ORTHO-TIBPLAT-FX", "Fracture of tibial plateau", "disorder", "S82.1"),
    ("ORTHO-CALC-FX", "Fracture of calcaneus", "disorder", "S92.0"),
    ("ORTHO-ACETAB-FX", "Fracture of acetabulum", "disorder", "S32.4"),
    ("ORTHO-MENISCUS", "Tear of medial meniscus", "disorder", "S83.2"),
    ("ORTHO-IMPINGE", "Subacromial impingement", "disorder", "M75.4"),
    ("ORTHO-PLANTAR", "Plantar fasciitis", "disorder", "M72.2"),
    ("ORTHO-HAND-CONT", "Contusion of hand", "disorder", "S60.2"),
]
for _cid, _term, _tag, _target in _NEW_CONCEPTS:
    IMAGING_RELEASE["concepts"].append(
        {"concept_id": _cid, "term": _term, "semantic_tag": _tag}
    )
    IMAGING_RELEASE["rules"].append(
        {
            "concept": _cid,
            "group": 1,
            "priority": 1,
            "rule": "TRUE",
            "advice": f"ALWAYS {_target}",
            "target": _target,
        }
    )
IMAGING_RELEASE["concepts"] += [
    {
        "concept_id": "ORTHO-ANKLE-FX",
        "term": "Fracture of ankle",
        "semantic_tag": "disorder",
    },
    {
        "concept_id": "ORTHO-BIMALL",
        "term": "Both malleoli fractured",
        "semantic_tag": "qualifier value",
    },
]
IMAGING_RELEASE["rules"] += [
    {
        "concept": "ORTHO-ANKLE-FX",
        "group": 1,
        "priority": 1,
        "rule": "IFA ORTHO-BIMALL | Both malleoli fractured",
        "advice": "IF BOTH MALLEOLI FRACTURED CHOOSE S82.8",
        "target": "S82.8",
    },
    {
        "concept": "ORTHO-ANKLE-FX",
        "group": 1,
        "priority": 2,
        "rule": "OTHERWISE TRUE",
        "advice": "ALWAYS S82.6",
        "target": "S82.6",
    },
]


@dataclass
class Series:
    """One image series: source files, how they were acquired, pixel size."""

    files: list[str]
    description: str
    spacing: float | None = None  # mm per pixel
    gap: float = 3.0  # mm between slices
    derived: bool = False  # 3D renderings and other derived images


@dataclass
class Mark:
    """A measurement or marker saved on the study (pixel coordinates)."""

    type: str  # length, angle, arrow, ellipse, note
    points: list[list[float]] = field(default_factory=list)
    label: str = ""
    note: str | None = None
    slice: int = 0


@dataclass
class Study:
    key: str  # fixed, so the study UID (and the demo) is the same every run
    modality: str
    body_part: str
    description: str
    series: list[Series]
    fracture: bool  # the ground truth for the AI review decision
    order: str | None = None  # order code; None for a study without an order
    priority: str = "routine"
    technique: str = ""
    findings: str = ""
    impression: str = ""
    sign: bool = True
    review: str = "auto"  # auto (accept if the AI is right), or pending
    marks: list[Mark] = field(default_factory=list)
    key_image: str | None = None  # title of the annotated image for the record


@dataclass
class Case:
    patient: str  # e-mail of the patient account
    doctor: str
    studies: list[Study]
    days_ago: int | None = None  # visit day; None = use the existing order/visit
    encounter_class: str = "outpatient"
    complaint: str = ""
    area: str = ""
    diagnosis: str = ""
    icd10: str = ""
    concept: str = ""
    context: list[str] = field(default_factory=list)
    examination: str = ""
    plan: str = ""


def _commons(*names: str) -> list[str]:
    return [str(COMMONS / n) for n in names]


def _fracatlas(name: str) -> list[str]:
    return [str(FRACATLAS / name)]


CASES: list[Case] = [
    # ---- Patients from demo-data whose MR order was waiting for images ----
    Case(
        patient="ibrahim.nasser@hcis.test",
        doctor=DR_HASSAN,
        studies=[
            Study(
                key="ibrahim-lumbar-mr",
                modality="MR",
                body_part="LSPINE",
                description="MR Lumbar spine without contrast",
                series=[
                    Series(
                        _commons(*[f"lumbar_mr_{k:02d}.jpg" for k in range(3, 11)]),
                        "Sag T2 TSE FS",
                        spacing=0.375,
                        gap=4.0,
                    )
                ],
                fracture=False,
                order="24990-4",
                technique="Sagittal T2 TSE with fat suppression, 4 mm, 1.5 T.",
                findings=(
                    "Loss of T2 signal in the L4-L5 and L5-S1 discs (disc "
                    "desiccation). Posterior disc protrusion at L4-L5 indents the "
                    "thecal sac. Vertebral body heights are preserved; no "
                    "fracture and no marrow oedema. The conus ends normally."
                ),
                impression=(
                    "Degenerative disc disease at L4-L5 and L5-S1 with a "
                    "posterior L4-L5 disc protrusion. No fracture."
                ),
                marks=[
                    Mark(
                        "arrow",
                        [[470, 560], [368, 602]],
                        "L4-L5 protrusion",
                        slice=3,
                    ),
                    Mark(
                        "length",
                        [[366, 616], [416, 616]],
                        "Canal AP",
                        "Spinal canal narrowed at L4-L5.",
                        slice=3,
                    ),
                ],
                key_image="L4-L5 disc protrusion, sagittal T2",
            )
        ],
    ),
    Case(
        patient="sherif.mostafa@hcis.test",
        doctor=DR_MARIAM,
        studies=[
            Study(
                key="sherif-lumbar-mr",
                modality="MR",
                body_part="LSPINE",
                description="MR Lumbar spine without contrast",
                series=[Series(_commons("l4l5_disc_mr.png"), "Sag T2", 0.47)],
                fracture=False,
                order="24990-4",
                technique="Sagittal T2-weighted images, 1.5 T.",
                findings=(
                    "Left-sided disc extrusion at L4-L5, about 15 mm "
                    "craniocaudal, filling the left lateral recess and "
                    "compressing the traversing left L5 nerve root. Mild "
                    "desiccation of the other lumbar discs. No fracture."
                ),
                impression=(
                    "L4-L5 disc extrusion compressing the left L5 root, in "
                    "keeping with the left sciatica."
                ),
                sign=False,
                review="pending",
                marks=[
                    Mark("arrow", [[300, 262], [212, 318]], "Extruded disc"),
                    Mark("length", [[200, 305], [212, 337]], "Extrusion"),
                ],
            )
        ],
    ),
    Case(
        patient="dina.samy@hcis.test",
        doctor=DR_SALEH,
        studies=[
            Study(
                key="dina-knee-mr",
                modality="MR",
                body_part="KNEE",
                description="MR Knee without contrast",
                series=[Series(_commons("meniscus_mr.jpg"), "Cor PD", 0.5)],
                fracture=False,
                order="24942-5",
                technique="Coronal proton-density images of the right knee.",
                findings=(
                    "Linear intermediate signal in the body and posterior horn "
                    "of the medial meniscus reaching the inferior articular "
                    "surface, in keeping with a tear (arrow). The ACL fibres are "
                    "wavy with raised signal: partial ACL tear. Moderate joint "
                    "effusion. No bone bruise or fracture."
                ),
                impression="Medial meniscal tear with a partial ACL tear.",
                marks=[Mark("arrow", [[222, 152], [250, 176]], "Meniscal tear")],
            )
        ],
    ),
    Case(
        patient="aya.magdy@hcis.test",
        doctor=DR_HASSAN,
        studies=[
            Study(
                key="aya-knee-mr",
                modality="MR",
                body_part="KNEE",
                description="MR Knee without contrast",
                series=[Series(_commons("acl_pcl_mr.jpg"), "Sag T1", 0.27)],
                fracture=False,
                order="24942-5",
                technique="Sagittal T1-weighted images of the left knee.",
                findings=(
                    "Both cruciate ligaments are continuous with normal low "
                    "signal (arrows). Menisci intact. No bone bruise or "
                    "fracture. Small joint effusion."
                ),
                impression=(
                    "No ACL tear. The giving way is likely from quadriceps "
                    "weakness; physiotherapy advised."
                ),
                marks=[
                    Mark(
                        "note",
                        note="Cruciates intact: discussed with the patient.",
                    )
                ],
            )
        ],
    ),
    # ---- Seeded patients (patient2 / patient3 log-ins) ----
    Case(
        patient="patient2@hcis.test",
        doctor=DR_HASSAN,
        days_ago=86,
        encounter_class="emergency",
        complaint="Fell off a motorbike; right knee swollen, cannot bear weight",
        area="Knee",
        diagnosis="Lateral tibial plateau fracture (Schatzker II), right",
        icd10="S82.1",
        concept="ORTHO-TIBPLAT-FX",
        examination="Tense effusion, tenderness over the lateral joint line.",
        plan="Knee immobiliser, non weight bearing, CT for surgical planning.",
        studies=[
            Study(
                key="karim-knee-xr",
                modality="DX",
                body_part="KNEE",
                description="XR Knee 3 views",
                series=[Series(_commons("tibplat_xr.jpg"), "AP knee", 0.25)],
                fracture=True,
                order="36554-4",
                priority="stat",
                technique="AP view of the right knee.",
                findings=(
                    "Depressed fracture of the lateral tibial plateau with an "
                    "articular step of about 6 mm. Medial compartment "
                    "preserved. No patellar fracture."
                ),
                impression=(
                    "Lateral tibial plateau fracture. CT advised for surgical "
                    "planning."
                ),
                marks=[
                    Mark(
                        "arrow",
                        [[330, 1240], [548, 1350]],
                        "Depressed lateral plateau",
                    ),
                    Mark("length", [[560, 1334], [560, 1359]], "Articular step"),
                ],
                key_image="Lateral tibial plateau depression (AP knee)",
            ),
            Study(
                key="karim-knee-ct",
                modality="CT",
                body_part="KNEE",
                description="CT Knee without contrast",
                series=[Series(_commons("tibplat_ct_3.jpg"), "Axial bone", 0.35)],
                fracture=True,
                order="24816-1",
                priority="urgent",
                technique="Axial CT of the right knee, bone window.",
                findings=(
                    "Split-depression fracture of the lateral tibial plateau "
                    "(arrowheads) with comminution, extending to the "
                    "intercondylar eminence. Lipohaemarthrosis."
                ),
                impression=(
                    "Schatzker II lateral tibial plateau fracture, suitable for "
                    "open reduction and internal fixation."
                ),
                marks=[
                    Mark("note", note="Booked for ORIF with Dr. Hassan."),
                ],
            ),
            Study(
                key="karim-knee-ct3d",
                modality="CT",
                body_part="KNEE",
                description="CT Knee 3D volume rendering",
                series=[
                    Series(
                        _commons("tibplat_ct_1.jpg", "tibplat_ct_2.jpg"),
                        "3D VR",
                        derived=True,
                    )
                ],
                fracture=True,
                review="pending",
            ),
        ],
    ),
    Case(
        patient="patient3@hcis.test",
        doctor=DR_MARIAM,
        days_ago=212,
        complaint="Pain when lifting the right arm above the head for 3 months",
        area="Shoulder",
        diagnosis="Subacromial impingement with a partial supraspinatus tear",
        icd10="M75.4",
        concept="ORTHO-IMPINGE",
        examination="Painful arc 70-120 degrees, positive Neer and Hawkins tests.",
        plan="Physiotherapy for 8 weeks, NSAIDs, review with MR result.",
        studies=[
            Study(
                key="salma-shoulder-mr-1",
                modality="MR",
                body_part="SHOULDER",
                description="MR Shoulder without contrast",
                series=[Series(_commons("impingement_mr.jpg"), "Cor PD FS", 0.29)],
                fracture=False,
                order="IMG-MR-SHOULDER",
                technique="Coronal oblique fat-suppressed proton-density images.",
                findings=(
                    "Narrowed subacromial space with acromioclavicular joint "
                    "arthrosis. Partial-thickness articular-side tear of the "
                    "supraspinatus tendon without retraction; no fatty atrophy "
                    "of the muscle. Small amount of subacromial bursal fluid."
                ),
                impression=(
                    "Subacromial impingement with a partial-thickness "
                    "supraspinatus tear."
                ),
            )
        ],
    ),
    Case(
        patient="patient3@hcis.test",
        doctor=DR_MARIAM,
        days_ago=50,
        complaint="Sudden loss of shoulder lifting after carrying a heavy suitcase",
        area="Shoulder",
        diagnosis="Full-thickness supraspinatus tear (2.4 cm), right",
        icd10="M75.1",
        concept="ORTHO-RCUFF",
        examination="Positive drop-arm test, weak abduction (3/5).",
        plan="Refer for arthroscopic rotator cuff repair.",
        studies=[
            Study(
                key="salma-shoulder-mr-2",
                modality="MR",
                body_part="SHOULDER",
                description="MR Shoulder without contrast",
                series=[
                    Series(_commons("supraspinatus_tear_mr.jpg"), "Sag T2 FS", 0.254)
                ],
                fracture=False,
                order="IMG-MR-SHOULDER",
                priority="urgent",
                technique="MR arthrogram, sagittal T2 fat-suppressed images.",
                findings=(
                    "Full-thickness tear of the supraspinatus tendon with a "
                    "2.4 cm defect filled with contrast. Compared with the MR of "
                    "May 2026, the partial tear has become a complete tear. No "
                    "fracture."
                ),
                impression=(
                    "Full-thickness supraspinatus tear, progressed since May "
                    "2026. Surgical repair advised."
                ),
                sign=False,
                marks=[
                    Mark("length", [[330, 175], [425, 175]], "Tendon defect"),
                ],
                key_image="Supraspinatus tendon defect, 2.4 cm",
            )
        ],
    ),
    # ---- New patients ----
    Case(
        patient="hany.abdelaziz@hcis.test",
        doctor=DR_SALEH,
        days_ago=134,
        encounter_class="emergency",
        complaint="Fell about 3 m from a ladder onto both heels; right heel swollen",
        area="Foot",
        diagnosis="Intra-articular fracture of the right calcaneus",
        icd10="S92.0",
        concept="ORTHO-CALC-FX",
        examination="Heel widened and bruised; lumbar spine not tender.",
        plan="Elevation, backslab, CT; refer to the foot and ankle surgeon.",
        studies=[
            Study(
                key="hany-foot-ct",
                modality="CT",
                body_part="FOOT",
                description="CT Ankle and foot without contrast",
                series=[
                    Series(
                        _commons("calc_ct_1.jpg", "calc_ct_2.jpg", "calc_ct_3.jpg"),
                        "Axial bone",
                        0.49,
                    )
                ],
                fracture=True,
                order="IMG-CT-FOOT",
                priority="stat",
                technique="Axial CT of the right hindfoot, 3 mm, bone window.",
                findings=(
                    "Comminuted intra-articular fracture of the calcaneus "
                    "involving the posterior subtalar and calcaneocuboid "
                    "joints. Talus, navicular, cuboid and cuneiforms intact. "
                    "Distal fibula intact."
                ),
                impression="Comminuted intra-articular calcaneal fracture.",
                marks=[
                    Mark("ellipse", [[212, 350], [290, 445]], "Calcaneus"),
                    Mark("arrow", [[330, 445], [256, 405]], "Fracture line"),
                ],
                key_image="Calcaneal fracture, axial CT",
            )
        ],
    ),
    Case(
        patient="walid.sabry@hcis.test",
        doctor=DR_HASSAN,
        days_ago=150,
        encounter_class="emergency",
        complaint="Car accident (driver); left hip pain, cannot walk",
        area="Hip",
        diagnosis="Both-column fracture of the left acetabulum",
        icd10="S32.4",
        concept="ORTHO-ACETAB-FX",
        examination="Left leg held in slight flexion; distal pulses present.",
        plan="Skeletal traction, CT pelvis, plan open reduction and fixation.",
        studies=[
            Study(
                key="walid-pelvis-ct",
                modality="CT",
                body_part="PELVIS",
                description="CT Pelvis without contrast",
                series=[Series(_commons("acetab_ct.png"), "Axial bone", 0.47)],
                fracture=True,
                order="IMG-CT-PELVIS",
                priority="stat",
                technique="Axial CT of the pelvis, bone window.",
                findings=(
                    "Comminuted fracture of the left acetabulum involving the "
                    "anterior and posterior columns, with displaced fragments "
                    "in the joint. The femoral head remains congruent. Right "
                    "hip and sacrum normal."
                ),
                impression="Both-column fracture of the left acetabulum.",
                marks=[
                    Mark("arrow", [[450, 455], [535, 345]], "Acetabular fracture"),
                    Mark("ellipse", [[500, 300], [625, 385]], "Comminuted fragments"),
                ],
            )
        ],
    ),
    Case(
        patient="mariam.fouad@hcis.test",
        doctor=DR_MARIAM,
        days_ago=75,
        complaint="Twisted the left ankle playing basketball",
        area="Ankle",
        diagnosis="Fracture of the left lateral malleolus (Weber B)",
        icd10="S82.6",
        concept="ORTHO-ANKLE-FX",
        examination="Swelling and tenderness over the lateral malleolus.",
        plan="Below-knee cast for 6 weeks, repeat X-ray in 2 weeks.",
        studies=[
            Study(
                key="mariam-ankle-xr",
                modality="DX",
                body_part="ANKLE",
                description="XR Ankle 3 views",
                series=[Series(_fracatlas("IMG0003519_std.dcm"), "AP ankle")],
                fracture=True,
                order="IMG-XR-ANKLE",
                priority="urgent",
                technique="AP and lateral views of the left ankle.",
                findings=(
                    "Fracture of the distal fibula at the level of the "
                    "syndesmosis with mild displacement. The mortise is "
                    "congruent and the medial clear space is normal."
                ),
                impression="Weber B fracture of the lateral malleolus.",
                marks=[Mark("note", note="Cast applied; X-ray again in 2 weeks.")],
            )
        ],
    ),
    Case(
        patient="nadia.kamel@hcis.test",
        doctor=DR_SALEH,
        days_ago=34,
        encounter_class="emergency",
        complaint="Slipped on wet stairs; right ankle painful and deformed",
        area="Ankle",
        diagnosis="Bimalleolar fracture of the right ankle",
        icd10="S82.8",
        concept="ORTHO-ANKLE-FX",
        context=["ORTHO-BIMALL"],
        examination="Deformed ankle, skin intact, foot pulses present.",
        plan="Reduce and splint; DEXA scan for osteoporosis.",
        studies=[
            Study(
                key="nadia-ankle-xr",
                modality="DX",
                body_part="ANKLE",
                description="XR Ankle 3 views",
                series=[Series(_fracatlas("IMG0003625_std.dcm"), "Lat ankle")],
                fracture=True,
                order="IMG-XR-ANKLE",
                priority="stat",
                technique="Lateral view of the right ankle.",
                findings=(
                    "Fractures of the medial and lateral malleoli with a "
                    "tendency to posterior subluxation. Diffuse osteopenia."
                ),
                impression="Bimalleolar ankle fracture in osteopenic bone.",
                sign=False,
                review="pending",
            )
        ],
    ),
    Case(
        patient="laila.hassan@hcis.test",
        doctor=DR_HASSAN,
        days_ago=93,
        complaint="Heel pain with the first steps in the morning for 4 months",
        area="Foot",
        diagnosis="Plantar fasciitis, left",
        icd10="M72.2",
        concept="ORTHO-PLANTAR",
        examination="Tender over the medial calcaneal tubercle.",
        plan="Calf and plantar fascia stretching, heel cups, review in 6 weeks.",
        studies=[
            Study(
                key="laila-foot-xr",
                modality="DX",
                body_part="FOOT",
                description="XR Foot 3 views",
                series=[Series(_fracatlas("IMG0002819_std.dcm"), "AP foot")],
                fracture=False,
                order="IMG-XR-FOOT",
                technique="AP view of the left foot.",
                findings=(
                    "Normal alignment. No fracture, joint spaces preserved, no "
                    "erosion."
                ),
                impression=(
                    "Normal foot radiograph; supports the clinical diagnosis of "
                    "plantar fasciitis."
                ),
            )
        ],
    ),
    Case(
        patient="omar.gamal@hcis.test",
        doctor=DR_MARIAM,
        days_ago=15,
        complaint="Punched a wall; pain over the right hand knuckles",
        area="Hand",
        diagnosis="Contusion of the right hand, no fracture",
        icd10="S60.2",
        concept="ORTHO-HAND-CONT",
        examination="Swelling over the 4th and 5th knuckles, full finger movement.",
        plan="Ice, buddy strapping, paracetamol.",
        studies=[
            Study(
                key="omar-hand-xr",
                modality="DX",
                body_part="HAND",
                description="XR Hand 3 views",
                series=[Series(_fracatlas("IMG0003597_std.dcm"), "PA hand")],
                fracture=False,
                order="IMG-XR-HAND",
                priority="urgent",
                technique="PA view of the right hand.",
                findings=(
                    "No fracture of the metacarpals or phalanges. Soft-tissue "
                    "swelling over the 4th and 5th MCP joints."
                ),
                impression="No fracture; soft-tissue contusion.",
                sign=False,
                review="pending",
            )
        ],
    ),
]


# ---------------------------------------------------------------- DICOM ----


def _gray(path: str) -> np.ndarray:
    """8-bit grey pixels of a JPEG/PNG, or of a FracAtlas DICOM."""
    if path.endswith(".dcm"):
        import pydicom

        ds = pydicom.dcmread(path)
        pixels = ds.pixel_array.astype(np.float64)
        low, high = float(pixels.min()), float(pixels.max())
        pixels = (pixels - low) / max(1.0, high - low) * 255
        if str(ds.PhotometricInterpretation).upper() == "MONOCHROME1":
            pixels = 255 - pixels
        return pixels.astype(np.uint8)
    with Image.open(path) as im:
        return np.asarray(im.convert("L"))


def _uid(*parts: str) -> Any:
    """A DICOM UID that is the same on every run for the same parts."""
    from pydicom.uid import generate_uid

    return generate_uid(entropy_srcs=["hcis-demo-imaging", *parts])


def build_study(
    study: Study,
    *,
    patient_name: str,
    patient_id: str,
    birth: str,
    sex: str,
    study_day: date,
    accession: str | None,
) -> list[tuple[str, bytes]]:
    """Encode the study's images as DICOM files (one instance per image)."""
    from pydicom.dataset import FileDataset, FileMetaDataset
    from pydicom.uid import (
        CTImageStorage,
        DigitalXRayImageStorageForPresentation,
        ExplicitVRLittleEndian,
        MRImageStorage,
    )

    sop_class = {
        "CT": CTImageStorage,
        "MR": MRImageStorage,
    }.get(study.modality, DigitalXRayImageStorageForPresentation)
    day = study_day.strftime("%Y%m%d")
    study_uid = _uid(study.key)
    files: list[tuple[str, bytes]] = []
    for number, series in enumerate(study.series, start=1):
        series_uid = _uid(study.key, "series", str(number))
        frame_uid = _uid(study.key, "frame", str(number))
        for index, path in enumerate(series.files):
            gray = _gray(path).astype(np.int32)
            meta = FileMetaDataset()
            meta.MediaStorageSOPClassUID = sop_class
            meta.MediaStorageSOPInstanceUID = _uid(study.key, str(number), str(index))
            meta.TransferSyntaxUID = ExplicitVRLittleEndian
            ds = FileDataset("", {}, file_meta=meta, preamble=b"\0" * 128)
            ds.SOPClassUID = sop_class
            ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
            ds.StudyInstanceUID = study_uid
            ds.SeriesInstanceUID = series_uid
            ds.FrameOfReferenceUID = frame_uid
            ds.AccessionNumber = accession or ""
            ds.PatientName = patient_name.replace(" ", "^")
            ds.PatientID = patient_id
            ds.PatientBirthDate = birth.replace("-", "")
            ds.PatientSex = sex
            ds.StudyDate = ds.SeriesDate = ds.ContentDate = day
            ds.StudyTime = ds.SeriesTime = "103000"
            ds.StudyID = study.key[:16]
            ds.StudyDescription = study.description
            ds.SeriesDescription = series.description
            ds.InstitutionName = "HCIS Orthopedic and Rehabilitation Centre"
            ds.Manufacturer = "Demo (real images from Wikimedia Commons/FracAtlas)"
            ds.Modality = study.modality
            ds.BodyPartExamined = study.body_part
            ds.ImageType = (
                ["DERIVED", "SECONDARY", "VOLUME"]
                if series.derived
                else ["ORIGINAL", "PRIMARY"]
            )
            ds.SeriesNumber = number
            ds.InstanceNumber = index + 1
            ds.ImagePositionPatient = [0.0, 0.0, index * series.gap]
            ds.ImageOrientationPatient = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0]
            if series.spacing:
                ds.PixelSpacing = [series.spacing, series.spacing]
            if len(series.files) > 1:
                ds.SliceThickness = series.gap
                ds.SpacingBetweenSlices = series.gap
            ds.SamplesPerPixel = 1
            ds.PhotometricInterpretation = "MONOCHROME2"
            ds.Rows, ds.Columns = gray.shape
            ds.BitsAllocated = 16
            if study.modality == "CT":
                # Grey 0..255 mapped onto about -1000..1040 HU.
                stored = gray * 8 - 1000
                ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 15, 1
                ds.RescaleIntercept, ds.RescaleSlope = 0, 1
                ds.RescaleType = "HU"
                ds.WindowCenter, ds.WindowWidth = 20, 2040
                ds.PixelData = stored.astype(np.int16).tobytes()
            else:
                scale = 4 if study.modality == "MR" else 16
                stored = gray * scale
                ds.BitsStored = 12 if scale == 16 else 10
                ds.HighBit = ds.BitsStored - 1
                ds.PixelRepresentation = 0
                ds.WindowCenter = 128 * scale
                ds.WindowWidth = 256 * scale
                if study.modality == "DX":
                    ds.PresentationIntentType = "FOR PRESENTATION"
                ds.PixelData = stored.astype(np.uint16).tobytes()
            buffer = io.BytesIO()
            ds.save_as(buffer, enforce_file_format=True)
            files.append((f"{study.key}-{number}-{index + 1}.dcm", buffer.getvalue()))
    return files


def _mark_value(mark: Mark, spacing: float | None) -> tuple[float | None, str]:
    if mark.type == "length" and len(mark.points) == 2:
        (x1, y1), (x2, y2) = mark.points
        pixels = math.hypot(x2 - x1, y2 - y1)
        return (round(pixels * spacing, 1), "mm") if spacing else (pixels, "px")
    return None, ""


def key_image_png(study: Study) -> bytes:
    """The first image of the study with its measurements drawn on it."""
    series = study.series[0]
    slice_index = next((m.slice for m in study.marks if m.points), 0)
    gray = _gray(series.files[min(slice_index, len(series.files) - 1)])
    image = Image.fromarray(gray).convert("RGB")
    draw = ImageDraw.Draw(image)
    width = max(2, image.width // 250)
    colour = (250, 204, 21)
    for mark in study.marks:
        if not mark.points:
            continue
        pts = [tuple(p) for p in mark.points]
        if mark.type == "ellipse":
            draw.ellipse([pts[0], pts[1]], outline=colour, width=width)
        else:
            draw.line(pts, fill=colour, width=width)
        if mark.type == "arrow":
            (x1, y1), (x2, y2) = pts
            angle = math.atan2(y2 - y1, x2 - x1)
            size = 8 * width
            for turn in (2.6, -2.6):
                draw.line(
                    [
                        (x2, y2),
                        (
                            x2 + size * math.cos(angle + turn),
                            y2 + size * math.sin(angle + turn),
                        ),
                    ],
                    fill=colour,
                    width=width,
                )
        value, unit = _mark_value(mark, series.spacing)
        label = mark.label + (f" {value:g} {unit}" if value is not None else "")
        draw.text((pts[0][0] + 6, pts[0][1] - 14), label, fill=colour)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


# ----------------------------------------------------------------- steps ----


def _patient(email: str) -> dict[str, Any] | None:
    with db().connect() as connection:
        row = (
            connection.execute(
                text(
                    "SELECT p.patient_id, p.full_name, p.birth_date, p.gender, p.mrn "
                    'FROM patient p JOIN "user" u USING (user_id) WHERE u.email = :e'
                ),
                {"e": email},
            )
            .mappings()
            .first()
        )
    return dict(row) if row else None


def _scan_exists(study: Study) -> bool:
    with db().connect() as connection:
        return (
            connection.execute(
                text("SELECT 1 FROM scan WHERE study_uid = :u"),
                {"u": _uid(study.key)},
            ).first()
            is not None
        )


def _register_patients(api: Api) -> None:
    for n, (name, birth, gender) in enumerate(NEW_PATIENTS):
        email = name.lower().replace(" ", ".") + "@hcis.test"
        if _patient(email):
            continue
        api.call(
            "POST",
            "/auth/register",
            json={
                "full_name": name,
                "email": email,
                "password": PASSWORD,
                "birth_date": birth,
                "gender": gender,
                "phone": f"0112233{4400 + n}",
            },
        )
        with db().begin() as connection:  # demo accounts skip the e-mail step
            connection.execute(
                text(
                    'UPDATE "user" SET email_verified_at = now() '
                    "WHERE email = :e AND email_verified_at IS NULL"
                ),
                {"e": email},
            )
        api.call(
            "PUT",
            "/profile",
            email,
            json={"address": f"{20 + n} El Nasr Road, Nasr City, Cairo"},
        )


def _release(api: Api) -> None:
    releases = api.call("GET", "/terminology/releases", ADMIN)
    rows = releases if isinstance(releases, list) else releases.get("items", [])
    if any(r.get("version") == IMAGING_RELEASE["version"] for r in rows):
        return
    release = api.call("POST", "/terminology/releases", ADMIN, json=IMAGING_RELEASE)
    api.call("POST", f"/terminology/releases/{release['release_id']}/activate", ADMIN)


def _open_visit(api: Api, case: Case, pid: int) -> tuple[int, int]:
    """Encounter, problem, SOAP note, coded diagnosis and the medical record."""
    visit_day = date.today() - timedelta(days=case.days_ago or 0)
    encounter = api.call(
        "POST",
        f"/patients/{pid}/encounters",
        case.doctor,
        json={"encounter_class": case.encounter_class, "reason": case.complaint},
    )
    eid = encounter["encounter_id"]
    api.call(
        "POST",
        f"/patients/{pid}/problems",
        case.doctor,
        json={
            "description": case.diagnosis,
            "icd10_code": case.icd10,
            "onset_date": visit_day.isoformat(),
        },
    )
    api.call(
        "POST",
        f"/patients/{pid}/notes",
        case.doctor,
        json={
            "encounter_id": eid,
            "subjective": case.complaint,
            "objective": case.examination,
            "assessment": case.diagnosis,
            "plan": case.plan,
        },
    )
    diagnosis = api.call(
        "POST",
        f"/patients/{pid}/diagnoses",
        case.doctor,
        json={"concept_id": case.concept, "context": case.context, "encounter_id": eid},
    )
    selections = [
        {"group": g["group"], "code": g["target"]}
        for g in diagnosis.get("suggestions", [])
        if g.get("target")
    ]
    if selections:
        api.call(
            "PUT",
            f"/diagnoses/{diagnosis['diagnosis_id']}/codes",
            case.doctor,
            json={"selections": selections, "confirm": True},
        )
    record = api.call(
        "POST",
        "/records",
        case.doctor,
        json={
            "patient_id": pid,
            "visit_date": visit_day.isoformat(),
            "chief_complaint": case.complaint,
            "affected_area": case.area,
            "diagnosis": case.diagnosis,
            "icd10_code": case.icd10,
            "notes": case.plan,
        },
    )
    return eid, record["record_id"]


def _existing_order(pid: int, code: str) -> dict[str, Any] | None:
    with db().connect() as connection:
        row = (
            connection.execute(
                text(
                    "SELECT o.order_id, o.status, o.accession_number, o.ordered_at, "
                    "o.modality FROM clinical_order o WHERE o.patient_id = :p "
                    "AND o.code = :c AND o.scan_id IS NULL AND o.status <> "
                    "'cancelled' ORDER BY o.order_id DESC LIMIT 1"
                ),
                {"p": pid, "c": code},
            )
            .mappings()
            .first()
        )
    return dict(row) if row else None


def _latest_record(pid: int) -> int | None:
    with db().connect() as connection:
        return connection.execute(
            text(
                "SELECT record_id FROM medical_record WHERE patient_id = :p "
                "ORDER BY visit_date DESC, record_id DESC LIMIT 1"
            ),
            {"p": pid},
        ).scalar()


def _walk_order(
    api: Api, order: dict[str, Any], doctor: str, radiologist_id: int, when: datetime
) -> None:
    """Move an order to in_progress the way the RIS desk does."""
    status = order["status"]
    if status == "requested":
        api.call(
            "POST",
            f"/orders/{order['order_id']}/status",
            doctor,
            json={
                "status": "scheduled",
                "scheduled_at": when.isoformat(),
                "device": DEVICES.get(str(order.get("modality")), "DX-ROOM-1"),
                "radiologist_id": radiologist_id,
            },
        )
        status = "scheduled"
    for step in ("arrived", "in_progress"):
        order_steps = ["scheduled", "arrived", "in_progress"]
        if status in order_steps and order_steps.index(status) < order_steps.index(
            step
        ):
            api.call(
                "POST",
                f"/orders/{order['order_id']}/status",
                RADIOLOGIST,
                json={"status": step},
            )
            status = step


def _date_case(
    pid: int,
    since: datetime,
    days_ago: int | None,
    encounter_id: int | None,
    scans: list[tuple[int, int | None]],
) -> None:
    """Put the story in the past: visit on the day, study the next day."""
    with db().begin() as connection:
        if days_ago:
            backdate(connection, pid, days_ago, since)
            if encounter_id:
                for table, column in (
                    ("encounter", "started_at"),
                    ("encounter", "ended_at"),
                    ("encounter_event", "occurred_at"),
                ):
                    connection.execute(
                        text(
                            f"UPDATE {table} SET {column} = {column} - "
                            "make_interval(days => :d) WHERE encounter_id = :e "
                            f"AND {column} >= :s"
                        ),
                        {"d": days_ago, "e": encounter_id, "s": since},
                    )
        for scan_id, order_id in scans:
            if order_id is not None:
                if not days_ago:  # an older order: date the new steps from it
                    for status, hours in STEP_HOURS.items():
                        connection.execute(
                            text(
                                "UPDATE order_status_event e SET changed_at = "
                                "o.ordered_at + make_interval(mins => :m) FROM "
                                "clinical_order o WHERE e.order_id = o.order_id "
                                "AND o.order_id = :o AND e.to_status = :t AND "
                                "e.changed_at >= :s"
                            ),
                            {
                                "o": order_id,
                                "t": status,
                                "m": int(hours * 60),
                                "s": since,
                            },
                        )
                    connection.execute(
                        text(
                            "UPDATE radiology_report r SET created_at = "
                            "o.ordered_at + interval '25 hours', updated_at = "
                            "o.ordered_at + interval '30 hours', signed_at = CASE "
                            "WHEN r.signed_at IS NULL THEN NULL ELSE o.ordered_at + "
                            "interval '30 hours' END FROM clinical_order o WHERE "
                            "r.order_id = o.order_id AND o.order_id = :o"
                        ),
                        {"o": order_id},
                    )
                connection.execute(
                    text(
                        "UPDATE clinical_order SET scheduled_at = ordered_at + "
                        "interval '23 hours' WHERE order_id = :o"
                    ),
                    {"o": order_id},
                )
                base = connection.execute(
                    text(
                        "SELECT ordered_at + interval '24 hours 36 minutes' "
                        "FROM clinical_order WHERE order_id = :o"
                    ),
                    {"o": order_id},
                ).scalar()
            else:
                base = connection.execute(
                    text(
                        "SELECT max(o.ordered_at) + interval '25 hours' FROM "
                        "clinical_order o WHERE o.patient_id = :p AND "
                        "o.category = 'imaging'"
                    ),
                    {"p": pid},
                ).scalar()
            if base is None:
                continue
            connection.execute(
                text(
                    "UPDATE scan SET uploaded_at = :t, study_date = "
                    "(:t AT TIME ZONE 'Africa/Cairo')::date WHERE scan_id = :s"
                ),
                {"t": base, "s": scan_id},
            )
            for table, minutes in (
                ("cdss_result", 20),
                ("annotation", 90),
                ("key_image", 95),
            ):
                connection.execute(
                    text(
                        f"UPDATE {table} SET created_at = :t + make_interval("
                        "mins => :m) WHERE scan_id = :s"
                    ),
                    {"t": base, "m": minutes, "s": scan_id},
                )


def _run_case(api: Api, case: Case, radiologist_id: int, report: dict[str, Any]) -> int:
    person = _patient(case.patient)
    if person is None:
        return 0
    todo = [s for s in case.studies if not _scan_exists(s)]
    if not todo:
        return 0
    pid = person["patient_id"]
    since = datetime.now(CLINIC_TZ) - timedelta(seconds=1)
    encounter_id: int | None = None
    record_id: int | None
    if case.days_ago:
        encounter_id, record_id = _open_visit(api, case, pid)
        visit_day = date.today() - timedelta(days=case.days_ago)
    else:
        record_id = _latest_record(pid)
        visit_day = None
    done: list[tuple[int, int | None]] = []
    for study in todo:
        order: dict[str, Any] | None = None
        if study.order:
            order = None if case.days_ago else _existing_order(pid, study.order)
            if order is None:
                order = api.call(
                    "POST",
                    f"/patients/{pid}/orders",
                    case.doctor,
                    json={
                        "code": study.order,
                        "priority": study.priority,
                        "encounter_id": encounter_id,
                        "indication": case.complaint or study.description,
                    },
                )
            when = datetime.now(CLINIC_TZ) + timedelta(hours=2)
            _walk_order(api, order, case.doctor, radiologist_id, when)
        if visit_day is not None:
            study_day = visit_day + timedelta(days=1)
        elif order is not None and order.get("ordered_at"):
            ordered = order["ordered_at"]
            if isinstance(ordered, str):
                ordered = datetime.fromisoformat(ordered)
            study_day = (ordered.astimezone(CLINIC_TZ) + timedelta(days=1)).date()
        else:
            study_day = date.today()
        files = build_study(
            study,
            patient_name=person["full_name"],
            patient_id=person["mrn"] or f"DEMO{pid:05d}",
            birth=str(person["birth_date"]),
            sex={"male": "M", "female": "F"}.get(person["gender"], "O"),
            study_day=study_day,
            accession=(order or {}).get("accession_number"),
        )
        form: dict[str, Any] = {
            "patient_id": str(pid),
            "file": [(io.BytesIO(data), name) for name, data in files],
        }
        if record_id:
            form["record_id"] = str(record_id)
        reply = api.client.post(
            "/api/v1/scans",
            headers=api.who(case.doctor),
            data=form,
            content_type="multipart/form-data",
        )
        api.steps += 1
        if reply.status_code not in (200, 201):
            raise StepFailed(
                f"Upload of {study.key} returned {reply.status_code}: "
                f"{reply.get_data(as_text=True)[:300]} (is Orthanc running?)"
            )
        scan_id = reply.get_json()["scan_id"]
        if order is not None and study.findings:
            api.call(
                "PUT",
                f"/orders/{order['order_id']}/report",
                RADIOLOGIST,
                json={
                    "indication": case.complaint or study.description,
                    "technique": study.technique,
                    "findings": study.findings,
                    "impression": study.impression,
                    "sign": study.sign,
                },
            )
        analysed = api.client.post(
            f"/api/v1/scans/{scan_id}/analyze", headers=api.who(case.doctor)
        )
        api.steps += 1
        if analysed.status_code == 201:
            result = analysed.get_json()
            said_fracture = str(result.get("finding") or "").startswith("Possible")
            report.setdefault("ai", []).append(
                f"{study.key}: {result.get('finding')} "
                f"({float(result.get('confidence') or 0):.0%})"
            )
            if study.review == "auto":
                decision = "accepted" if said_fracture == study.fracture else "rejected"
                api.call(
                    "PATCH",
                    f"/cdss-results/{result['result_id']}/review",
                    case.doctor,
                    json={"review_status": decision},
                )
        else:
            report.setdefault("warnings", []).append(
                f"AI analysis of {study.key} returned {analysed.status_code} "
                "(is the CDSS service on?)"
            )
        series = study.series[0]
        for mark in study.marks:
            value, unit = _mark_value(mark, series.spacing)
            data: dict[str, Any] = {"source": "web"}
            if mark.points:
                data = {
                    "points": mark.points,
                    "plane": "axial",
                    "slice": mark.slice,
                    "value": value,
                    "unit": unit,
                    "label": mark.label,
                    "study_uid": _uid(study.key),
                    "series_uid": _uid(study.key, "series", "1"),
                    "sop_instance_uid": _uid(study.key, "1", str(mark.slice)),
                }
            api.call(
                "POST",
                f"/scans/{scan_id}/annotations",
                case.doctor,
                json={"type": mark.type, "data": data, "note": mark.note},
            )
        if study.key_image:
            png = base64.b64encode(key_image_png(study)).decode()
            api.call(
                "POST",
                f"/scans/{scan_id}/key-images",
                case.doctor,
                json={
                    "image": "data:image/png;base64," + png,
                    "title": study.key_image,
                    "note": study.impression or None,
                },
            )
        done.append((scan_id, order["order_id"] if order else None))
    if encounter_id:
        api.call(
            "POST",
            f"/encounters/{encounter_id}/close",
            case.doctor,
            json={"disposition": "home"},
        )
    _date_case(pid, since, case.days_ago, encounter_id, done)
    return len(done)


def run_imaging(app: Flask) -> dict[str, Any]:
    """Add the imaging stories that are not in the database yet."""
    api = Api(app)
    report: dict[str, Any] = {}
    _release(api)
    _register_patients(api)
    radiologist_id = api.call("GET", "/profile", RADIOLOGIST)["staff"]["staff_id"]
    studies = 0
    for case in CASES:
        studies += _run_case(api, case, radiologist_id, report)
    report.update(imaging_api_calls=api.steps, imaging_studies=studies)
    return report


@click.command("demo-imaging")
@with_appcontext
def demo_imaging() -> None:
    """Add real CT, MR and X-ray studies with AI results (demo mode only)."""
    config = current_app.config
    if not config.get("DEMO_MODE") or config.get("APP_ENV") == "production":
        raise click.ClickException("Demo data needs a non-production DEMO_MODE=1 app.")
    app = current_app._get_current_object()  # type: ignore[attr-defined]
    from app.extensions import limiter

    limiter.enabled = False
    report = run_imaging(app)
    for line in report.pop("ai", []):
        click.echo(f"  AI  {line}")
    click.echo(report)


def install_command(app: Flask) -> None:
    app.cli.add_command(demo_imaging)
