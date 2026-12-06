# Development roadmap

- [x] Phase 1. Initialize the Python project, lock dependencies, configure local secrets and document the architecture.
- [x] Phase 2. Implement authenticated read endpoints, a private configuration export, sanitized historical-call output and mocked HTTP tests.
- [x] Verify authenticated read-only access to the existing Retell agent and an ended historical browser call.
- [x] Recover exact prompts with a read-only configuration export and include the reviewed prompt text in the local submission package.
- [x] Phase 3. Implement models, migrations and SQLite persistence for contacts, outbound consent, campaigns and attempts.
- [x] Phase 4. Evaluate scheduler options and implement finite mock worker ticks, persistent queue state, daily quota accounting, bounded retries, and consent and calling-window checks.
- [x] Phase 5. Verify Retell webhook signatures, process matched events idempotently, validate extraction, suppress opt-outs, and persist callback and lead review items.
- [ ] Confirm callback times in a review workflow and exercise live webhook delivery with authorized, linked attempts.
- [x] Phase 6. Add a read-only operator dashboard, database-backed metrics, a synthetic demo seed, and reporting tests.
- [x] Phase 7. Run the reliability suite and a 200-contact simulation with a 100-unique-contact daily cap. Record the measured mock results and outstanding live verification.
- [x] Phase 8. Prepare the local assessment draft, audit the live-dispatch gap, verify isolated reproduction, and review public-facing evidence.
- [ ] Confirm anonymous repository access and publish the reviewed submission commit after owner approval.
- [x] Phase 9. Implement opt-in, allowlisted Retell dispatch and SQLite reservations. Validate overlapping requests, call lifecycle, recovery, and daily quota using mocked HTTP.
- [x] Consolidate current assessment documentation and retain reference runs separately. [Canonical test results](TEST_RESULTS.md)
- [ ] Obtain separate authorization for a phone pilot and verify provisioned numbers, approved agent, signed webhook delivery, and provider-side concurrency.
