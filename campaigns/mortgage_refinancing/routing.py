def decide_route(fields: dict, *, outbound_consent: bool) -> str:
    if fields.get("opt_out_requested") is True:
        return "suppressed"
    if fields.get("opt_out_requested") is not False:
        return "review"
    conversation_consent = fields.get("conversation_consent")
    if conversation_consent == "denied":
        if fields.get("follow_up_consent") == "granted" or fields.get("callback_requested") is True:
            return "review"
        return "none"
    if fields.get("callback_requested") is True:
        if outbound_consent and conversation_consent in {"granted", "deferred"}:
            return "callback_review"
        return "review"
    if fields.get("has_active_kpr") == "yes" and fields.get("refinancing_interest") == "interested":
        follow_up = fields.get("follow_up_consent")
        if follow_up == "denied":
            return "none"
        if conversation_consent == "granted" and fields.get("callback_requested") is False and follow_up == "granted":
            return "lead_review"
        return "review"
    return "none"
