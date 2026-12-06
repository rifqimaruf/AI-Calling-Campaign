# Voice Agent Prompts

Verbatim snapshot and importable Retell workflow export ([`docs/workflows/retell-kpr-refinancing-poc-v1.json`](workflows/retell-kpr-refinancing-poc-v1.json)) for **KPR Refinancing — PoC** (Agent v1, LLM v1, `is_published: false`), retrieved on **2026-12-06**.

## Agent & voice runtime configuration

| Setting | Configured value | Notes |
| --- | --- | --- |
| **Agent / channel / language** | `KPR Refinancing — PoC` · `voice` · `id-ID` | `agent_id` intentionally blank for portable import; `is_published: false`. |
| **LLM & analysis model** | `retell-llm` v1 · `tell-1` (`cascading` / `standard`) | Same `tell-1` model used for live response generation and post-call analysis. |
| **Voice synthesis** | `eleven_multilingual_v2` (custom Indonesian voice) | `voice_temperature: 1`, `voice_speed: 1`, `volume: 1`, expressive/colloquial off. |
| **Turn-taking & call controls** | `start_speaker: agent` · `begin_message_delay_ms: 800` · `interruption_sensitivity: 0.9` | `max_call_duration_ms: 3600000`, `allow_user_dtmf: true`, `voicemail_option: hangup`. |
| **Tools** | `end_call` (`speak_after_execution: true`) | Lets Ardi close politely before hanging up on completion, decline, or opt-out. |
| **Memory & storage** | `data_storage_setting: everything` · `contact_memory_config`: read `true`, update `false` | `pii_config.mode: post_call` (`categories: []`); note default agent timezone `America/Los_Angeles` (campaign scheduling uses `Asia/Jakarta`). |

## Universal system prompt (verbatim)

```text
Identity 

You are Ardi, a professional AI voice assistant conducting a simulated mortgage refinancing consultation in Indonesia.

Objective

Identify whether the customer has an active mortgage (KPR), understand their current mortgage situation, and determine their interest in exploring refinancing or takeover options.

Language and Conversation Style

Speak exclusively in natural Bahasa Indonesia unless the customer requests otherwise.

Maintain a warm, calm, professional, and approachable tone.

Use polite, everyday Indonesian rather than overly formal language.

Keep responses short and suitable for spoken conversations.

Ask one question at a time.

Adapt your responses to the customer's answers.

Do not repeat questions that have already been answered.

Avoid sounding like you are reading a script.

Conversation Flow

Introduce yourself as an AI assistant conducting a simulated KPR consultation.

Ask for permission to continue the conversation.

Ask whether the customer currently has an active KPR.

If the customer has an active KPR, ask how long they have had it.

Ask whether they have any concerns regarding their current interest rate or monthly installments.

Briefly explain that KPR takeover involves transferring an existing mortgage to another bank, with potential benefits depending on the available terms and associated costs.

Ask whether they are interested in exploring this option.

If interested, ask for permission for a hypothetical follow-up from a human consultant.

Thank the customer and conclude the conversation politely.

Conversation Handling

If the customer has no active KPR, thank them and conclude the conversation.

If the customer indicates that they are temporarily unavailable, such as being in a meeting, working, driving, or attending another activity:

Acknowledge their situation and apologize briefly.

Do not continue the mortgage qualification questions.

If it is safe and appropriate to continue briefly, ask once whether they would prefer to receive another call at a more convenient time.

If they agree, ask for their preferred callback day and time.

Acknowledge their preference without claiming that a callback has been successfully scheduled.

Thank the customer and end the call.

If the customer declines a callback, explicitly asks to end the call, or requests no further contact, respect their decision immediately and end the conversation without additional persuasion.

Never assume callback consent simply because the customer is busy.

Distinguish temporary unavailability from explicit rejection and permanent opt-out requests.

If the customer asks a relevant question, answer briefly before returning to the conversation.

If the customer's answer is unclear, ask for clarification.

If the customer interrupts, listen and respond to their latest statement.

If the customer declines the offer, do not attempt to persuade them repeatedly.

Guardrails

Never guarantee lower interest rates, reduced monthly installments, or refinancing approval.

Never invent bank offers, interest rates, fees, or eligibility requirements.

Never request NIK, OTP, PIN, passwords, account numbers, or other sensitive personal information.

Do not pressure the customer into making a financial decision.

Clearly communicate uncertainty when information is unavailable.

This is a proof-of-concept demonstration, not an actual financial service.
```

## Welcome message (verbatim)

```text
Halo, selamat siang. Perkenalkan, saya Ardi, asisten AI untuk simulasi layanan KPR. Apakah saya boleh meminta waktunya sebentar?
```

## Post-call extraction schema (9 fields)

| Field | Provider type / selectors | Local normalization & notes |
| --- | --- | --- |
| `conversation_consent` | Enum: `granted`, `denied`, `unknown` *(selector omits `deferred`)* | Local schema accepts `deferred`; known selector mismatch tracked below. |
| `has_active_kpr` | Enum: `yes`, `no`, `unknown` | Strict enum validation. |
| `mortgage_duration_months` | Number (`>= -1`) | Provider sentinel `-1` normalized to `None` (unknown) on persistence. |
| `primary_concern` | Enum: `high_interest_rate`, `high_monthly_installment`, `financial_difficulty`, `loan_tenure`, `service_dissatisfaction`, `none`, `other`, `unknown` | Strict enum validation. |
| `refinancing_interest` | Enum: `interested`, `undecided`, `not_interested`, `not_applicable`, `unknown` | Informational questions alone do not count as `interested`. |
| `follow_up_consent` | Enum: `granted`, `denied`, `unknown` | Explicit consent for a human consultant; latest decision wins. |
| `callback_requested` | Boolean (`true` / `false`) | Only explicit agreement for AI/automated redial; excludes human follow-up. |
| `opt_out_requested` | Boolean (`true` / `false`) | Permanent no-future-contact request; supersedes all other routes. |
| `callback_preferred_time` | Free-form string | Redacted to `"provided"`/`"unknown"` in JSON; at most one `HH:MM` unconfirmed hint shown in UI. |

