# Mailbox benchmark v1

> **Benchmark snapshot** · These experiments used synthetic data and historical model configurations. The [current local tracker](../Architecture.md) uses separate controls for automatic updates. Saved results are public. Reproducing the full run requires the original private input batches.

## Findings on Senyu

**Qwen3 8B with prompt v2 and rules scored 63/75 (84%) on test.** It returned 68 correct labels, five with quotes absent from the input. The other seven mistakes included two unsafe single-offer classifications. Both emails contained a genuine offer for one role and an unresolved or declined second role. A correct quote cannot establish that the entire message has one outcome. Keep these predictions in shadow mode.

| Development with v1 | Correct labels before evidence check | Accepted | Accepted with rules | False offers or rejections with rules | Median seconds |
|---|---:|---:|---:|---:|---:|
| Qwen3 4B | 95 | 85 | 111 | 2 | 0.818 |
| Qwen3 8B | 97 | 93 | 124 | 1 | 1.295 |
| GPT-OSS 20B | 103 | 103 | 131 | 2 | 3.055 |

Each development run had 150 examples. The standalone rules baseline had 100 correct labels and 15 false offers or rejections.

| Validation configuration | Accepted out of 75 | False offers or rejections | Median seconds |
|---|---:|---:|---:|
| Qwen3 8B v1 | 42 | 2 | 1.298 |
| Qwen3 8B v1 + rules | 63 | 1 | 1.298 |
| Qwen3 8B v2 | 51 | 4 | 0.880 |
| Qwen3 8B v2 + rules | 66 | 1 | 0.880 |
| Qwen3 4B v2 | 52 | 1 | 0.627 |
| Qwen3 4B v2 + rules | 57 | 1 | 0.627 |

On test the rules alone matched 44/75 and 8B v2 alone matched 50/75. The selected combination matched 11/11 interviews, 4/4 reschedules and 12/16 rejections. It predicted five offers of which three were appropriate single-offer labels. Eligible literal extraction matches were 55/56 companies and 54/55 roles. Median inference was 0.883 seconds and p95 was 1.076 seconds. These measures exclude Gmail sync. See [aggregate scores and confusion matrices](mailbox-v1.json).

Next independently adjudicate multi-role communications, add held-out negatives and assessments, and test per-role evidence before allowing any automatic transitions.

## Using the dashboard

From the repository root start PostgreSQL if needed, then run the local development launcher.

```bash
docker compose up -d --wait db
./infra/eval-dev.sh
```

Enter the Kairo username that owns the completed synthetic batches. Open [the evaluation page](http://localhost:5174/evaluation) and sign in. Forward port 5174 to the same local port for remote development. The launcher uses Django on 8001. It does not start Gmail workers, the subscriber or the sender. Stop it with Ctrl+C.

Choose a split, model and prompt. **Run or resume** calls local Ollama for missing or failed examples. The runner accepts one run at a time and saves predictions after every response. The dashboard compares the raw model, a second score after two rules, and the rules-only baseline. Select a run to see per-category precision, recall and F1. Expand mismatches for the synthetic email and predicted evidence. **Export scores** omits the individual examples.

## Reproduction without PostgreSQL

Use the owner directory containing `batch.json` and `completed/`. The following commands run inside `backend/`. Set DATA to that private directory.

```bash
uv run --frozen python -m kairo.intelligence.evaluation.audit "$DATA"
uv run --frozen python -m kairo.intelligence.evaluation.runner "$DATA" qwen3:8b development --prompt v1
uv run --frozen python -m kairo.intelligence.evaluation.export "$DATA" > /tmp/kairo-scores.json
```

The runner uses Ollama on 127.0.0.1:11434. Keep the private input manifests and prediction files in the ignored owner directory. Each report identifies the exact model digest, ordered sample hashes, label digest, configuration hash and split. Responses are cached by model digest, prompt and option schema, and input membership. Updates to labels rescore cached output. Cache hits retain the original measured inference time. Subsequent batches do not change the frozen benchmark.

## Reference data and limits

The benchmark uses the two completed GPT-OSS batches of 100 and 200. It takes the original synthetic subject and body before Gmail delivery, excluding markers, account identifiers, timestamps, generated answers and sender credentials from prompts. This measures local interpretation separately from MIME intake or end-to-end delivery.

The [frozen answer key](../../backend/kairo/intelligence/evaluation/labels.json) uses SHA-256 identifiers. Labels are provisional assistant annotations based on text excerpts and targeted checks, without independent human adjudication. The original scenarios disagreed on 183 of 300 examples even after merging post-interview rejections into rejection and ambiguous or mixed scenarios into review. Only two clear unrelated messages and one assessment remained. Do not use these results to estimate real mailbox discovery precision.

Group membership links the same normalized company or a high overlap of word triples after masking company, role and numbers. The Jaccard threshold is 0.65. Connected groups stay together. The 232 groups were allocated by remaining capacity and then frozen at 150 development, 75 validation and 75 test examples. This heuristic can miss similar templates. The test set shares a generator with the other splits. A fresh, independently sourced release test is still needed.

- Review covers multiple roles or unclear outcomes. Candidate reply describes the author's perspective inferred from the wording. All simulator deliveries are incoming.
- An application receipt mentioning a possible future interview remains an application. An actual invitation or confirmed advancement to an interview counts as interview. Distinguish a changed appointment, a cancelled role or interview, and a rejected candidacy.
- Strict accuracy requires the expected label and a nonempty exact substring from the subject or body. A copied phrase can still be semantically wrong. Invalid or unsupported outputs count as errors. Rules-only scores use labels alone. The combined score reuses model predictions and prioritizes multi-role signals and first-person applicant language. The override uses the matching source phrase.
- False terminal predictions count accepted offers or rejections with the wrong reference label. No model output can write recruitment state.
- Company and role scores are literal matches against the generator's fields when present verbatim, excluding review and unrelated cases. They are provisional proxies. Date, time and zone counts use pattern matching. The audit found 47 messages with weekday conflicts. Do not infer reliable schedules from this corpus.
- Binary detection excludes review references. Unrelated, invalid and review predictions do not count as positive. Metrics with zero denominators are undefined.
- Runs use temperature 0, seed 42, context 4096 and a 512-token output cap. Qwen thinking is disabled. GPT-OSS uses low reasoning effort and is a generator-biased comparator. Wall times include HTTP, generation, validation and any initial model load. No workload or hardware isolation is assumed.

## Selection protocol

Compare all three models on development with prompt v1. Use the separate validation split for 8B v1 and v2, and 4B v2, each with and without the two additional rules. Rank these six configurations by fewest false terminal predictions, then most strict matches, then lower median latency. Run the selected Qwen model and prompt once on test, with the preselected scoring method. The raw and combined summaries share a single set of predictions. These are experiments only.
