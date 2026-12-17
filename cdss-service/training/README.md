# training/ — Workstream A (F22): data, training, evaluation

Model `ortho-det-v1.0` (YOLOv8s, fracture detection on FracAtlas). The full description, results and limits are in `artifacts/ortho-det-v1.0/model_card.md`. The dataset itself is never committed (CC BY 4.0, download from FigShare, doi:10.6084/m9.figshare.22363012).

This folder is excluded from the Docker image (`.dockerignore`).

## Where every file comes from

Repo paths are relative to `cdss-service/`. Drive root used by the notebook: `My Drive/Mazen/HCIS/CDSS/` (in Colab: `/content/drive/MyDrive/Mazen/HCIS/CDSS/`).

| Repo path | Copy from (Drive, under `Mazen/HCIS/CDSS/`) |
| --- | --- |
| `training/notebooks/CDSS_FracAtlas_Fracture_Detection.ipynb` | Colab: File > Download > .ipynb (keep the outputs) |
| `training/split/split.csv` | `split/split.csv` |
| `training/split/leakage_report.json` | `split/leakage_report.json` |
| `training/split/unreadable_source_images.txt` | `split/unreadable_source_images.txt` |
| `training/split/excluded_unreadable.txt` | `split/excluded_unreadable.txt` |
| `training/split/dedup_removed.txt` | `split/dedup_removed.txt` |
| `training/split/neardup_candidates.csv` | `split/neardup_candidates.csv` |
| `training/split/neardup_dropped.txt` | `split/neardup_dropped.txt` |
| `training/artifacts/ortho-det-v1.0/config.json` | `models/ortho-det-v1.0/config.json` (the notebook's version, kept as the training record) |
| `training/artifacts/ortho-det-v1.0/metrics.json` | `models/ortho-det-v1.0/metrics.json` |
| `training/artifacts/ortho-det-v1.0/threshold_selection.json` | `models/ortho-det-v1.0/threshold_selection.json` |
| `training/artifacts/ortho-det-v1.0/dicom_parity.csv` | `models/ortho-det-v1.0/dicom_parity.csv` |
| `training/artifacts/ortho-det-v1.0/requirements.txt` | `models/ortho-det-v1.0/requirements.txt` |
| `training/artifacts/ortho-det-v1.0/train_args.yaml` | `models/ortho-det-v1.0/train_args.yaml` |
| `training/artifacts/ortho-det-v1.0/test_evaluated.json` | `models/ortho-det-v1.0/test_evaluated.json` |
| `training/artifacts/ortho-det-v1.0/train_env.json` | `runs/ortho-det-v1.0/train_env.json` |
| `training/artifacts/ortho-det-v1.0/results.csv` | `runs/ortho-det-v1.0/results.csv` (per-epoch training curves) |
| `training/artifacts/ortho-det-v1.0/model_card.md` | Corrected card; replaces the notebook's `model_card.md`, which has wrong split counts |
| `models/model.pt` | `models/ortho-det-v1.0/model.pt` (Git LFS) |
| `models/config.json` | Service form of the training config (different key names, `max_det` 3 per D18). Checked against the training file by `tests/test_release_config.py` |
| `demo/fracatlas/*.dcm` (12 files) | `demo/dicom/*.dcm` |
| `demo/fracatlas/demo_manifest.csv` | Already filled in (same content as `demo/demo_manifest.csv`) |

## Reproducing

Open the notebook in Colab on an L4 GPU, point `RAW_DIR` at the FigShare copy of FracAtlas, and run from the config cell straight down. With `split.csv` already present, the cap cell must print "Regenerated split identical to frozen: True". The test-set evaluation (A8) runs only once; a marker file refuses a second run.
