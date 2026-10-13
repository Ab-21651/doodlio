# Limb checker: experiment log (Oct 2026)

Question: can a small model, running before the mesh stage, tell a normal figure from one with a
missing or an extra limb, given that the pose model **hallucinates** missing limbs (it kept a
confident bone (0.6-0.9) on an erased limb in 8 of the 16 hand-edited drawings)?

Scripts: `scripts/make_limb_variants.py` (synthetic training images), `scripts/limb_checker.py`
(pose-aware features, training, evaluation). Images and models stay on the laptop, not in git.

## Data

| Pool | Images | Use |
|---|---|---|
| Real, hand-labelled by the team (ok / missing / extra / not a person) | 59 unique | split by drawing: about half to test |
| Synthetic variants (limb painted away or copied on) from 25 good drawings | 369, 218 used | train only |
| Hand edits made by the team (21: 16 missing, 5 extra), all from **2** source drawings | 21 | test only |

Leakage rules: split by source drawing; synthetic siblings of any test drawing are dropped; the
two drawings behind the hand edits are test-only.

## Models

* **v1 / v2 (whole image)**: 40+ pose-aware features per drawing (keypoint scores, ink along each
  bone, distance from each joint to the nearest ink, ink the skeleton does not explain), random
  forest and logistic regression.
* **v3 (per limb)**: the same ideas computed per body part (5 rows per drawing), one forest for
  "part absent" and one for "extra limb at this part"; image verdict = any part flagged.
* **Baseline**: "any limb end has pose confidence below 0.5 means a limb is missing".

## Results (test set: 39 images, 10 ok / 20 missing / 6 extra / 3 not a person)

| Method | ok recall | missing recall | extra recall | grouped-CV balanced accuracy (train) |
|---|---|---|---|---|
| Baseline (pose confidence < 0.5) | 10/10 | 14/20 | 0/6 | n/a |
| v2 random forest, whole image | 4/10 | 18/20 | 3/6 | 0.57 |
| v3 per-limb forests | 5/10 | 12/20 | 3/6 | 0.65 |
| **v4 per-limb forests, trained on 167 more varied source drawings (Meta Amateur Drawings)** | **8/10** | **17/20** | 3/6 | **0.72** |

Hand edits only (21 images, 2 source drawings): v2 caught 14/16 missing and 3/5 extra; v3 caught
9/16 and 3/5. Real drawings only (18): v2 4/10 ok, v3 5/10 ok; "not a person" is never recognised
(3 test images, 4 train images in total, too few to learn).

### v4: more varied training data

167 real children's drawings from Meta's Amateur Drawings Dataset (CC BY-NC 4.0, attribution
required, non-commercial; used for training only, kept out of git) were filtered to those with a
complete human-annotated figure and a skeleton the pose model is sure about, then edited with
`make_limb_variants.py` (3 missing + 2 extra variants each: 965 images). Test set unchanged.
Hand edits: 14/16 missing, 3/5 extra. Real drawings: 8/10 ok, 3/4 missing, 0/1 extra.
Selection bias: only drawings the pose model finds easy are used as sources, and Meta's pose model
was trained on this dataset, so these sources are cleaner than a typical new drawing.

## What this does and does not show

* The pose model's own confidence is a useful, conservative signal: it never flagged a normal
  drawing in the test set, but it misses 30% of missing limbs and every extra limb.
* With 25 source drawings the trained models found more problems but also raised false alarms, and
  the gap to the simple rule was within the noise of a 39-image test set (10 ok images: 5/10 has a
  95% interval of roughly 20-80%). With 167 varied sources (v4) the false alarms dropped (8/10 ok)
  and more missing limbs were caught (17/20), a better trade than the plain rule, though the test
  set is still tiny (10 ok, 20 missing, 6 extra) and extra limbs are weak.
* Everything here comes from about 25 source drawings and one drawing style for the hand edits.
  It is a feasibility result, not an accuracy claim.

## Consequence for the app

Still do not hard-block on the classifier. Use it to mark a joint `uncertain` (the validator already has
that status) and let the child confirm or fix it; keep `absent` for cases where several signals
agree. Needed to go further: a few hundred real, labelled drawings including extra limbs, an
image model fine-tuned on them, and a test set that is not made from two source drawings.
