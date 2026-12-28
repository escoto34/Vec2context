# Retrieval ablation study

See the [follow-up measurements](retrieval-recheck.md) for the adaptive cutoff and the implementation checks.

**The relative score cutoff and duplicate filter can hide useful evidence.** With 320 estimated tokens on 475 LongMemEval queries, removing both raised mean session recall from 81.38% to 83.48% while spending about 11 more tokens per query. Sixteen queries improved and none lost recall. At 800 tokens, 19 improved and two regressed. Top-1 hits stayed at 394 in both comparisons.

[Raw measurements, including all seven runs and combined variants](../benchmarks/results/ablation.json) · [Reproduction](#reproduce-locally)

## What to investigate

- Removing the relative cutoff can recover additional sessions. The same change also increases context on short programming questions. The [adaptive experiment](retrieval-recheck.md) tests a narrower exception.
- Duplicate filtering costs more on long bodies. In the linked control it avoids repeating the same evidence. Check both the number of distinct targets and the cost of their summaries.
- Removing the hash lookup increases first-place hits on the additional 475 questions from 394 to 399 but loses recall on one question at a 320-token budget. E5 is a separate experiment with different trade-offs.
- The record cache avoids reparsing every unchanged Markdown file. Disabling links halves recall in the linked fixture. Disabling accent recovery or always using the prefix hides all 20 answer markers even when the correct IDs are present.

## LongMemEval · 475 additional queries with hash vectors

Each pair shows mean recall@10 and mean estimated tokens. Wins and losses are relative to the full pipeline at the same budget.

The adaptive and broad variants enable optional policies. All other component names indicate removals.

<!-- holdout -->
| Variant | 320 tokens | Wins / losses | 800 tokens | Wins / losses |
| --- | --- | --- | --- | --- |
| full | 81.38% · 259.60 | 0 / 0 | 89.05% · 647.05 | 0 / 0 |
| adaptive | 82.96% · 270.43 | 11 / 0 | 90.73% · 661.49 | 12 / 0 |
| broad | 82.96% · 270.43 | 11 / 0 | 90.73% · 661.49 | 12 / 0 |
| adaptive+dedup | 83.48% · 270.43 | 16 / 0 | 91.57% · 663.57 | 19 / 2 |
| adaptive+weights | 82.96% · 270.43 | 11 / 0 | 90.73% · 661.49 | 12 / 0 |
| adaptive+vectors | 82.85% · 270.42 | 12 / 1 | 90.73% · 696.27 | 12 / 0 |
| vectors | 82.85% · 270.42 | 12 / 1 | 90.73% · 696.27 | 12 / 0 |
| cutoff | 82.96% · 270.43 | 11 / 0 | 90.73% · 696.27 | 12 / 0 |
| dedup | 81.91% · 259.59 | 5 / 0 | 89.89% · 649.13 | 7 / 2 |
| lexical | 8.21% · 17.50 | 0 / 393 | 8.32% · 24.72 | 0 / 409 |
| similarity | 68.46% · 270.51 | 25 / 130 | 84.06% · 695.34 | 23 / 71 |
| cap | 81.38% · 259.90 | 0 / 0 | 89.05% · 670.71 | 0 / 0 |
| cutoff+dedup | 83.48% · 270.43 | 16 / 0 | 91.57% · 698.35 | 19 / 2 |
| vectors+dedup | 83.38% · 270.41 | 17 / 1 | 91.57% · 698.35 | 19 / 2 |
| vectors+cutoff | 82.85% · 270.42 | 12 / 1 | 90.73% · 696.27 | 12 / 0 |
<!-- /holdout -->

## Local Python API · hash backend

<!-- api -->
| Fixture | Variant | p50 ms (range) | Hits / 24 | Top 1 / 24 | Empty / 5 | Tokens |
| --- | --- | --- | --- | --- | --- | --- |
| programming | full | 1.38 (1.30–1.57) | 22 | 22 | 4 | 70.9 |
| programming | vectors | 1.19 (1.05–1.33) | 22 | 21 | 4 | 114.6 |
| programming | cutoff | 1.44 (1.35–1.73) | 22 | 22 | 4 | 114.6 |
| programming | dedup | 1.29 (1.17–2.12) | 22 | 22 | 4 | 70.9 |
| programming | lexical | 1.23 (1.15–1.69) | 20 | 19 | 5 | 59.6 |
| programming | weights | 1.41 (1.25–1.49) | 22 | 22 | 4 | 70.9 |
| programming | record_cache | 4.51 (4.27–4.73) | 22 | 22 | 4 | 70.9 |
| archive | full | 10.49 (9.56–11.64) | 22 | 21 | 1 | 118.2 |
| archive | vectors | 7.90 (6.51–8.52) | 22 | 21 | 4 | 131.8 |
| archive | cutoff | 10.66 (9.74–15.66) | 22 | 21 | 1 | 183.4 |
| archive | dedup | 11.04 (9.20–11.60) | 22 | 21 | 1 | 118.2 |
| archive | lexical | 10.74 (9.51–12.19) | 20 | 15 | 1 | 158.8 |
| archive | weights | 10.13 (9.44–15.21) | 22 | 22 | 1 | 118.2 |
| archive | record_cache | 117.37 (110.50–133.60) | 22 | 21 | 1 | 118.2 |
| long | full | 1.44 (1.36–1.56) | 22 | 22 | 4 | 101.4 |
| long | vectors | 1.74 (1.60–1.91) | 22 | 21 | 4 | 163.6 |
| long | cutoff | 1.98 (1.80–2.29) | 22 | 22 | 4 | 163.6 |
| long | dedup | 1.40 (1.31–1.98) | 22 | 22 | 4 | 101.4 |
| long | lexical | 1.25 (1.17–1.39) | 20 | 19 | 5 | 85.3 |
| long | weights | 1.51 (1.34–1.64) | 22 | 22 | 4 | 101.4 |
| long | record_cache | 31.42 (30.98–34.38) | 22 | 22 | 4 | 101.4 |
<!-- /api -->

## LongMemEval · 25 initial queries, search only

<!-- index -->
| Fixture | Variant | p50 ms (range) | Recall@10 | Top 1 / 25 | Tokens |
| --- | --- | --- | --- | --- | --- |
| hash | full | 9.04 (8.09–9.58) | 96.67% | 24 | 723.1 |
| hash | adaptive | 8.64 (8.45–11.28) | 96.67% | 24 | 723.1 |
| hash | broad | 8.41 (8.16–10.61) | 96.67% | 24 | 723.1 |
| hash | vectors | 8.68 (7.69–9.66) | 96.67% | 24 | 723.1 |
| hash | lexical | 0.23 (0.23–0.40) | 0.00% | 0 | 1.0 |
| hash | weights | 8.48 (8.28–14.98) | 96.67% | 24 | 723.1 |
| hash | cutoff | 8.37 (8.13–9.07) | 96.67% | 24 | 723.1 |
| hash | cap | 11.45 (10.36–13.49) | 96.67% | 24 | 723.1 |
| hash | links | 8.36 (8.07–10.62) | 96.67% | 24 | 723.1 |
| hash | dedup | 1.26 (1.15–1.37) | 96.67% | 24 | 723.1 |
| hash | similarity | 8.95 (8.76–9.14) | 87.20% | 20 | 723.0 |
| hash | snippets | 8.64 (8.28–11.04) | 96.67% | 24 | 724.6 |
| hash | accent | 8.41 (8.27–8.94) | 96.67% | 24 | 723.1 |
| hash | vectors+cutoff | 8.22 (7.97–10.42) | 96.67% | 24 | 723.1 |
| hash | cutoff+cap | 10.67 (10.17–13.03) | 96.67% | 24 | 723.1 |
| hash | weights+cutoff | 8.43 (8.13–9.20) | 96.67% | 24 | 723.1 |
| hash | adaptive+dedup | 1.29 (1.17–1.57) | 96.67% | 24 | 723.1 |
| hash | adaptive+weights | 8.85 (8.18–9.82) | 96.67% | 24 | 723.1 |
| hash | adaptive+vectors | 8.02 (7.87–8.32) | 96.67% | 24 | 723.1 |
| e5 | full | 17.26 (17.16–17.73) | 98.67% | 25 | 708.6 |
| e5 | adaptive | 17.33 (17.14–18.02) | 98.67% | 25 | 708.6 |
| e5 | broad | 17.34 (16.98–20.23) | 98.67% | 25 | 708.6 |
| e5 | vectors | 8.01 (7.68–8.66) | 96.67% | 24 | 723.1 |
| e5 | lexical | 9.70 (9.37–9.94) | 53.33% | 18 | 214.8 |
| e5 | weights | 17.41 (17.17–17.56) | 98.67% | 25 | 708.6 |
| e5 | cutoff | 17.44 (17.10–17.85) | 98.67% | 25 | 722.8 |
| e5 | cap | 18.17 (17.73–18.99) | 98.67% | 25 | 708.6 |
| e5 | links | 17.18 (17.09–17.90) | 98.67% | 25 | 708.6 |
| e5 | dedup | 9.91 (9.71–10.18) | 98.67% | 25 | 708.6 |
| e5 | similarity | 17.47 (17.26–17.67) | 96.67% | 25 | 722.4 |
| e5 | snippets | 17.21 (17.10–17.82) | 98.67% | 25 | 710.0 |
| e5 | accent | 17.07 (16.98–20.12) | 98.67% | 25 | 708.6 |
| e5 | window_rescue | 16.70 (16.39–17.02) | 86.40% | 25 | 542.2 |
| e5 | vectors+cutoff | 7.80 (7.58–8.10) | 96.67% | 24 | 723.1 |
| e5 | cutoff+cap | 19.54 (19.19–19.71) | 98.67% | 25 | 722.8 |
| e5 | weights+cutoff | 17.48 (17.24–17.81) | 98.67% | 25 | 722.8 |
| e5 | adaptive+dedup | 10.05 (9.52–10.35) | 98.67% | 25 | 708.6 |
| e5 | adaptive+weights | 17.13 (16.82–17.47) | 98.67% | 25 | 708.6 |
| e5 | adaptive+vectors | 7.83 (7.71–8.16) | 96.67% | 24 | 723.1 |
<!-- /index -->

## What the numbers mean

All comparisons use the same index and queries within each fixture. The full row is the default. Adaptive and broad enable the two optional cutoff experiments. Other names denote removed components. The harness compiles isolated copies of the local search method and checks the expected replacement counts. Changes to ranking code require reviewing those edits. The API test substitutes the method only during each batch. No production setting changes.

- **Recall@10** averages the fraction of each query's labeled sessions present in the returned list. Top 1 counts first results matching any labeled session. Wins and losses count per-query changes in recall. Abstentions count empty lists on synthetic negatives. Visible answers count labeled markers present in returned snippets.
- **Estimated tokens** use the UTF-8 size of the JSON list divided by three, rounded up. The API timer includes the local Python call and list serialization. The index timer includes search and serialization against warm in-memory SQLite. Both exclude index creation, clients and generation.
- **Timing** uses a warm-up batch and seven rounds with shuffled variant order (seed 34). Values in the tables are medians of batch p50s with min–max ranges. The JSON includes every p50 and p95. The host was shared during measurement, including other benchmark processes. Treat overlapping ranges as inconclusive. A separate profiler run identifies expensive paths. Exceptions, unstable lists, duplicate IDs and budget violations abort measurement.
- **Data** includes 24 programming notes with 24 positives and five negatives, the same queries with 1,000 synthetic distractors, 10 bilingual transfer notes with 22 raw queries, and 20 linked triples testing accents, duplicates and related notes. The API also tests 24 long notes padded with repeated trace labels within the 6,000-character limit.
- **LongMemEval** uses the repository's pinned oracle data. The first 25 questions share 59 sessions. The remaining 475 run in 19 separate pools of 25 with the hash backend and cached term lists for quality only. This uses the supplied session labels even on abstention questions. Oracle sessions can exceed the API note limit. This measures retrieval on pooled sessions, with no inference about generated answers or official benchmark scores.

## Reproduce locally

Run from the repository root. Downloads are explicit and SHA-256 checked. Keep the temporary directory private and outside the repository.

```sh
uv sync --locked --extra dense
work=$(mktemp -d)
export VEC_HOME="$work/vault"
.venv/bin/python -m benchmarks.fetch oracle "$work"
.venv/bin/python -m benchmarks.fetch e5 "$work"
.venv/bin/python -m benchmarks.ablation "$work" > "$work/index.json"
.venv/bin/python -m benchmarks.ablation_holdout "$work/oracle.json" > "$work/holdout.json"
.venv/bin/python -m benchmarks.ablation_api > "$work/api.json"
.venv/bin/python -m benchmarks.ablation_api --long > "$work/long.json"
.venv/bin/python -m benchmarks.ablation_api --profile
.venv/bin/python -m benchmarks.ablation "$work" --profile
```

For an offline synthetic run, omit the path argument to `benchmarks.ablation` and run the API commands. The raw data includes the following keys.

| Key | Removed behavior |
|---|---|
| vectors / lexical | Vector lookup or BM25 retrieval, with the rest of mode F intact |
| weights | Confidence, importance and level adjustments together |
| similarity / cutoff | Vector similarity floor or 55% relative rank cutoff |
| cap | Query-length candidate cap, retaining the final result limit |
| links / dedup | Related-note expansion or near-duplicate filtering |
| snippets / accent | Offset selection at output or accent-insensitive fallback |
| window_rescue | E5 multi-window lexical exception to the cutoff |
| record_cache | Reuse of validated Markdown records on subsequent API calls |

A plus sign combines removals. The snippet control still computes offsets and measures the effect of using the prefix on quality. Several fixtures have uniform metadata or no links. An unchanged output can mean the branch had no opportunity to help.
