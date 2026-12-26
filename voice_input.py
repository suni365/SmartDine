"""Voice drafts are optional user input, never an automatic AI request."""
import re


def voice_draft(event, previous_event_id):
    """Accept each bounded, new transcript once; leave existing drafts alone otherwise."""
    if not isinstance(event, dict):
        return None
    event_id = event.get("id")
    transcript = event.get("transcript")
    if not isinstance(event_id, str) or not re.fullmatch(r"[a-z0-9-]{1,64}", event_id):
        return None
    if event_id == previous_event_id or not isinstance(transcript, str):
        return None
    transcript = transcript.strip()
    if not transcript or len(transcript) > 600:
        return None
    return event_id, transcript


def should_submit_voice(event, draft, consent, conversation_enabled):
    """Only a fresh transcript explicitly recorded in conversation mode may spend quota."""
    return bool(draft and consent and conversation_enabled and isinstance(event, dict)
                and event.get("mode") == "conversation")
