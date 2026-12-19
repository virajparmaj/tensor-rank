# Tensor Rank

Tensor Rank helps you choose which TensorTonic exercises to solve for a target role. The first catalog covers standalone coding problems.

## Catalog

[`data/processed/tensortonic-problems.jsonl`](data/processed/tensortonic-problems.jsonl) contains the supplied 879-problem snapshot, one JSON object per line. Use `catalog_id` to identify a problem across reports and plans. Each record keeps its direct TensorTonic URL, title, difficulty, category, topic array, access status, and source metadata. The `study_plan*` fields describe the source's grouping and may be null.

The seed includes nine role-fit assessments across six problems. Each assessment names a target profile, gives an integer score from 0 to 3, and records relevant skills, a work task, a transfer limit, an evidence level, and an evidence URL. An empty `role_fit_assessments` array means unreviewed. Topic arrays can also be empty.

Following Leet Rank's `data/raw/` and `data/processed/` layout, Git ignores raw snapshots and generated exports. The supplied seed is the exception so a fresh checkout can be validated offline.

## Validate the seed

From the repository root, use Python 3.11 or newer. The validator uses the standard library.

```sh
python3 src/tensor_rank/validate.py
```

You can pass another JSONL path as an argument. If you install the package with `python -m pip install -e .`, the same command is available as `tensor-rank-validate`.

Validation checks each line for a JSON object, required values, unique catalog IDs and problem URLs, topic and assessment structure, score ranges, and evidence URL format. It runs offline and reports the failing file and line for invalid records. The seed should report 879 problems, nine assessments across six problems, and 873 unreviewed problems.

## Choose a track

| Ranking | Target profiles | Full local export |
| --- | --- |
| [Fintech](reports/catalog/fintech.md) | Fraud ML 40%, credit risk 35%, loan monitoring 25%. | `reports/catalog/fintech.csv` |
| [Quant](reports/catalog/quant.md) | Investment research 30%, portfolio analysis 35%, quantitative research 35%. | `reports/catalog/quant.csv` |

Each report includes the overall ranking, a shortlist for each target profile, and the seed assessments available for that profile. Each CSV includes all 879 problems with the overall and per-profile ranks, score components, and evidence. The [solve order](study-plan/solve-order.md) sequences reviewed practice separately and includes a check for each problem.

## Refresh the rankings offline

Run from the repository root with Python 3.11 or newer.

```sh
PYTHONPATH=src python3 -m tensor_rank.rank
```

An editable install also provides `tensor-rank-rank`. Use `--out DIR` for a separate run and `--catalog PATH` to rank another catalog. The command validates the input and writes both Markdown reports and CSV exports. Git ignores the CSVs, following Leet Rank's reporting layout.

## How scores work

- **Role fit** describes transfer to a specific profile's work, on a 0–3 scale. A matching seed assessment supplies its original score and evidence. Otherwise, the profile rubric assigns a provisional 2 for a matching title phrase, 1 for a supporting topic, or 0 when neither rule matches. A provisional 0 means the rules found no signal.
- **Foundational value** uses the strongest applicable topic rating from the shared 0–3 rubric, with a baseline of 1 when no rubric topic matches. These ratings estimate transferable practice value from metadata across both tracks.
- **Evidence quality** shows the seed's review level and link for the specific profile, or `metadata_only` for an estimate. A problem can have prompt evidence for one profile and provisional estimates for the others. Investment research and portfolio analysis currently have metadata estimates only.
- **Solve order** sequences reviewed practice by learning progression. The [study plan](study-plan/solve-order.md) starts with timing and data boundaries, then adds the techniques each role uses.

The per-profile ranking score is `100 × (0.625 × role fit + 0.375 × foundational value) ÷ 3`. This keeps the ratio of Leet Rank's role-fit and foundations weights. The overall score uses the profile-weighted role fit. Scores are rounded to two decimals and equal scores share a rank. Evidence quality, solve order, difficulty, and access are displayed separately from importance.

The profile definitions, weights, and title and topic signals live in [Fintech](profiles/fintech.json) and [Quant](profiles/quant.json). The shared rubric lives in [Foundations](profiles/foundations.json).
