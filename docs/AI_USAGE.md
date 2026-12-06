# AI usage and implementation decisions

## Tools and responsibilities

- **Retell AI** hosts the Indonesian mortgage-qualification agent and produces structured post-call extraction. The retrieved candidate uses Tell 1 for the response engine and post-call analysis, with a custom voice configured for ElevenLabs Multilingual v2 (`eleven_multilingual_v2`). The provider snapshot identifies the current configuration. Earlier browser sessions lack enough versioned evidence to attribute each one to a particular voice model. [ElevenLabs model reference](https://elevenlabs.io/docs/overview/models)
- **Codex** assisted with software implementation, test development, diagnosis, and documentation. The owner defined the business task, researched and configured the voice workflow, ran browser experiments, supplied observed outcomes, and reviewed the architecture, safety boundaries, and release evidence. The repository reflects an AI-assisted engineering process.

## Design and verification

1. **Scope the conversation.** State the simulated role and ask permission before qualifying the mortgage. Use Indonesian suited to a phone conversation and ask one question at a time. Financial guardrails prohibit invented offers, approval guarantees, and requests for sensitive identifiers or credentials.
2. **Design for ambiguity.** Contrast examples of an AI callback with human follow-up. Allow qualified outcomes such as a rejection or respected opt-out to count as successful conversation handling. Treat missing or ambiguous answers explicitly.
3. **Constrain extraction.** Use enums for categorical signals, booleans for explicit requests, and a numeric duration. Keep the provider's duration sentinel at the boundary and normalize it to unknown when persisting analysis. The current provider selector mismatch for `deferred` is documented openly.
4. **Keep decisions deterministic.** AI extraction is probabilistic. The application checks actual outbound eligibility against its consent ledger and applies coded routing, suppression, quota, and retry rules. Callback times and human follow-up candidates are review items.
5. **Test the implementation separately.** Unit, integration, migration, and concurrency tests cover queue safety, policy outcomes, reporting, and mocked provider HTTP behavior. The read-only diagnostic confirms schema conformance for a historical call. Manual browser experiments provide qualitative evidence, and a broader labeled set is still needed for semantic accuracy.

[Exact prompts and selectors](AGENT_PROMPTS.md) · [Experiment history](EXPERIMENT_LOG.md) · [Validation evidence](TEST_RESULTS.md)
