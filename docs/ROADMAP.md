# Development roadmap

- [x] Phase 1. Initialize the Python project, lock dependencies, configure local secrets and document the architecture.
- [x] Phase 2. Implement authenticated read endpoints, a private configuration export, sanitized historical-call output and mocked HTTP tests.
- [ ] Phase 2 verification. Run the authenticated diagnostic with the owner's credentials and historical call ID. Review and preserve the exact prompts from a private configuration export.
- [x] Phase 3. Implement models, migrations and SQLite persistence for contacts, outbound consent, campaigns and attempts.
- [x] Phase 4. Evaluate scheduler options and implement finite mock worker ticks, persistent queue state, daily quota accounting, bounded retries, and consent and calling-window checks.
- [x] Phase 5. Verify Retell webhook signatures, process matched events idempotently, validate extraction, suppress opt-outs, and persist callback and lead review items.
- [ ] Confirm callback times in a review workflow and exercise live webhook delivery with authorized, linked attempts.
- [x] Phase 6. Add a read-only operator dashboard, database-backed metrics, a synthetic demo seed, and reporting tests.
- [ ] Phase 7. Run reliability tests and a simulated 100-contact campaign. Validate telephony and capacity only under separately authorized conditions.
- [ ] Before live dispatch. Add configurable live concurrency, provider rate-limit handling, and reconciliation for ambiguous provider requests. Validate enrollment and dispatch authorization.
- [ ] Phase 8. Prepare reproducible assessment material with sanitized artifacts and verified results.
