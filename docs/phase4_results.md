# Phase 4 Results — Transaction Categorization

Frozen eval set: `tests/fixtures/categorization_eval_set.csv` (195 transactions, 15/category, stratified sample from `data/labels/ground_truth.csv`, restricted to ids that survived Phase 3 cleaning).

OOD (generalization) set: `tests/fixtures/ood_merchants.csv` (20 hand-crafted merchant strings NOT present in the synthetic data generator's templates), per the project plan's explicit failure-mode warning: "Categorizer overfits to your synthetic data's naming patterns — test with unseen merchant string formats to check generalization."

## In-distribution eval set

| Categorizer | Accuracy | Correct / Total |
|---|---|---|
| Rule-based (baseline) | 93.8% | 183/195 |
| Claude (claude-opus-4-8) | 97.9% | 191/195 |

### Per-category accuracy

| Category | Rule-based | Claude |
|---|---|---|
| Dining & Coffee | 15/15 (100%) | 15/15 (100%) |
| Entertainment | 15/15 (100%) | 15/15 (100%) |
| Groceries | 15/15 (100%) | 13/15 (87%) |
| Health & Fitness | 14/15 (93%) | 14/15 (93%) |
| Income | 15/15 (100%) | 15/15 (100%) |
| Investment | 15/15 (100%) | 15/15 (100%) |
| Other | 15/15 (100%) | 15/15 (100%) |
| Rent/Housing | 15/15 (100%) | 15/15 (100%) |
| Shopping | 13/15 (87%) | 15/15 (100%) |
| Subscriptions | 10/15 (67%) | 14/15 (93%) |
| Transport | 15/15 (100%) | 15/15 (100%) |
| Travel | 11/15 (73%) | 15/15 (100%) |
| Utilities | 15/15 (100%) | 15/15 (100%) |

### Rule-based top confusions (true -> predicted)

- Subscriptions -> Other: 5
- Travel -> Other: 4
- Shopping -> Other: 2
- Health & Fitness -> Other: 1

### Claude top confusions (true -> predicted)

- Groceries -> Transport: 2
- Subscriptions -> Income: 1
- Health & Fitness -> Income: 1

## Out-of-distribution (generalization) set

| Categorizer | Accuracy | Correct / Total |
|---|---|---|
| Rule-based (baseline) | 55.0% | 11/20 |
| Claude (claude-opus-4-8) | 100.0% | 20/20 |

### Per-category accuracy

| Category | Rule-based | Claude |
|---|---|---|
| Dining & Coffee | 1/2 (50%) | 2/2 (100%) |
| Entertainment | 1/1 (100%) | 1/1 (100%) |
| Groceries | 0/1 (0%) | 1/1 (100%) |
| Health & Fitness | 2/3 (67%) | 3/3 (100%) |
| Investment | 1/1 (100%) | 1/1 (100%) |
| Other | 2/2 (100%) | 2/2 (100%) |
| Rent/Housing | 0/1 (0%) | 1/1 (100%) |
| Shopping | 0/3 (0%) | 3/3 (100%) |
| Subscriptions | 2/2 (100%) | 2/2 (100%) |
| Transport | 1/1 (100%) | 1/1 (100%) |
| Travel | 1/2 (50%) | 2/2 (100%) |
| Utilities | 0/1 (0%) | 1/1 (100%) |

### Rule-based top confusions (true -> predicted)

- Shopping -> Other: 3
- Groceries -> Other: 1
- Utilities -> Other: 1
- Dining & Coffee -> Other: 1
- Health & Fitness -> Other: 1
- Travel -> Other: 1
- Rent/Housing -> Other: 1

## Target check (docs/metrics.md)

Target: rule-based baseline reported; Claude model ≥ 85% AND must beat baseline.
- In-distribution: Claude 97.9% vs. rule-based 93.8% — PASS
- Out-of-distribution: Claude 100.0% vs. rule-based 55.0% (generalization gap: rule-based drops 38.8%, Claude drops -2.1%)
