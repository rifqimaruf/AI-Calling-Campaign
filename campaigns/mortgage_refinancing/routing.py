def decide_route(fields: dict, *, outbound_consent: bool) -> str:
    if fields.get("opt_out_requested") is True:
        return "suppressed"
    if fields.get("opt_out_requested") is not False:
        return "review"
    conversation_consent = fields.get("conversation_consent")
    if conversation_consent == "denied":
        return "none"
    if fields.get("callback_requested") is True:
        if outbound_consent and conversation_consent in {"granted", "deferred"}:
            return "callback_review"
        return "review"
    if (
        conversation_consent == "granted"
        and fields.get("callback_requested") is False
        and fields.get("has_active_kpr") == "yes"
        and fields.get("refinancing_interest") == "interested"
        and fields.get("follow_up_consent") == "granted"
    ):
        return "lead_review"
    return "none"
