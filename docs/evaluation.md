# Crop-health engine: evaluation

_Generated 2026-12-15T21:31:42 by `pipeline/06_evaluate_crop_health.py`._

## Data

- **Lab hold-out:** 640 PlantVillage tomato photos from the 20 % split the leaf model never trained on.
- **Real field photos:** 263 PlantDoc tomato photos (phone and web photos, cluttered backgrounds, mixed light). None of these test photos was used for training; the retrained model learned from a separate half of PlantDoc. Because both halves come from the same collection, photos from a new farm or region may score lower than this.
- **Calibration split:** 400 unseen PlantVillage + 111 PlantDoc photos, kept apart from both test sets.
- **Synthetic field reports:** weather, crop stage and field notes generated around real field-test photos (rules below). No real paired dataset of photo + weather + outcome exists publicly, so this part is a documented simulation.

## 0. Leaf model: original vs retrained with field photos

| Model | Lab photos | Real field photos | Field macro F1 |
|---|---|---|---|
| Original (lab photos only) | 98.1% | 25.5% | 0.163 |
| Retrained (lab + field photos), used by the app | 97.7% | 57.4% | 0.498 |

## 1. Photo only: lab vs field

| Test set | Photos | Accuracy | Macro F1 | ECE |
|---|---|---|---|---|
| Lab hold-out (PlantVillage) | 640 | 97.7% | 0.977 | 0.084 |
| Real field photos (PlantDoc) | 263 | 57.4% | 0.498 | 0.073 |
| Field, with stability-view averaging | 263 | 57.8% | 0.496 | 0.070 |

The drop from lab to field is the honest headline: PlantVillage photos are single leaves on a plain background, field photos are not. This is why the system never acts on the photo alone and sends unsure cases to an expert.

### Per class on real field photos (photo only)

| Class | n | Precision | Recall | F1 |
|---|---|---|---|---|
| Bacterial spot | 39 | 0.39 | 0.18 | 0.25 |
| Early blight | 31 | 0.54 | 0.48 | 0.51 |
| Healthy | 22 | 0.78 | 0.82 | 0.80 |
| Late blight | 39 | 0.72 | 0.72 | 0.72 |
| Leaf Mold | 31 | 0.41 | 0.55 | 0.47 |
| Mosaic virus | 19 | 0.33 | 0.32 | 0.32 |
| Septoria leaf spot | 53 | 0.58 | 0.72 | 0.64 |
| Spider mites | 2 | 0.00 | 0.00 | 0.00 |
| Yellow leaf curl virus | 27 | 0.73 | 0.81 | 0.77 |

## 2. Robustness on the lab hold-out

| Condition | Accuracy | Flagged by the photo check |
|---|---|---|
| Original | 97.7% | - |
| Dark (45 % brightness) | 95.0% | 8.3% |
| Over-exposed (170 %) | 96.1% | 1.4% |
| Blurred (Gaussian 2.5 px) | 51.6% | 99.1% |
| Half-covered (finger/leaf) | 88.0% | 4.7% |
| Heavy JPEG (quality 12) | 82.3% | 14.1% |

## 3. Calibration

Temperature scaling with T = 2.20, fitted on the calibration split only.

| Test set | ECE before | ECE after | Mean stated confidence before → after | Accuracy |
|---|---|---|---|---|
| Lab hold-out | 0.007 | 0.084 | 97.8% → 89.3% | 97.7% |
| Field photos | 0.255 | 0.073 | 82.9% → 64.1% | 57.4% |

![calibration](eval/calibration.png)

## 4. Photo stability check and sending unsure cases to an expert

Each photo is re-checked flipped, darker, brighter and cropped. If fewer than 60 % of those views agree with the original answer, the photo is marked unstable.

| Test set | Unstable photos | Accuracy when stable | Accuracy when unstable | AUROC confidence | AUROC confidence × stability |
|---|---|---|---|---|---|
| Lab | 1.6% | 98.3% | 60.0% | 0.949 | 0.955 |
| Field | 19.4% | 63.7% | 31.4% | 0.715 | 0.714 |

| Rule on field photos | Answered without expert | Accuracy on those |
|---|---|---|
| answer all | 100.0% | 57.4% |
| conf>=0.5 | 66.9% | 69.3% |
| conf>=0.7 | 42.6% | 74.1% |
| conf>=0.7 & stable | 42.2% | 74.8% |
| conf>=0.85 & stable | 25.5% | 79.1% |

