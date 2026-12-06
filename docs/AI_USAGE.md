# AI Usage

Summary of where AI tools and models are used in **AI Calling Campaign Manager**.

| Area | Tool / Model | What It Does | Boundary |
| --- | --- | --- | --- |
| **Voice Agent (Runtime)** | Retell AI (*Ardi*, Bahasa Indonesia) — `Tell 1` LLM + `ElevenLabs Multilingual v2` | Conducts outbound KPR refinancing calls and extracts 9 structured fields after each call. | Never modifies consent, schedules redials, or places calls on its own. |
| **Development Assistance** | Codex & Antigravity | Helped write and refactor Python modules, migrations, automated tests, dashboard templates, and documentation. | Guided and reviewed under explicit architecture, privacy, and test requirements. |

---
[README](../README.md) · [Voice Agent Prompts](AGENT_PROMPTS.md) · [System Architecture](ARCHITECTURE.md)
