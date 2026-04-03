# Issue Knowledge Base

## LONG_MONOLOGUE

- **Label:** Long Monologue
- **Trigger:** WHILE_SPEAKING
- **Threshold:** 45 seconds of continuous user speech
- **Detection:** Timer starts on first consecutive mic segment with no intervening tab segment. Fires at threshold. Haiku LLM judges if monologue was warranted given what PROSPECT last said/asked.
- **Why it matters:** Long monologues lose prospect attention, signal nervousness, and prevent discovery. Top reps speak in short bursts and listen more.
- **Suppression:** Once per monologue. Resets when PROSPECT speaks.
- **LLM judgment:** If the LLM determines the long response was warranted (e.g., prospect asked "walk me through your entire process"), the signal is suppressed silently.
