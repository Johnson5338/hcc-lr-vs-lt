# Resection or transplantation for early hepatocellular carcinoma

Analysis code for a retrospective study of treatment selection in hepatocellular carcinoma (HCC).
It predicts, before surgery, which patients are likely to lose the option of a later transplant,
and then compares survival after liver resection and liver transplantation at the same predicted risk.

> Research code. It is not a medical device and must not be used to make treatment decisions.

## The question

For HCC within the Milan criteria, liver resection (LR) and liver transplantation (LT) are both curative.
Donor organs are scarce, so many centres resect first and keep transplantation in reserve for a recurrence
("salvage LT"). That plan fails when the tumour comes back beyond the transplant criteria.
Such a **non-transplantable recurrence (NTR)** is early, hard to treat, and closes the door on LT.

This project asks two things:

1. Can the risk of NTR after resection be estimated from information available before the operation?
2. Do patients at high predicted risk live longer when they are transplanted up front instead of resected?

## What the code does

The analysis is organised as three modules. Each one produces the input of the next.

| Module | Input | Model or method | Output |
|---|---|---|---|
| **A. Imaging** | One contrast-enhanced CT key slice per tumour (512 × 512, grey scale) and routine clinical variables | SegFormer (MiT-B2) tumour segmentation with patient-level 5-fold cross-validation; shape, intensity and texture features of the tumour and a peritumoural ring; regularised logistic regression | Tumour mask; probability of microvascular invasion (MVI) |
| **B. Recurrence risk** | Four pre-operative values: largest tumour diameter, multiple tumours (yes/no), log AFP, ALBI score | Three cause-specific Cox models (NTR, transplantable recurrence, death without recurrence) with a ridge penalty, combined into a cumulative incidence | Predicted 5-year risk of NTR (0–100%) and a risk stratum |
| **C. Treatment comparison** | Treatment received, 11 pre-operative covariates, survival, and the risk stratum from module B | Propensity model with overlap weights; weighted Kaplan–Meier curves; bootstrap confidence intervals; weighted Cox models with interaction terms | Difference in overall survival, LT minus LR, at 5 and 10 years within each risk stratum; which patient characteristics modify it |

Design choices that matter for this problem:

- **Competing risks instead of a single Cox model.** A patient who dies, or whose first recurrence is still
  transplantable, can no longer have NTR as a first event. Treating those patients as censored overstates the risk.
- **Few, continuous predictors.** The risk model uses four variables that exist for both resected and transplanted
  patients, entered as continuous values instead of points above thresholds.
- **Risk known before treatment, defined the same way in both groups.** Resected patients receive an out-of-fold
  prediction, so nobody is stratified by a model that saw their own outcome. Transplanted patients receive the risk
  they would have had after resection.
- **Overlap weights instead of inverse-probability weights.** Transplantation is the rarer treatment, so conventional
  weights become extreme. Overlap weights focus the comparison on patients for whom either treatment was realistic.
- **Validation in time.** Models are fitted on earlier operations and tested on later ones, in addition to
  cross-validation, and the absolute risk is recalibrated on recent patients.

## Repository layout

```text
analysis/
  01–09   cohort cleaning, descriptive analysis, first risk models, first LR-versus-LT comparison
  10–18   CT tumour segmentation and MVI prediction
  20–23   comparison with an existing clinical score, model headroom, benefit curves and treatment rules
  24–28   revised analysis on de-duplicated data (current results)
  plot_style.py   shared figure style
requirements.txt
```