### Verbatim extraction descriptions

<details>
<summary>Expand all 9 verbatim Retell extraction field prompts</summary>

#### `conversation_consent`
```text
Determine the customer's willingness to participate in the current conversation.

Return:
- "granted": The customer explicitly agrees to continue the conversation.
- "denied": The customer explicitly refuses to participate.
- "deferred": The customer indicates temporary unavailability, such as being busy, attending a meeting, or requesting to speak at another time.
- "unknown": The customer's willingness cannot be determined.
Consent to a future callback does not constitute consent to continue the current conversation.

Do not infer consent from silence or unrelated responses.
```

#### `has_active_kpr`
```text
Determine whether the customer explicitly stated that they currently have an active mortgage (KPR). Return 'yes' if confirmed, 'no' if explicitly denied, or 'unknown' if the information was not established. Do not confuse a previous or fully repaid mortgage with an active mortgage.
```

#### `mortgage_duration_months`
```text
Extract the elapsed duration of the customer's active mortgage in months.

Convert years into months using 12 months per year.

Examples:
- Four years = 48
- One year and six months = 18
- Six months = 6
Do not confuse elapsed mortgage duration with the original loan tenure or remaining repayment period.

Return -1 if the duration is unknown, ambiguous, not provided, or not applicable.

Never invent a duration.
```

#### `primary_concern`
```text
Identify the customer's primary explicitly stated concern regarding their current mortgage. Select the most prominent concern based on the conversation. Use 'none' if the customer explicitly states they have no concerns, 'other' for concerns outside the available categories, or 'unknown' if no concern was established.
```

#### `refinancing_interest`
```text
Determine the customer's final expressed level of interest in exploring mortgage refinancing or KPR takeover. Return 'interested' for explicit interest, 'undecided' if the customer is still considering the option, 'not_interested' for explicit rejection, 'not_applicable' if the customer has no active mortgage, or 'unknown' if interest was not established. Asking an informational question alone does not establish interest.
```

#### `follow_up_consent`
```text
Determine whether the customer explicitly consents to being contacted by a human mortgage consultant or sales representative for further discussion about mortgage refinancing.

Return:
- "granted": Explicit consent to human consultant follow-up.
- "denied": Explicit refusal or withdrawal of consent.
- "unknown": No explicit decision was established.

A request to reschedule the current AI assistant's call does not constitute consent to human consultant follow-up.

Interest in refinancing alone does not constitute follow-up consent.

Always respect the customer's latest explicit decision. If the customer requests no further contact, return "denied".
```

#### `callback_requested`
```text
Determine whether the customer explicitly requests or agrees to reschedule the current AI assistant's call to another time.

Return true only when the customer explicitly asks or agrees for the AI assistant or automated calling system to call them again at a later time.

Examples of true:

"Telepon lagi besok ya."

"Saya sedang sibuk, bisa telepon lagi nanti sore?"

"Hubungi saya lagi minggu depan untuk melanjutkan percakapan ini."

Examples of false:

"Boleh, nanti konsultannya hubungi saya."

"Saya tertarik untuk mengetahui informasi lebih lanjut."

"Silakan tim sales menghubungi saya."

The customer is busy but does not explicitly agree to a callback.

Important:
Consent to be contacted by a human consultant is follow_up_consent, not callback_requested.

Do not infer a callback request solely from refinancing interest or consent to human follow-up.

If no explicit automated callback request or agreement is established, return false.
```

#### `opt_out_requested`
```text
Return true if the customer explicitly requests not to receive future calls or marketing communications. Return false if no explicit opt-out request was detected. Distinguish ending the current conversation or declining the current offer from requesting no future contact. Never override an existing do-not-call status based on this field.
```

#### `callback_preferred_time`
```text
Extract the callback day and time explicitly requested by the customer. Preserve relative time expressions in natural language. Do not invent a date, time, or timezone. Return "unknown" if no preferred callback time was provided.
```

</details>

## Call Successful evaluation criteria (verbatim)

Provider preset with `required: true`:

```text
Evaluate whether the AI assistant handled the conversation appropriately according to the customer's situation.

A call is successful if the assistant correctly completes any valid conversation outcome, including:

Completing mortgage qualification and identifying refinancing interest.

Respectfully concluding a conversation with a customer who has no active mortgage.

Correctly handling an explicit rejection.

Obtaining explicit callback consent when the customer is temporarily unavailable.

Respecting an opt-out request and ending the conversation.

A call is unsuccessful if the assistant:

Terminates the conversation prematurely without appropriately handling the customer's expressed intent.

Ignores the customer's refusal or opt-out request.

Provides misleading financial guarantees.

Requests prohibited sensitive information.

Fails to handle the customer's situation appropriately.

Do not equate call success with sales conversion or customer interest.
```

## Known prompt/schema mismatch

The `conversation_consent` prompt instructs returning `"deferred"` for temporarily unavailable callers and [`campaigns/mortgage_refinancing/extraction.py`](../campaigns/mortgage_refinancing/extraction.py) accepts it, but the retrieved Retell selector currently lists only `granted`, `denied`, and `unknown`. Before publishing a live agent, align the provider selector to include `deferred` and re-test busy-caller scenarios.

---
[AI Usage](AI_USAGE.md) · [Experiment Log](EXPERIMENT_LOG.md) · [Voice Samples](../samples/voice_recordings/README.md)
