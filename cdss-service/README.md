# CDSS fracture screening service

The service fetches an anonymized study from Orthanc, decodes it with pydicom and runs **OrthoFuzzyNet** (`ortho-fuzzy-v1.0`), a small PyTorch model in `app/fuzzy_model.py`. It is a mathematical fuzzy-logic model, not a trained neural network: its parameters are fixed and listed in `models/config.json`, so there are no weights to download.

How it scores an image:

1. Convert to grayscale, resize to at most 512 px and smooth it (Gaussian kernel).
2. Compute four features with fixed convolution kernels: a dark **cortical gap** between brighter bone on both sides (four directions), **edge strength** (Sobel), **trabecular irregularity** (Laplacian of Gaussian) and **bone coverage** (intensity quantile).
3. Average each feature over overlapping tiles and map it to a 0–1 fuzzy membership with a sigmoid.
4. Combine with two fuzzy rules: `R1 = min(gap, edge, bone)` and `R2 = 0.8 * min(texture, gap, bone)`; the tile probability is `max(R1, R2)`.
5. Tiles above `conf_threshold` (0.5) become boxes after non-maximum suppression (up to `max_det` = 3). The highest tile is the image's **fracture probability**.

The result keeps the existing contract: `finding` is `Possible fracture (N regions)` or `No fracture detected`, `confidence` is the top box score (or `null`), and `report_text` starts with `AI-assisted result, requires clinician review.` followed by `Fracture probability: NN%.` and the rule inputs. A clinician accepts or rejects the result before the patient can see it.

Supported modalities: CR, DX, DR, RG radiographs, and CT/MR (the middle slice of the series is analysed). On the 12 FracAtlas demo images in `demo/fracatlas/` it labels 11 correctly.

## Run

- PyCharm: run **CDSS service (5001)**. From a terminal: `python scripts/dev/run.py cdss` in the project folder. Orthanc must be running.
- Dependencies: `pip install -r requirements.txt` (PyTorch CPU; the Dockerfile installs it from the PyTorch CPU index).

## Test

From this folder: `python -m pytest`. The tests cover the model (determinism, bounds, demo accuracy), DICOM validation, preprocessing, authentication, overlays and error responses.