| Script | Purpose |
|---|---|
| `01_clean_lr.py` | Clean the resection registry: units, coding, tumour size and number, Milan status, first event after surgery |
| `02_eda_lr.py` | Descriptive analysis: cumulative incidence of each type of first event, survival after recurrence |
| `03_baseline_p2.py` | Baseline survival models and risk factors for NTR |
| `04_clean_lt.py` | Clean the transplant registry and align its columns with the resection table |
| `05_p2_competing.py` | Competing-risk model for NTR, calibration and decision-curve analysis |
| `06_lr_vs_lt.py` | LR versus LT within strata of predicted NTR risk, with propensity weighting |
| `07_decision_rule.py` | A threshold-based decision rule applied to both cohorts |
| `08_p1_recurrence.py` | Any recurrence, and early versus late recurrence |
| `09_p3_p4_proxy.py` | Checks of proxy criteria for outcomes without a direct label (recurrence after LT, liver failure after LR) |
| `10_seg_audit.py` | Audit of the images and of an earlier set of segmentation masks |
| `11_seg_prepare.py` | Build the 512 × 512 training set: remove coloured annotations, pad, resize, mark uncertain regions |
| `12_seg_train_cv.py` | Train SegFormer (MiT-B2) with patient-level 5-fold cross-validation; options for repeat runs, tumour-centred zoom and a second stage that redraws each located tumour |
| `13_seg_eval.py` | Out-of-fold evaluation: Dice, detection rate, false positives, effect of tumour size |
| `14_mvi_pilot.py` | Imaging features and MVI prediction; MVI as a predictor of NTR |
| `15_export_seg_slices.py` | Export the segmented slices with overlays |
| `16_seg_tta.py` | Multi-scale inference without retraining |
| `17_mvi_more.py` | Further MVI experiments; how much a perfect MVI label would add to the NTR model |
| `18_mvi_deep.py` | Predict MVI directly from the tumour window with the segmentation encoder, fine-tuned or frozen |
| `20_doctor_vs_ai.py` | Compare the model with a clinician's score on the same held-out patients |
| `21_model_headroom.py` | Random survival forest, gradient boosting, ensembles and derived features: how much more can be gained |
| `22_p2_more.py` | Further tests of the NTR model: era effects, additional variables, training population, recalibration |
| `23_benefit_policy.py` | Benefit curves, two-axis zones (liver function and tumour burden), value of treatment rules |
| `24_clean_v2.py` | Revised data: updated transplant file, de-duplication of the resection registry, reconstruction of the existing clinical score |
| `25_model_v2.py` | Candidate NTR models after de-duplication and comparison with the existing score |
| `26_groups_v2.py` | Risk strata, overlap-weighted LR-versus-LT comparison, interaction tests, sensitivity analyses |
| `27_revision_report.py` | Assemble the summary report; E-value for unmeasured confounding |
| `28_revised_numbers.py` | Re-run the descriptive analyses on de-duplicated data; calibration, decision curve, covariate balance, treatment-rule values |

Later scripts reuse functions from earlier ones (for example, `25` loads the competing-risk code of `05`),
so the files are meant to be run in order. Code comments and the generated reports are in Traditional Chinese.

## Data

**This repository contains code only.** Patient-level data, CT images, masks, model weights, generated
reports and figures are not included and cannot be redistributed. The study uses de-identified records from
a single liver surgery and transplant centre: roughly 2,200 resections, 250 transplants, and CT key slices
of about 170 resected patients.

To run the code, place the input files in the repository root under these names:

| File | Used by | Content |
|---|---|---|
| `臨床HCC手術病患 去識別化.xlsx` | `01` | Resection registry |
| `肝臟移植 去識別化資料.xlsx` | `04` | Transplant registry (first version) |
| `HCC_transplant_deidentified.xlsx` | `24` | Transplant registry (updated) |
| `Old_score_matched.xlsx` | `24` | Existing clinical score and record matching |
| `影像病人臨床資料 去辨識化.xlsx` | `09`, `14`, `17` | Clinical data of the imaging cohort |
| `hcc_masks.zip` | `10`, `11`, `15` | CT key slices and tumour masks |

Everything else (`data_clean/`, `outputs/`, `models/`, `segmentation_slices/`, `revised/`) is created by the scripts.

## Running

Developed with Python 3.13 on Windows 11.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

Clinical analysis, in order:

