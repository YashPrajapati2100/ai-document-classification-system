# Machine learning: training, evaluation and approval

## What is trained

The L1 model is a scikit-learn pipeline: TF-IDF features (one- and two-word phrases, sublinear term frequency, at most 20,000 features) followed by logistic regression (C = 10, at most 1,000 iterations). Each organization has its own models, trained only on its own reviewed documents. No data is shared between organizations, and no external service takes part in training.

## Training data

A document is used when all three hold:

- its status is `reviewed`, so a person decided its category,
- its final category is not `Other`,
- it has extracted text.

Training needs at least two categories, and every category in the reviewed data needs at least three examples. Otherwise `POST /api/v1/model/train` returns 409 with "Need at least 3 examples in each of 2 or more categories", and nothing is trained.

## Procedure

Evaluation and deployment are separate steps, so the reported numbers never come from the model that is deployed on the same examples.

1. **Evaluation split.** The reviewed documents are split 75/25 with a stratified random split (seed 42), so each category appears in both parts.
2. **Evaluation fit.** Two pipelines are fitted on the 75% part only: an uncalibrated one, kept for comparison, and a calibrated one. Calibration uses sigmoid scaling with up to three cross-validation folds, and is applied when every category has at least two examples in that part. Otherwise the model stays uncalibrated, and the metrics say so.
3. **Evaluation.** The calibrated evaluation model is scored on the 25% holdout. The automatic-routing metrics use each category's own `auto_threshold` and `always_review` setting, the same rules production applies.
4. **Refit.** The deployed model is fitted again from scratch on every approved example. Its calibration folds are chosen on the full data. The holdout metrics describe the evaluation model, not the deployed one, because the refit has seen the holdout examples.
5. **Artifact.** The deployed model is saved as an artifact, and its SHA-256 is recorded. A model version row holds the metrics as JSON. The new version is **inactive**.
6. **Approval.** An administrator reviews the metrics and activates the version with `POST /api/v1/model/versions/{n}/activate`. Activation refuses a model whose file no longer matches its recorded checksum, and a model that predicts a category the organization no longer has (`Other` is always allowed). Only one version per organization is active. Activating another version deactivates the previous one, so rolling back means activating an earlier version.

## Metrics

The metrics are stored in the model version's `metrics_json`.

| Field | Meaning |
|---|---|
| `accuracy` | share of holdout documents whose predicted category matches the reviewer's |
| `macro_f1` | unweighted average of the per-category F1 scores |
| `weighted_f1` | per-category F1 averaged with weights equal to each category's share of the holdout |
| `per_class` | for each category: `precision`, `recall`, `f1-score` and `support` |
| `confusion_matrix` | rows are the reviewer's categories, columns the predicted ones |
| `auto_routing` | `policy` (the rules used), `auto_count`, `auto_precision` and `auto_coverage` |
| `auto_precision`, `auto_coverage` | the same two values as in `auto_routing`, at the top level |
| `calibration` | `method` (sigmoid or none), `cv` (folds), `ece_raw` and `ece_calibrated` |
| `n_train`, `n_test`, `labels` | sizes of the evaluation parts, and the category list |
| `refit_on_all_data`, `n_final`, `calibration_final` | the deployed model was refitted on `n_final` examples with the stated calibration |
| `trained_on`, `trained_by` | reviewed documents used, and the user who trained the version |

Automatic routing follows production. A holdout document is auto-routed only when the predicted category's own threshold is met and the category is not `always_review`. `auto_precision` is the share of auto-routed holdout documents predicted correctly. `auto_coverage` is the share of holdout documents auto-routed. No single fixed threshold is reported as the policy.

`ece_raw` and `ece_calibrated` are the expected calibration error before and after calibration: the average gap between predicted confidence and observed accuracy over ten equal-width bins. Lower is better.

High accuracy with low `auto_precision` means wrong answers would pass automatically under the configured thresholds. Read `auto_precision` before approving a version.

## Versioning and integrity

- Version numbers increase for each organization.
- Each version keeps its artifact checksum, metrics, training size and the user who trained it.
- The checksum is verified before an artifact is loaded or activated, so a changed file is refused.
- Every document records the model version that classified it.
- Training and activation are written to the audit log.

## Not implemented

- **Taxonomy versioning.** A model is tied to the category names it was trained on. Activation refuses a model whose categories no longer exist, but the system doesn't yet keep a history of taxonomy changes for each document.
- **Drift monitoring.** The system doesn't track changes in the document mix, the confidence distribution or the reviewers' correction rate over time.
- **Scheduled retraining and automatic promotion.** Both are excluded on purpose. The spec requires approval.
- **Threshold search.** Thresholds are set by hand; the system doesn't search for thresholds that meet a target precision.
- **Calibration of the L2 provider.**

## Demo results

`scripts/seed_demo.py` creates 25 synthetic documents, reviews them, and trains and activates a model. The numbers below come from a run in the project's sandbox. The demo documents were written with clear keywords, so they show that the pipeline works end to end. They don't show how it performs on real documents.

- Automatic classification: 20 documents were routed automatically, and all 20 were correct. The 5 KYC documents are always reviewed.
- Reviewer decisions: 17 documents, namely the 5 KYC documents plus the 12 text-format automatic results that the demo reviewer approved as a spot check.
- Model version 1 was trained on those 17 documents. Its holdout of 5 documents, scored by the evaluation model, had an accuracy of 1.0.

A holdout of five documents can't support a claim about accuracy. A real evaluation needs several hundred labelled documents per category from the organization's own collection, none of which were used for training.

## Evaluating on your own labelled documents

Accuracy claims need real, labelled documents that the model hasn't been trained on. Prepare a CSV with `file` and `label` columns, where `label` is a category name or `Other`, and run:

```bash
python scripts/evaluate.py labels.csv
python scripts/evaluate.py labels.csv --model-artifact <path-to-artifact> --model-sha256 <checksum>
```

The report gives overall accuracy, how many documents were routed automatically, the precision and coverage of automatic routing under each category's own threshold, a confusion table, and any files that couldn't be read. The synthetic demo documents can check the script, but their results say nothing about accuracy on real documents. No labelled evaluation set is included in this project.
