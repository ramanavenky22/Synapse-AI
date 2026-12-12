# Synapse AI Evaluation

The localization evaluator compares two systems:

- `filename-token-overlap`: a simple path/name baseline.
- `dependency-aware-localizer`: Synapse's graph-aware localizer.

Each benchmark case needs a bug report, expected faulty file(s), and the graph
for the repository. Run the evaluator with:

```bash
python3 synapse_ai/scripts/evaluate_localization.py \
  --benchmark evaluation/benchmark_template.json \
  --out output/localization_evaluation.json
```

The output includes Top-1 accuracy, Top-5 accuracy, mean reciprocal rank, and
per-case rankings for both systems.
