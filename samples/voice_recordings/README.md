# Voice Test Recordings & Transcripts

Qualitative browser-test artifacts from manual Retell voice-agent sessions (persona **Ardi**, Bahasa Indonesia KPR refinancing simulation). These files are kept separate from application source code and excluded from Docker/Cloud Run demo images via [`.dockerignore`](../../.dockerignore) and [`.gcloudignore`](../../.gcloudignore).

## Contents

| File | Format / Specs | Size | Notes |
| --- | --- | --- | --- |
| [`audio1.wav`](audio1.wav) | WAV · 24 kHz · Mono · 16-bit PCM · **78.70 s** | 3.78 MB | Browser voice-test recording (sample 1). |
| [`audio2.wav`](audio2.wav) | WAV · 24 kHz · Mono · 16-bit PCM · **24.94 s** | 1.20 MB | Browser voice-test recording (sample 2). |
| [`example1.txt`](example1.txt) | UTF-8 text transcript (11 turns) | 1.0 KB | Indonesian conversation showing active KPR (2 years), initial follow-up agreement, mid-call consent withdrawal / opt-out, and polite close. |
| [`example2.txt`](example2.txt) | UTF-8 text transcript (11 turns) | 1.0 KB | Duplicate copy of `example1.txt` as provided in the working tree. |

## Scope boundary

These samples illustrate conversational tone and consent-withdrawal handling during manual browser evaluation. They are **not** used by automated tests, do **not** represent live PSTN telephony, and do **not** substitute for a larger labeled dataset for semantic extraction benchmarking. See [`docs/EXPERIMENT_LOG.md`](../../docs/EXPERIMENT_LOG.md) and [`docs/LIMITATIONS.md`](../../docs/LIMITATIONS.md).
