# Experiment Log

Chronological record of manual Indonesian browser voice experiments and engineering iterations, keeping observed evidence distinct from unverified claims.

## 1. Voice & prompt experiments (manual browser sessions)

Owner-run browser tests with Retell candidate **KPR Refinancing — PoC** (persona **Ardi**, Bahasa Indonesia, Tell 1, custom Indonesian male voice on ElevenLabs Multilingual v2). Qualitative recordings and transcripts are archived in [`samples/voice_recordings/`](../samples/voice_recordings/) (`audio1.wav`, `audio2.wav`, `example1.txt`, `example2.txt`).

| Experiment / issue | Observation | Change applied | Outcome & boundary |
| --- | --- | --- | --- |
| **Indonesian voice naturalness** | Initial subjective rating **4/5** with occasional audio artifacts. | Adjusted voice model configuration. | Owner reported subjective improvement; no controlled A/B benchmark or root-cause trace recorded. |
| **Female voice / intermittency** | Unattributed early test without saved config or labeled sample. | None tied to verifiable record. | No claim made on female-voice quality or audio intermittency cause. |
| **Initial happy-path extraction** | Matched **7/8** fields in one early session. | Iterated extraction field descriptions and enum boundaries. | Single-call observation; does not establish population-level accuracy. |
| **Follow-up vs. callback confusion** | Agreeing to human consultant follow-up was falsely flagged as `callback_requested=true`. | Added Indonesian contrastive examples separating AI redial (`callback_requested`) from human follow-up (`follow_up_consent`). | Contrastive rules verified in [retrieved prompt snapshot](AGENT_PROMPTS.md); multi-sample regression still needed. |
| **Busy caller early hangup** | Assistant terminated prematurely when caller stated they were busy. | Added conditional busy-caller handling: pause qualification, ask once about callback if safe, never promise a confirmed slot. | Improved manual flow; provider `conversation_consent` selector still omits `deferred` and needs alignment. |
| **Unknown mortgage duration** | Unknown/inapplicable elapsed duration needed a numeric representation. | Defined `-1` sentinel in prompt and normalized `-1 → None` at local persistence boundary. | Verified in retrieved prompt and automated persistence tests. |
| **Call success metric bias** | Valid non-converting closures risked being scored as failures. | Decoupled `Call Successful` from sales conversion (includes no-KPR, rejection, callback, and opt-out). | Confirmed in retrieved evaluation preset; no labeled before/after dataset. |
| **Explicit opt-out & mid-call withdrawal** | Matched **9/9** fields in manual opt-out test; transcript in [`samples/voice_recordings/example1.txt`](../samples/voice_recordings/example1.txt) shows mid-call mind-change ("Gak usah hubungi aku lagi deh") handled politely. | Enforced latest-explicit-decision prompt rule and absolute `opt_out` precedence in ledger, queue cancellation, and routing. | Automated tests confirm suppression survives late webhooks; broader semantic evaluation pending. |

## 2. Application & architecture progression

| Milestone | Key change / finding | Evidence & boundary |
| --- | --- | --- |
| **Phases 1–6 (Core monolith)** | Incremental build from Retell read-only (12 tests) → persistence (16) → worker (19) → webhooks/routing (22) → dashboard (26). | All provider events synthetic; full local reproducibility. |
| **Phase 7 (Mock reliability)** | 200-contact simulation achieved 100 unique completions, 10 bounded retries, 0 consent violations (32 tests, 2.349 s). | Fixture-based; peak active dispatch was 1. |
| **Phase 8 (Concurrency bottleneck)** | Delayed mock (75 ms across 5 threads) exposed serialization because SQLite write lock stayed open during provider execution (33 tests). | Isolated reproduction confirmed bottleneck before refactor. |
| **Phase 9 (Two-phase dispatch)** | Split `claim_attempt` + `commit_send` from external HTTP; added `ambiguous` hold and metadata-based reconciliation (56 tests). | Mock HTTP benchmark measured **5 overlapping requests**, **5 simulated ongoing calls**, **0 duplicates** (7.262 s). Real 5x PSTN concurrency remains unverified. |
| **UI upgrade (Tabler v1.4)** | Rebuilt all 6 read-only dashboard views and macros with locally vendored `@tabler/core@1.4.0` vertical sidebar, KPI cards, datagrids, and status-top review cards (**58 tests**). | Visually verified via headless Chrome on seeded synthetic demo; operator auth remains out of scope. |

---
[Voice Agent Prompts](AGENT_PROMPTS.md) · [Testing Results](TEST_RESULTS.md) · [Voice Samples](../samples/voice_recordings/README.md)
