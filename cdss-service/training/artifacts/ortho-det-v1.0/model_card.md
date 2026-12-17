# Model card: ortho-det-v1.0

Date: 2026-12-11. Owner: Mazen Atef (Team 03).

## Summary and intended use

Single-class (fracture) YOLOv8s detector, 11,135,987 parameters (11,125,971 after layer fusion), that localizes possible fractures on plain radiographs. It is decision support for clinicians only. It is not a certified medical device.

It flags regions on radiographs that may show a fracture. A clinician reviews every result (pending, then accepted or rejected). Patients see only accepted results.

## Data

Dataset: FracAtlas, FigShare release ([doi:10.6084/m9.figshare.22363012](https://doi.org/10.6084/m9.figshare.22363012)). License: CC BY 4.0, confirmed on the FigShare page.

Split file: `ml/split/split.csv`, SHA-256 `5b8d1c4aa1dfb180b3802ed113ca4f3ddca0b96ccbefdc1172d37d60e10ebe94`. Fractured images follow the official Fracture Split. Normal images were split 80/12/8 by seed 42, stratified by body region.

| Set | Fractured | Normal | Total |
| --- | --- | --- | --- |
| Train | 574 | 574 | 1,148 |
| Validation | 65 | 343 | 408 |
| Test | 63 | 228 | 291 |
| Train, unused (1:1 cap) | 0 | 2,143 | 2,143 |

This release has 719 fractured images, not the 717 in its README; the official split files list 574 / 82 / 63.

### Data findings and exclusions

| Finding | Images | Action |
| --- | --- | --- |
| JPEG files that fail to decode (all normal) | 59 | Excluded before the split |
| Fractured images also stored in the normal folder (identical bytes) | 2 | Kept the copy matching `dataset.csv` |
| Val/test images that are exact or hash-identical copies of train images | 29 (13 val fractured, 7 val normal, 9 test normal) | Eval copy dropped |
| Hash-identical duplicates inside val | 3 (all fractured) | Higher image ID dropped |
| Same radiograph with conflicting labels (IMG0002952 normal, IMG0004262 fractured) | 2 | Both dropped |
| Same patient, different exposure (visual check) | 8 (all normal) | Moved to train, then capped out |

The 13 val fractures copied in train come from the official split, so the published split leaks between train and validation. Most duplicates and all 59 unreadable files sit in the IMG0004xxx range. Two duplicated fractured pairs carry different box counts, so annotations are not fully consistent.

Deviations: flagged multi-scan negatives were placed in train (D1, D7). Train negatives were capped 1:1 with train fractured images (D8). No patient identifiers exist, so patient-level separation cannot be guaranteed; the perceptual-hash check does not detect different views of the same patient.

## Training and decision threshold

YOLOv8s from COCO weights, 640 px, 50 epochs (early stopping at patience 10 did not trigger), seed 42, deterministic mode, AdamW chosen automatically (lr 0.002). Trained on one NVIDIA L4 in about 9 minutes with Ultralytics 8.4.233 and torch 2.14.1. The best epoch was chosen on validation (val mAP@0.5 0.382), so validation figures are optimistic. Library versions: `requirements.txt`.

Threshold: **0.035**, chosen on validation only. At the 0.90 sensitivity target, validation specificity was 0.461, below 0.50, so the D2 fallback to 0.85 was applied. At 0.035, validation sensitivity is 0.862 and specificity 0.673. An image is positive when its highest box confidence exceeds the threshold.

## Test results (evaluated once)

The model finds about 9 in 10 fractures but flags about 4 in 10 normal images. Test set: 291 images (63 fractured, 228 normal), threshold 0.035.

| Measure | Value | 95% Wilson interval |
| --- | --- | --- |
| Image-level sensitivity | 0.905 (57 of 63) | 0.807 to 0.956 |
| Image-level specificity | 0.588 (134 of 228) | 0.523 to 0.650 |
| Image-level precision (PPV) | 0.377 (57 of 151) | |
| Box precision, IoU 0.5 | 0.122 (41 of 335) | |
| Box recall, IoU 0.5 | 0.594 (41 of 69) | |
| mAP@0.5 (Ultralytics) | 0.375 | |

Confusion matrix: TP 57, FP 94, TN 134, FN 6. Box metrics use up to 300 boxes per image; the D18 display limit does not change the image-level figures.

| Region | Fractured | Normal | Sensitivity | Specificity |
| --- | --- | --- | --- | --- |
| Hand | 33 | 59 | 0.94 | 0.37 |
| Leg | 25 | 126 | 0.84 | 0.65 |
| Hip | 2 | 14 | 1.00 | 0.86 |
| Hand + shoulder + mixed | 2 | 14 | 1.00 | 0.43 |
| Shoulder | 0 | 7 | | 0.86 |
| Leg + hip + mixed | 0 | 7 | | 0.71 |
| With hardware | 4 | 0 | 1.00 | |

DICOM parity on the 12 demo files (5 fractured, 5 normal, 2 MONOCHROME1): passed, with identical pixels, boxes and confidences. Only 8-bit files without a VOI LUT were tested.

## Output rules

- **D18, top 3 boxes.** The 0.035 threshold decides whether an image is positive. Only the 3 highest-confidence boxes above the threshold are returned, drawn and counted, so the finding reads at most "Possible fracture (3 regions)".
- **D19, no percentage on screen.** Box confidences at this threshold are low and uncalibrated (a positive image can top out near 0.04). The screen shows the finding and the boxes, never a percentage. The `confidence` value stays in the API and the database.

## Limitations

- Patient-level separation is not guaranteed: FracAtlas has no patient IDs, so reported metrics may be optimistic.
- High false-positive rate: about 4 in 10 normal images are flagged, and hand radiographs are worst (specificity 0.37). Clinician review of every result is required.
- A negative result does not exclude a fracture: 6 of 63 test fractures were missed.
- The test set is small (63 fractured images), so intervals are wide. The sensitivity target is not claimed to hold on unseen data.
- Validation chose both the best epoch and the threshold, so validation figures are optimistic.
- Per-region results are not interpretable for shoulder (no fractured test images), hip (2), and hardware (4 fractured, no normal).
- Box localization is weak (box precision 0.12, mAP@0.5 0.375): boxes show where to look, not a fracture outline.
- Labels and annotations in the source release are not fully consistent (one conflicting-label pair, duplicated images with different box counts).
- Trained on FracAtlas regions only, on 2D radiographs. Other devices, sites and modalities are not characterized.
- Not a certified medical device.

## Licenses

- Ultralytics YOLO: AGPL-3.0.
- FracAtlas: CC BY 4.0, confirmed on the FigShare page. Cite the FracAtlas paper in any publication.
- The MIT license of the FracAtlas GitHub repository covers its code and weights, not the images.

## Citation

> Abedeen, I., Rahman, M. A., Prottyasha, F. Z., Ahmed, T., Chowdhury, T. M., & Shatabda, S. (2023). FracAtlas: A Dataset for Fracture Classification, Localization and Segmentation of Musculoskeletal Radiographs. *Scientific Data*, 10, 521. https://doi.org/10.1038/s41597-023-02432-4
