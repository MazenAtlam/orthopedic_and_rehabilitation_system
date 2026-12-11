# ml/ — Workstream A (F22): data, training, evaluation

Model `ortho-det-v1.0` (YOLOv8s, fracture detection on FracAtlas). The full description, results and limits are in `artifacts/ortho-det-v1.0/model_card.md`. The dataset itself is never committed (CC BY 4.0, download from FigShare, doi:10.6084/m9.figshare.22363012).

## Where every file comes from

Drive root used by the notebook: `My Drive/Mazen/HCIS/CDSS/` (in Colab: `/content/drive/MyDrive/Mazen/HCIS/CDSS/`).

| Repo path | Copy from (Drive, under `Mazen/HCIS/CDSS/`) |
| --- | --- |
| `ml/notebooks/CDSS_Phase3_WorkstreamA_FracAtlas.ipynb` | Colab: File > Download > .ipynb (keep the outputs) |
| `ml/split/split.csv` | `split/split.csv` |
| `ml/split/leakage_report.json` | `split/leakage_report.json` |
| `ml/split/unreadable_source_images.txt` | `split/unreadable_source_images.txt` |
| `ml/split/excluded_unreadable.txt` | `split/excluded_unreadable.txt` |
| `ml/split/dedup_removed.txt` | `split/dedup_removed.txt` |
| `ml/split/neardup_candidates.csv` | `split/neardup_candidates.csv` |
| `ml/split/neardup_dropped.txt` | `split/neardup_dropped.txt` |
| `ml/artifacts/ortho-det-v1.0/config.json` | `models/ortho-det-v1.0/config.json` (the notebook's version, kept as the training record) |
| `ml/artifacts/ortho-det-v1.0/metrics.json` | `models/ortho-det-v1.0/metrics.json` |
| `ml/artifacts/ortho-det-v1.0/threshold_selection.json` | `models/ortho-det-v1.0/threshold_selection.json` |
| `ml/artifacts/ortho-det-v1.0/dicom_parity.csv` | `models/ortho-det-v1.0/dicom_parity.csv` |
| `ml/artifacts/ortho-det-v1.0/requirements.txt` | `models/ortho-det-v1.0/requirements.txt` |
| `ml/artifacts/ortho-det-v1.0/train_args.yaml` | `models/ortho-det-v1.0/train_args.yaml` |
| `ml/artifacts/ortho-det-v1.0/test_evaluated.json` | `models/ortho-det-v1.0/test_evaluated.json` |
| `ml/artifacts/ortho-det-v1.0/train_env.json` | `runs/ortho-det-v1.0/train_env.json` |
| `ml/artifacts/ortho-det-v1.0/results.csv` | `runs/ortho-det-v1.0/results.csv` (per-epoch training curves) |
| `ml/artifacts/ortho-det-v1.0/model_card.md` | Already filled in; replaces the notebook's `model_card.md`, which has wrong split counts |
| `cdss-service/models/model.pt` | `models/ortho-det-v1.0/model.pt` (Git LFS) |
| `cdss-service/models/config.json` | Already filled in, in the service's key format. Paste one value: `weights_sha256` from `models/ortho-det-v1.0/config.json` |
| `cdss-service/demo/fracatlas/*.dcm` (12 files) | `demo/dicom/*.dcm` |
| `cdss-service/demo/fracatlas/demo_manifest.csv` | Already filled in (same content as `demo/demo_manifest.csv`) |

## Reproducing

Open the notebook in Colab on an L4 GPU, point `RAW_DIR` at the FigShare copy of FracAtlas, and run from the config cell straight down. With `split.csv` already present, the cap cell must print "Regenerated split identical to frozen: True". The test-set evaluation (A8) runs only once; a marker file refuses a second run.
