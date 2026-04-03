import asyncio
import logging
import time
from typing import Callable, Coroutine, Optional

import anthropic

from agents.minerva.issues import DetectionContext, Issue, IssueDetector, TriggerType
from agents.minerva.tools import format_transcript

logger = logging.getLogger(__name__)

JUDGMENT_PROMPT = """You are analyzing a live sales conversation. The sales rep ({user_speaker}) \
has been speaking continuously for {elapsed:.0f}s.

Review the conversation transcript below. Based on what PROSPECT last \
said or asked, was a response of this length warranted?

Reply with exactly one word: YES or NO."""


BACKCHANNEL_MAX_WORDS = 2   # tab segments with <= this many words are backchannels
MIC_MIN_WORDS = 4           # mic segments with fewer words are likely noise/crosstalk
SUBSTANTIVE_TAB_MIN_WORDS = 8  # tab segments below this don't reset monologue tracking


class LongMonologueDetector(IssueDetector):
    issue = Issue.LONG_MONOLOGUE
    trigger = TriggerType.WHILE_SPEAKING

    def __init__(self, model: str, threshold: float):
        self.model = model
        self.threshold = threshold
        self.state = "IDLE"
        self._monologue_start: float = 0.0
        self._timer_task: Optional[asyncio.Task] = None
        self._signal_callback: Optional[Callable[[Issue], Coroutine]] = None
        self._context_callback: Optional[Callable[[], DetectionContext]] = None
        self.client = anthropic.AsyncAnthropic()

    def set_callbacks(
        self,
        signal_callback: Callable[[Issue], Coroutine],
        context_callback: Callable[[], DetectionContext],
    ):
        """Set callbacks for proactive timer-based signaling.
        Called by MinervaAgent after construction."""
        self._signal_callback = signal_callback
        self._context_callback = context_callback

    @staticmethod
    def _is_backchannel(text: str) -> bool:
        """Short prospect utterances like 'uh', 'mm-hmm', 'yeah' are
        backchannels — they don't represent a real turn change."""
        return len(text.split()) <= BACKCHANNEL_MAX_WORDS

    def _cancel_timer(self):
        if self._timer_task and not self._timer_task.done():
            self._timer_task.cancel()
            self._timer_task = None

    def _start_timer(self):
        """Schedule a timer that fires at exactly threshold seconds."""
        self._cancel_timer()
        self._timer_task = asyncio.ensure_future(self._timer_fire())

    async def _timer_fire(self):
        """Sleep until threshold, then evaluate if still tracking."""
        elapsed_so_far = time.time() - self._monologue_start
        remaining = self.threshold - elapsed_so_far
        if remaining > 0:
            await asyncio.sleep(remaining)

        if self.state != "TRACKING":
            return  # reset happened while sleeping

        context = self._context_callback() if self._context_callback else DetectionContext([], "", "")

        # If the prospect is currently speaking (partial tab text exists),
        # it's not a user monologue — the prospect just hasn't committed yet.
        # Reset to IDLE and let the next tab final handle it.
        if context.prospect_speaking:
            logger.info("LongMonologue: timer fired but prospect is speaking — suppressing, resetting to IDLE")
            self._monologue_start = 0.0
            self.state = "IDLE"
            return

        elapsed = time.time() - self._monologue_start
        self.state = "FIRED"
        logger.info(f"LongMonologue: TRACKING → FIRED (timer fired at {elapsed:.1f}s)")

        warranted = await self._judge_monologue(context, elapsed)
        logger.info(f"LongMonologue: LLM judgment warranted={warranted}")

        if not warranted and self._signal_callback:
            await self._signal_callback(Issue.LONG_MONOLOGUE)

    async def on_event(self, event: dict, context: DetectionContext) -> Optional[Issue]:
        # Handle speaking-state events from VAD
        event_type = event.get("type")
        if event_type in ("speaking_start", "speaking_stop"):
            if event_type == "speaking_start" and event["source"] == "mic" and self.state == "IDLE":
                self.state = "TRACKING"
                self._monologue_start = time.time()
                logger.info("LongMonologue: IDLE → TRACKING (VAD speaking_start)")
                self._start_timer()
            return None

        source = event["source"]

        if source == "tab":
            # While tracking, only substantive prospect speech resets.
            # Short answers and backchannels don't break a monologue.
            if self.state == "TRACKING":
                word_count = len(event["text"].split())
                if word_count < SUBSTANTIVE_TAB_MIN_WORDS:
                    label = "backchannel" if word_count <= BACKCHANNEL_MAX_WORDS else "short response"
                    logger.info(f"LongMonologue: ignoring {label} '{event['text']}' (staying TRACKING)")
                    return None
            prev_state = self.state
            self._cancel_timer()
            self.state = "IDLE"
            self._monologue_start = 0.0
            if prev_state != "IDLE":
                logger.info(f"LongMonologue: {prev_state} → IDLE (tab segment reset)")
            return None

        # source == "mic"
        # Ignore very short mic segments — likely noise or crosstalk, not real speech
        if len(event["text"].split()) < MIC_MIN_WORDS:
            # If already TRACKING from VAD speaking_start, short FINAL means noise — reset
            if self.state == "TRACKING":
                self._cancel_timer()
                self.state = "IDLE"
                self._monologue_start = 0.0
                logger.info(f"LongMonologue: TRACKING → IDLE (short mic FINAL '{event['text']}' — VAD noise)")
                return None
            logger.info(f"LongMonologue: ignoring short mic segment '{event['text']}' ({len(event['text'].split())} words)")
            return None

        if self.state == "FIRED":
            logger.debug("LongMonologue: mic event ignored (FIRED, suppressed)")
            return None  # suppressed until PROSPECT speaks

        if self.state == "IDLE":
            self.state = "TRACKING"
            self._monologue_start = time.time()
            logger.info("LongMonologue: IDLE → TRACKING (monologue started)")
            self._start_timer()
            return None

        # state == "TRACKING" — timer handles threshold, nothing to do here
        return None

    async def _judge_monologue(self, context: DetectionContext, elapsed: float) -> bool:
        """Call Haiku to judge if the long monologue was warranted.
        Returns True if warranted (suppress), False if not (fire signal)."""
        transcript_text = format_transcript(
            context.transcript_log, context.user_speaker
        )
        if not transcript_text:
            return True  # no transcript, can't judge — suppress

        system = JUDGMENT_PROMPT.format(
            user_speaker=context.user_speaker, elapsed=elapsed
        )

        try:
            logger.info(f"LongMonologue: calling Haiku for judgment (elapsed={elapsed:.0f}s)")
            response = await self.client.messages.create(
                model=self.model,
                max_tokens=10,
                system=system,
                messages=[{"role": "user", "content": transcript_text}],
            )
            answer = response.content[0].text.strip().upper()
            logger.info(f"LongMonologue: Haiku answered '{answer}'")
            return answer == "YES"

        except (anthropic.RateLimitError, anthropic.APIError) as e:
            logger.warning(f"LongMonologue: judgment failed (suppressing): {e}")
            return True  # fail silent — don't distract user
        except Exception as e:
            logger.error(f"LongMonologue: judgment error (suppressing): {e}")
            return True

    def reset(self):
        self._cancel_timer()
        self.state = "IDLE"
        self._monologue_start = 0.0
