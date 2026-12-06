# AI Usage and Implementation Decisions

## AI stack and human ownership

| Component | Role & verified configuration | Responsibility boundary |
| --- | --- | --- |
| **Retell AI Voice Agent** | Hosts persona **Ardi** (Indonesian KPR refinancing simulation). Retrieved snapshot (agent v1, LLM v1, `is_published: false`) uses **Tell 1** for response generation and post-call analysis with a custom Indonesian voice on **ElevenLabs Multilingual v2** (`eleven_multilingual_v2`). | Conducts spoken qualification and produces structured post-call JSON. Never directly schedules callbacks, mutates consent, or triggers external outreach. |
| **AI Coding Assistants (Codex / Antigravity)** | Assisted with modular Python implementation, Alembic migrations, test suites, Tabler dashboard UI, diagnostics, and documentation. | Generated and refined code under explicit architectural constraints and automated test verification. |
| **Project Owner** | Defined business requirements, designed and iterated the Retell voice workflow, ran manual Indonesian browser voice tests, supplied recordings/transcripts, and reviewed safety boundaries and release evidence. | Owns domain policy, safety trade-offs, and external deployment authorization. |

## Key engineering decisions

1. **Strict separation between probabilistic AI and deterministic policy**
   - LLM extraction can be schema-valid yet semantically wrong. Therefore, the application never trusts extracted fields to bypass compliance: outbound eligibility is always re-checked against the SQLite `consent_events` ledger, opt-out supersedes all routes, and both callbacks and qualified leads require operator review before further outreach.
2. **Explicit permission taxonomy in prompts and schema**
   - Early manual browser tests showed the model conflating human-consultant follow-up consent with automated AI callback requests. Extraction prompts were updated with Indonesian contrastive examples separating `callback_requested`, `follow_up_consent`, `refinancing_interest`, `conversation_consent`, and `opt_out_requested`.
3. **Graceful conversation closure & decoupled success metric**
   - `Call Successful` is evaluated independently of sales conversion: politely closing with non-KPR respondents, honoring rejections, handling busy callers without forcing qualification, and respecting opt-out all count as successful call handling.
4. **Defensive schema boundary**
   - `MortgageExtraction` validates every field independently with Pydantic `strict=True`, preserving `False`, `0`, and missing values distinctly. Retell's `-1` sentinel for unknown `mortgage_duration_months` is normalized to `None` at persistence. Raw free-text `callback_preferred_time` is withheld from the dashboard except for one unambiguous 24-hour `HH:MM` unconfirmed hint.
5. **Zero-credential reproducibility & local assets**
   - External HTTP transport (`httpx`) is injectable for deterministic `MockTransport` benchmarks, and the Tabler v1.4 dashboard UI is vendored locally (`app/static/vendor/tabler/`) so local demos, tests, and Cloud Run deployments run cleanly without external CDN or Retell credentials.

---
[Voice Agent Prompts](AGENT_PROMPTS.md) · [Experiment Log](EXPERIMENT_LOG.md) · [Engineering Review](ENGINEERING_REVIEW.md)
