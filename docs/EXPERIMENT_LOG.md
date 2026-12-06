# Experiment log

## Owner-reported browser voice experiments

These were manual conversations with the Retell agent in the browser. Exact historical prompts, audio files, and transcripts are unavailable. Scores and field counts are preliminary observations.

| Problem or hypothesis | Observed evidence | Change | Actual result and uncertainty |
| --- | --- | --- | --- |
| Indonesian voice quality | Initial subjective rating was 4/5. Audio artifacts were reported during early testing. | Voice model settings were adjusted. | The owner reported subjective improvement. A controlled comparison and the root cause are unavailable. |
| Female voice and intermittent audio | The available records do not identify a female-voice configuration, a labeled sample, or an attributable audio failure. | No change can be tied to that experiment from the available records. | No result is claimed for the female voice or for the source of the intermittency. |
| Happy-path extraction | The initial happy-path extraction matched 7/8 fields. | Continued iterating on the extraction descriptions. | The initial count is a single case. It does not establish a general accuracy rate. |
| Human follow-up classified as an automated callback | Agreement to be contacted by a consultant was marked as a callback request. Both signals refer to later contact, but authorize different actions. | Added examples contrasting automated rescheduling with human follow-up, and instructions against inferring either from interest alone. | The current agent snapshot confirms the contrastive instructions. An independently scored regression set is unavailable. |
| Busy customer call terminated prematurely | The assistant ended early when a customer said they were busy. | Added conditional handling to acknowledge unavailability, ask once about a callback when appropriate, and avoid promising a scheduled call. | Handling improved in manual observations. The retrieved provider selector still omits `deferred`, so busy-customer extraction coverage needs targeted testing. |
| Unknown mortgage duration | Unknown or inapplicable duration was returned as `-1`. | Defined the sentinel in the extraction description and normalized it to unknown for persistence. | The retrieved prompt and automated persistence regression confirm the handling. No semantic coverage is claimed outside tested examples. |
| Call success measured the wrong outcome | Valid conversation endings had to be recognized independently of a conversion. | Updated evaluation to include no active mortgage, rejection, a handled callback, and opt-out as valid outcomes. | The retrieved evaluation confirms the intended criteria. There is no independently scored before-and-after comparison. |
| Explicit opt-out | The manual case matched 9/9 extracted fields. | Kept an explicit opt-out field and priority in the application. | One reported case matched. Synthetic tests separately verify suppression and queued-work cancellation. |
| Consent withdrawal | The browser test detected opt-out and withdrawal of human follow-up permission. | Retained the latest explicit decision in the extraction instructions and gave opt-out priority in routing. | Browser evidence is preliminary. Automated regressions confirm suppression survives late events. |

The owner identified the candidate as KPR Refinancing — PoC, persona Ardi, with Indonesian language, Tell 1 and a custom Indonesian male voice. The read-only snapshot captured the exact current prompts and their selector mismatch. [Current agent prompts](AGENT_PROMPTS.md)

## Application and provider checks

| Check | Actual result | Boundary |
| --- | --- | --- |
| Phase 1–6 test progression | 12 tests at initial read-only integration, 16 after persistence, 19 after the worker, 22 after webhook routing, and 26 after dashboard coverage | All provider events used in automated tests were synthetic |
| Local dashboard demo | Seven mock completions and two queued attempts from the seeded database. The desktop and mobile views were inspected in Edge. | This is the small dashboard seed, separate from the 200-contact reliability run |
| Phase 7 reliability run | 32 tests passed. A 200-contact simulation reached 100 unique mock completions and zero provider connections. | Fixture-based outcomes with aggregate evidence; runtime measures local application work |
| Authenticated Retell retrieval | Agent version 1 and one associated ended browser call were retrieved. All nine custom fields passed local schema validation. | One historical record; semantic accuracy, live delivery and new call creation were outside the check |
| Phase 8 delayed mock comparison | Five threads reached a shared start barrier. With a 75 ms delay inside the mock provider, all five dispatches completed and peak active dispatch remained one. | The worker held SQLite's write transaction during mock dispatch in that version. |
| Phase 8 isolated reproduction | Dependencies synchronized, migrations applied, 33 tests passed, and six dashboard pages returned HTTP 200. A new simulation reproduced prior counts in 2.278 seconds. | Independent execution in a fresh environment without Retell credentials |
| Phase 9 transaction boundary change | The serialization observed in Phase 8 held across provider processing. Claims and authorization were split from HTTP execution. The outbound mock benchmark then measured five overlapping HTTP requests and five separately measured ongoing simulated calls. | This validates the tested local behavior. Five real concurrent calls remain unverified. |
| Ambiguous outbound timeout | A mocked response disappeared after the create request. The worker preserved the reservation and reconciled by dispatch metadata. An empty lookup kept the slot occupied. A later matching result resolved it without a second create request. | Regressions cover the synthetic failure; delayed live-provider evidence remains unverified. |

[Current test results](TEST_RESULTS.md) · [Historical Phase 7–8 report](VALIDATION_REPORT.md) · [Phase 9 reference report](PHASE_9_VALIDATION.md)