![selective](eval/selective.png)

## 5. Photo only vs photo + weather + crop stage + field notes

1500 synthetic reports per setting, each built around a real **field** photo of known class (classes with fewer than 5 field test photos, i.e. spider mites, are left out because one photo would be reused hundreds of times). Weather is drawn from a scenario that favours the true disease (or, in the stress tests, at random); field notes are each strong symptom of the true class ticked with 50 % chance plus 4 % random wrong ticks.

| Setting | Method | Accuracy | Macro F1 | Healthy plots wrongly alerted | Sent to expert | Accuracy when not sent |
|---|---|---|---|---|---|---|
| Weather favours the true problem 75 % of the time | Photo only | 55.6% | 0.546 | 5.6% | 73.5% | 75.1% |
| Weather favours the true problem 75 % of the time | Combined | 63.1% | 0.619 | 9.0% | 70.5% | 76.5% |
| Weather random (stress test) | Photo only | 54.9% | 0.533 | 8.8% | 75.7% | 72.3% |
| Weather random (stress test) | Combined | 61.8% | 0.598 | 9.9% | 75.5% | 71.5% |
| No field notes | Photo only | 55.3% | 0.545 | 7.6% | 74.8% | 73.3% |
| No field notes | Combined | 56.7% | 0.555 | 6.4% | 74.5% | 76.4% |

![multimodal](eval/multimodal.png)

### Per class, combined (weather favours the true problem 75 %)

| Class | n | Precision | Recall | F1 | Photo-only F1 |
|---|---|---|---|---|---|
| Bacterial spot | 206 | 0.55 | 0.25 | 0.34 | 0.26 |
| Early blight | 183 | 0.70 | 0.68 | 0.69 | 0.53 |
| Healthy | 177 | 0.72 | 0.80 | 0.76 | 0.79 |
| Late blight | 193 | 0.70 | 0.84 | 0.76 | 0.67 |
| Leaf Mold | 196 | 0.55 | 0.58 | 0.56 | 0.45 |
| Mosaic virus | 179 | 0.52 | 0.32 | 0.40 | 0.33 |
| Septoria leaf spot | 200 | 0.50 | 0.77 | 0.60 | 0.57 |
| Yellow leaf curl virus | 166 | 0.81 | 0.87 | 0.84 | 0.78 |

## 6. Disease or plant stress?

400 synthetic cases (water or heat stress with dry soil / heat readings, wilting or scorch notes, even spread; or a disease with normal readings).

- Water/heat stress recognised as stress: **79.9%** (another 17.8% flagged as disease + stress).
- Diseases kept as disease: **58.1%**, wrongly called stress: 0.5%.

## 7. Lead time for late blight (simulated seasons)

200 simulated 75-day seasons, 175 with a late-blight outbreak.

| Alert when risk ≥ | Outbreaks warned in the 14 days before symptoms | Median warning | Middle half | Warnings per season | Warnings followed by disease |
|---|---|---|---|---|---|
| 50% | 87.4% | 9.0 days | 5-11 days | 4.5 | 20.8% |
| 65% | 86.3% | 8.0 days | 5-11 days | 4.2 | 24.4% |
| 80% | 80.0% | 8.0 days | 5-11 days | 3.0 | 27.7% |

A warning means the weather favours infection, not that infection happened: in the simulation only 1 in 4 favourable spells infects the crop, so most warnings are correctly followed by nothing. What matters is that outbreaks are rarely missed and the warning comes days before symptoms.

Outbreaks are generated with the Smith Period rule (25 % chance of infection per Smith period, 4-7 day incubation); the engine alerts with the Hutton rule on a noisy 3-day forecast. The two rules differ, so this is not the engine checking itself, but it is still a simulation.

## Limitations

- The multimodal and lead-time numbers come from simulated reports and seasons built on agronomic rules; they show how the fusion behaves, not field-validated accuracy. The stress tests show the effect when weather does not match.
- PlantDoc has few spider-mite photos and no Target Spot photos, so those classes are not measured on field photos.
- The next step is a small local validation set: expert-confirmed reports from the Expert review screen are exported in exactly the format this script can read (Expert review → Labelled photos).
