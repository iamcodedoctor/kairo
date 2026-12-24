# How Kairo evaluates AI

> **Benchmark snapshot** · These experiments used synthetic data and historical model configurations. The [current local tracker](../Architecture.md) uses separate controls for automatic updates. Saved results are public. Reproducing the full run requires the original private input batches.

## Decision record for the 300-email benchmark

Use **Qwen3 8B, prompt v2 and two routing rules** for development in shadow mode. A prediction is a proposal. The UI should show the supporting evidence and let the owner correct it. Keep automated changes disabled.

1. **Audit the input.** GPT-OSS generated 300 distinct messages. The intended scenarios disagreed with 183 provisional text labels after mapping categories. Freeze the [reviewed answer key](../../backend/kairo/intelligence/evaluation/labels.json) separately from the email text. Independent human review remains open.
2. **Separate the splits.** Keep repeated companies and similar templates together. Use 150 development messages to explore errors, 75 validation messages to choose a configuration and 75 test messages to estimate performance after selection.
3. **Compare fairly.** Supply only the synthetic subject and body. Count a model prediction as correct when its label matches and its evidence appears verbatim in the source. Report label accuracy separately. A matching quote can omit a second outcome.
4. **Improve the prompt.** The initial Qwen runs missed multi-role ambiguity. Prompt v2 orders the decisions, distinguishes applicant and employer language, and asks for a shorter quote. Two postprocessing rules flag multiple roles for review and recognize applicant replies. Scoring with and without these rules uses the same model response.
5. **Choose on validation.** Minimize false offers and rejections first, then maximize accepted predictions, then prefer lower median latency. GPT-OSS was the strongest development comparator with rules (131/150), but it generated the corpus and took 3.06 seconds per message at the median. The selection pool was limited to Qwen. With one false terminal prediction each, 8B v2 with rules scored 66/75, 8B v1 with rules 63/75 and 4B v2 with rules 57/75.
6. **Check the selected configuration once.** On test, rules alone matched 44/75, 8B v2 alone matched 50/75 with evidence, and the combined configuration matched 63/75. Five otherwise correct labels lacked exact quotes. Two messages included genuine offers alongside a different outcome for another role. Both needed review.

There were only two unrelated messages and one assessment. The date audit also found 47 weekday conflicts. This dataset cannot establish general discovery precision or scheduling reliability. Use fresh independently labeled examples for the next release decision.

[Full protocol, results and dashboard commands](MAILBOX.md) · [Saved aggregate results](mailbox-v1.json)

## Running future comparisons economically

- Start with the saved report. The dashboard can display existing predictions without another model call. Try scoring changes against cached responses before changing prompts.
- The [runner](../../backend/kairo/intelligence/evaluation/runner.py) lists allowed Ollama models, prompts, options and schema. Select existing versions in the dashboard. Add new prompt versions under new keys and register new installed model tags in code. Verify the model’s reasoning setting as well. Restart the evaluation launcher after code changes.
- Smoke-test one configuration on a small development subset using the CLI option `--limit 10`. Resume on the same split without the limit. Successful predictions are reused when model digest, input membership, prompt, options and schema match. Label changes rescore existing responses. Preserve the original labels and report for comparisons.
- The cache does not track every code change. Version any change to input construction, reasoning mode or retrieved context before reusing inference results. Record scoring rule changes separately. Once test errors guide tuning, treat that split as regression data and reserve fresh cases for an independent check.

## Proposed adapter and RAG experiment

The current runner calls Ollama directly. A shared provider interface and retrieval benchmark remain future work.

| Component | Responsibility |
| --- | --- |
| Model adapter | Take messages, schema and settings. Return structured output, timing, usage and model identity. Keep provider details out of UI and domain code. |
| Prompt registry | Version templates, schemas and per-model settings. Preserve prior versions for replay. |
| Retriever | Select a bounded set of the signed-in owner’s applications, evidence and corrections. Support an empty context for the baseline. |
| Evaluator | Run frozen cases, verify evidence and compare predictions. Record the retriever version and exact context digest in the cache key. |
| Domain service | Validate proposals, enforce ownership and preserve human corrections. Route conflicting outcomes to review. |

Build the Phase 3 application and evidence records first. Start retrieval with explicit identifiers, threads, company and role. Compare no context, structured lookup and then semantic retrieval on the same multi-message histories. Give each case only information available before the evaluated email. Include two roles at one company, reapplications, new threads, missing matches and a second owner. Measure whether the correct application appears among the top candidates separately from final match accuracy, false merges and latency. Any cross-owner retrieval blocks release.

## Earlier Qwen3 4B pilot

On 2026-12-18 we ran Qwen3 4B through local Ollama. The experiment uses the existing MIME normalizer, a provisional nine-label taxonomy and an exact evidence substring check. No Gmail, PostgreSQL or application credentials are needed. The experiment does not store emails, create records or send notifications.

| Run | Pipeline matches | Validated model matches / calls | Direct review rules | Median model call |
| --- | ---: | ---: | ---: | ---: |
| [Initial prompt](qwen3-4b-baseline.json) | 10/16 | 10/16 | 0 | 365 ms |
| [Revised development](qwen3-4b-development.json) | 16/16 | 12/12 | 4 | 389 ms |
| [Fresh challenge](qwen3-4b-challenge.json) | 7/10 | 5/8 | 2 | 411 ms |

The first run classified injected instructions as an offer and a mixed outcome as a rejection. Its sent reply failed validation. The revised pipeline omits historical text, clarifies sent direction and assessment wording, and routes forwarded mail, selected instruction patterns and conflicting signals to review before inference. Review means an experimental label only. These rules may miss attacks and over-route legitimate messages.

The challenge set was written after the initial run and evaluated after the changes. The model called a take-home programming exercise an application receipt and inferred recruiter outreach from a vague request to chat. On a hotel promotion, validation failed. A replay confirmed unsupported evidence. An exact substring alone cannot prove that a label is justified. Do not enable automation based on this small development sample. Collect independent examples before claiming generalization.

## Reproduce the current pipeline

Run from `backend/` with local Ollama listening on loopback. The evaluator checks installed tags and never downloads models. Each command emits JSON and exits nonzero on any mismatch. Use separate paths for new reports to preserve the recorded runs.

```bash
uv run --frozen python -m kairo.intelligence.evaluate --model qwen3:4b --suite development
uv run --frozen python -m kairo.intelligence.evaluate --model qwen3:4b --suite challenge
```

Repeat with `--model qwen3:8b` after installation. Compare the revision hashes, per-case results, model digest, review routes and timings. The revision hashes cover prompt, schema, options and labeled inputs. Review rules are in [ollama.py](../../backend/kairo/intelligence/ollama.py). The initial report predates the current prompt and is retained for history. The current CLI runs the revised pipeline only.

Ollama reported 100% GPU placement, 3.2 GB and 4,096 context tokens for Qwen3 4B. Thinking was disabled. The first baseline call took 3.485 seconds. Timings are observed wall time including HTTP and validation. The 3,000-byte input cap limits this experiment to short examples. Timeouts and invalid responses count as failures. The isolated regression suite mocks Ollama so the build does not depend on GPU availability.
