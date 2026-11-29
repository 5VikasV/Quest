# Quest — ticket triage

A local support dashboard that finds semantically similar open tickets in Qdrant, links likely duplicates, files new issues, and flags uncertain reports for review.

## Run locally

Install Python 3.12 and [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands from the repository directory.

```bash
uv sync --locked
uv run streamlit run app.py --server.address=127.0.0.1
```

Open http://127.0.0.1:8501. First startup downloads the CPU embedding model. Internet access is required for that download and dependency installation. Subsequent runs reuse the cached model. No API key is needed.

Choose each example in **Fill a demo report**, then click **Triage ticket**. Inspect the saved result, candidate scores, and ticket history. A linked duplicate can be reopened as a separate issue by a reviewer. Restart the app to verify persistence.

## How it works

Streamlit calls a Python triage service, which embeds the report with FastEmbed's `BAAI/bge-small-en-v1.5` model and searches a persistent Qdrant local collection. Searches filter by product area and open status. The three nearest candidates feed a configurable decision policy.

- A high similarity score and sufficient lead over the second candidate produce a duplicate link.
- A low similarity score produces a new open ticket.
- Borderline matches or descriptions under six words produce a review ticket.

Each outcome stores the original report, decision, candidate evidence, timestamp, and stable submission ID. Retrying an unchanged report reuses that ID. A lock serializes submissions within the app process. Failed storage operations surface an error and allow retry. Logs contain IDs, outcomes, elapsed time, and exception types.

This is a single-process, single-user prototype for synthetic tickets. Local Qdrant provides embedded storage. Semantic similarity can misclassify issues, so reviewers can reopen duplicates. The decision policy is deterministic and uses a real embedding model. It has no generative model or tool-calling LLM.

## Configuration

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `QUEST_HOME` | `.quest` | Persistent ticket data and model cache |
| `QUEST_REVIEW_SCORE` | `0.72` | Minimum score for review |
| `QUEST_DUPLICATE_SCORE` | `0.84` | Minimum score for a duplicate |
| `QUEST_DUPLICATE_MARGIN` | `0.05` | Required lead over the next match |

Keep `.quest` private. Authentication and multi-user deployment are outside this prototype's scope. Dependencies, including transitive packages, are pinned in `uv.lock`.

## Verification

```bash
uv run pytest -q
uv run python -m quest.evaluate --calibrate
uv run python -m quest.evaluate
```

Tests cover decision boundaries, ambiguity, filtering, persistence after reopening storage, retries, submission conflicts, failed reads/searches/writes, and reviewer corrections. Tests use controlled vectors and real temporary Qdrant storage.

The evaluation uses nine synthetic reference tickets, eight calibration reports, and twelve separate holdout reports. Calibration prioritizes avoiding wrong duplicate links. Evaluation prints parent-link precision and recall, overall correct outcomes, and warm retrieval-plus-decision median and p95 latency. Model loading and persistence are excluded from those timings. This small synthetic set provides demo evidence rather than a production accuracy estimate.

### Measured local results

Verified on 2026-11-29 with Python 3.12.12 and the pinned dependencies.

| Check | Result |
| --- | --- |
| Automated tests | 12 passed |
| Real-model dashboard examples | Duplicate, new issue, and review verified |
| Calibration | 8 / 8 correct |
| Separate holdout outcomes | 11 / 12 correct |
| Duplicate link precision | 5 / 5, 100% |
| Duplicate recall | 5 / 6, 83.3% |
| Warm retrieval and decision median / p95 | 8.9 ms / 10.5 ms |

The missed duplicate was a parcel tracking report routed to review because the leading match did not have a sufficient margin. Thresholds were selected using calibration examples before running holdout evaluation. Timings depend on the machine and exclude startup, model loading, and writes. Dashboard verification used Streamlit's AppTest with the real model. No visual browser inspection was performed.

## Design references

The reopen action follows GitHub's reversible duplicate marking workflow. Local embeddings and vector dimensions follow Qdrant's FastEmbed guidance.

- [GitHub duplicate marking and undo](https://docs.github.com/en/issues/tracking-your-work-with-issues/administering-issues/marking-issues-or-pull-requests-as-a-duplicate)
- [Qdrant FastEmbed](https://qdrant.tech/documentation/embeddings/fastembed/)

## HiDevs assessment

The assessment entry point uses OpenAI to compare the incoming report against retrieved Qdrant records and validate the parent ID before persisting the decision. The dashboard continues to use the local calibrated policy.

Create a private `.env` in the project root with `OPENAI_API_KEY=your_key`. The assessment sends synthetic ticket text and retrieved candidate details to OpenAI. The default model is `gpt-4.1-mini`, configurable through `QUEST_OPENAI_MODEL`. API usage is billed to your OpenAI project. Credentials and evaluator artifacts are ignored by Git.

```bash
uv sync --locked
uv run hidevs-eval login
uv run hidevs-eval preflight --config agent_config.yaml
uv run hidevs-eval eval --config agent_config.yaml
```

The config maps the platform names to the assessment entry and real Qdrant operations. Error replies retain all required output fields and report failure. The assessment returns an existing parent reference for duplicates without filing another ticket. New issues are saved and return an explicit `none` match. Weak retrieval matches below the configured review threshold are excluded.

## Dashboard workspace

Use the sidebar to switch between the triage desk, ticket library, and workflow guide. The triage desk shows queue totals, saved decisions, candidate similarity bars, and recent activity. The library searches report text and IDs, filters by product and status, and expands each report for its evidence and reviewer actions. Duplicate reports can be reopened from either the result panel or the library. The dashboard uses responsive layouts and a light theme.

### Current verification

The current regression suite has 24 passing automated tests, including Incident radar and issue-specific response summaries. Browser checks verified desktop submission, ticket library search, and a 390-pixel mobile layout with no horizontal overflow.

The latest full HiDevs run passed 10/10 basic checks and 10/10 input/tool-failure checks. After clarifying empty-search explanations, the focused Level 3 run passed 10/10 answer-quality checks with a 99.1% score. These results come from a full run followed by a focused Level 3 rerun. LLM judge scores may vary between runs.

## Incident radar

Incident radar turns linked duplicate reports into a time-based investigation signal. Open it from the sidebar to see parent issues receiving at least three linked reports in the last 60 minutes and at least twice the count in the preceding 60 minutes. Each signal includes report counts, an evidence timeline, supporting descriptions, and a downloadable investigation brief.

Use **Preview a sample spike** to explore five synthetic reports. Preview records are held in memory and never saved or counted in your live queue. Live signals are recomputed on page refresh using existing duplicate links, with no extra model calls. Reopening a duplicate removes it from the cluster. The detector deduplicates report IDs and excludes future dates, invalid timestamps, missing parents, and cross-product links. It uses the same bounded ticket snapshot as the dashboard, so very large histories may omit older parent issues.

This is a heuristic for investigation. It cannot confirm a shared root cause, outage, or number of affected customers. Steady report volume below the growth threshold does not trigger a signal. Reports older than the two-hour comparison window drop out automatically.

The design draws on [Zendesk's problem/incident relationships](https://support.zendesk.com/hc/en-us/articles/4408835103898-Working-with-problem-and-incident-tickets) and [Atlassian's incident detection and assessment workflow](https://www.atlassian.com/incident-management/itsm/major-incident-management). Quest combines those patterns with its existing semantic duplicate links and explicit time-window evidence.

### Previous evaluation after Incident radar

The final full HiDevs submission completed with **98.0% overall (29/30 checks passed)**. Level 1 passed 10/10, Level 2 passed 10/10, and Level 3 passed 9/10 with a 94.1% quality score. The remaining judge failure concerns a generic explanation for a new-ticket case. These results describe the earlier submission before the issue-specific summary fix. The 23 local tests and browser verification passed before submission. The platform evaluates core triage behavior; the radar feature is covered by its own detector and UI tests.

### Latest full evaluation

After adding issue-specific response summaries, the full three-level evaluation passed **30/30 checks** with a **99.7% composite score**. Level 1 passed 10/10 (100%), Level 2 passed 10/10 (100%), and Level 3 passed 10/10 (99.1%). All 24 local tests passed before this submission. This full-run score supersedes the previous results above. AI-judge scores may vary on subsequent runs.