```powershell
foreach ($s in "01_clean_lr","02_eda_lr","03_baseline_p2","04_clean_lt","05_p2_competing","06_lr_vs_lt","07_decision_rule","08_p1_recurrence","09_p3_p4_proxy","20_doctor_vs_ai","21_model_headroom","22_p2_more","23_benefit_policy","24_clean_v2","25_model_v2","26_groups_v2","27_revision_report","28_revised_numbers") { .\.venv\Scripts\python "analysis\$s.py" }
```

Imaging, which needs an NVIDIA GPU (`requirements.txt` pins the CUDA 12.6 build of PyTorch):

```powershell
foreach ($s in "10_seg_audit","11_seg_prepare","12_seg_train_cv","13_seg_eval","14_mvi_pilot","16_seg_tta","17_mvi_more") { .\.venv\Scripts\python "analysis\$s.py" }
```

Training takes about 28 minutes per fold on a 6 GB laptop GPU. `12_seg_train_cv.py` skips folds that are already
finished, so an interrupted run can simply be started again. `09`, `14` and `17` read the clinical file of the
imaging cohort, and `17` needs the outputs of `14` and `16`. `15_export_seg_slices.py` is optional and exports the
segmented slices with overlays.

Further imaging experiments, which build on the first training run:

```powershell
.\.venv\Scripts\python analysis\12_seg_train_cv.py --run 2
.\.venv\Scripts\python analysis\12_seg_train_cv.py --run 3 --zoom
foreach ($k in 0..4) { .\.venv\Scripts\python analysis\12_seg_train_cv.py --run 4 --refine --epochs 30 --folds $k }
.\.venv\Scripts\python analysis\18_mvi_deep.py
```

`--run 2` repeats the training with another random seed. `--run 3 --zoom` adds tumour-centred zoom during training
and a second prediction at 1.5 times the input size. `--run 4 --refine` trains a second stage: the mean of runs 1
to 3 locates the tumours, and a second network redraws each of them inside an enlarged window. The windows of the
test images come from the out-of-fold predictions, never from the annotation. This stage needs runs 1 to 3 and takes
about 21 minutes per fold; on a 6 GB GPU it is most reliable with one fold per process, as in the loop above.
`--dry` runs a few steps without writing files.

`18_mvi_deep.py` crops a window around the tumour found by runs 1 to 3 and trains a classifier for MVI on it, with
the same patient-level folds as the segmentation. It starts from the weights of the first run and needs the output
of `14`. With `--frozen` it trains nothing and only exports the encoder features of each fold to
`data_clean/mvi_deep_features.npz`; the linear classifier fitted on these features is not part of this repository.

Most scripts write a Markdown report to `outputs/` and their figures to `outputs/figures/`.
`outputs/revision_report.md`, written by `27`, summarises the current results.

## Status

In the current data:

- Tumours can be localised automatically on stored CT screenshots, but the imaging features derived from the
  automatic outlines did not improve the prediction of MVI over clinical variables.
- A four-variable competing-risk model ranked patients by NTR risk better than a threshold-based clinical score,
  and larger models added nothing.
- The survival advantage of upfront transplantation appeared late and was concentrated in patients with a high
  predicted NTR risk and impaired liver function.

These findings come from one centre and a small transplant group. They are hypothesis-generating, and external
validation is required. Detailed results will be reported separately.

## Limitations

- Retrospective and observational: weighting adjusts for measured covariates only.
- Images are single screenshots without Hounsfield units or pixel spacing, and the reference masks were not
  outlined by hand.
- Recurrence after transplantation was not recorded, so the two treatments are compared on overall survival.
- Survival is counted from the operation, which leaves out the time on the waiting list.

## Acknowledgements

The clinical question, the de-identified data and clinical advice came from collaborators in hepatobiliary and
transplant surgery. The de-duplication of the resection registry and the reconstruction of the existing clinical
score follow a companion analysis by collaborators, credited in `24_clean_v2.py` and `27_revision_report.py`.
