def format_transcript(transcript_log: list, user_speaker: str) -> str:
    """Format transcript with PROSPECT label for Minerva's LLM calls."""
    lines = []
    for entry in transcript_log:
        if entry["source"] == "mic":
            label = f"{user_speaker} (YOU)"
        else:
            label = "PROSPECT"
        lines.append(f"{label}: {entry['text']}")
    return "\n".join(lines)
