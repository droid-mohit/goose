import asyncio
import json
import logging
from typing import Optional

import anthropic

from agents.severus.config import MAX_TOKENS, SEVERUS_MODEL, SILENCE_CEILING_S
from agents.severus.prompts import build_system_prompt, load_knowledge_bank


logger = logging.getLogger(__name__)


class Severus:
    """Event-driven AI SDR coach with streaming suggestions."""

    def __init__(
        self,
        queue: asyncio.Queue,
        websocket,
        collector,
        user_speaker: str,
        industry: str,
        knowledge_bank_path: str | None = None,
    ):
        self.queue = queue
        self.websocket = websocket
        self.collector = collector
        self.user_speaker = user_speaker
        self.industry = industry

        self.client = anthropic.AsyncAnthropic()
        kb_content = load_knowledge_bank(knowledge_bank_path)
        self._system_prompt = build_system_prompt(
            user_speaker=user_speaker,
            industry=industry,
            knowledge_bank=kb_content,
        )

        self.conversation_history: list[dict] = []
        self._pending_content: list[dict] = []
        self._generation_task: Optional[asyncio.Task] = None
        self._ceiling_timer: Optional[asyncio.Task] = None
        self._active_stream = None

    async def run(self):
        """Main event loop — consume transcript events from EventBus."""
        logger.info("Severus agent started")
        try:
            while True:
                event = await self.queue.get()
                await self._handle_event(event)
        except asyncio.CancelledError:
            self._cancel_generation()
            logger.info("Severus agent stopped")

    async def _handle_event(self, event: dict):
        """Route event based on source."""
        if "text" not in event:
            return  # speaking-state events have no text
        source = event["source"]
        text = event["text"]

        await self._cancel_generation_async()

        if source == "tab":
            if self._ceiling_timer and not self._ceiling_timer.done():
                self._ceiling_timer.cancel()
                self._ceiling_timer = None
            self._append_transcript("tab", text)
            self._flush_pending_to_history()
            self._generation_task = asyncio.create_task(
                self._trigger_generation()
            )
        elif source == "mic":
            self._append_transcript("mic", text)
            if self._ceiling_timer and not self._ceiling_timer.done():
                self._ceiling_timer.cancel()
            self._ceiling_timer = asyncio.create_task(
                self._ceiling_timer_fire()
            )

    async def _ceiling_timer_fire(self):
        """Fire generation after silence ceiling if no tab commit arrives."""
        try:
            await asyncio.sleep(SILENCE_CEILING_S)
            logger.info("Ceiling timer fired — generating for silence")
            self._flush_pending_to_history()
            self._generation_task = asyncio.create_task(
                self._trigger_generation()
            )
        except asyncio.CancelledError:
            pass

    def _append_transcript(self, source: str, text: str):
        """Add transcript to pending content list."""
        prefix = "[PROSPECT]" if source == "tab" else "[YOU]"
        self._pending_content.append({
            "type": "text",
            "text": f"{prefix} {text}",
        })

    def _flush_pending_to_history(self):
        """Merge pending content into conversation history as a user message.

        Handles Anthropic API alternation constraint: if the last message
        in history is already role=user, merge into it instead of appending.
        """
        if not self._pending_content:
            return
        if self.conversation_history and self.conversation_history[-1]["role"] == "user":
            last = self.conversation_history[-1]
            if isinstance(last["content"], str):
                last["content"] = [{"type": "text", "text": last["content"]}]
            last["content"].extend(self._pending_content)
        else:
            if len(self._pending_content) == 1 and self._pending_content[0]["type"] == "text":
                content = self._pending_content[0]["text"]
            else:
                content = list(self._pending_content)
            self.conversation_history.append({"role": "user", "content": content})
        self._pending_content = []

    async def _trigger_generation(self):
        """Stream a Sonnet response, parse lines, emit WS messages."""
        system = self._system_prompt
        live_parts = [
            f"prospect_speaking={self.collector.prospect_speaking}",
            f"user_speaking={self.collector.user_speaking}",
        ]
        if self.collector.partial_tab_text:
            live_parts.append(
                f'prospect is saying: "{self.collector.partial_tab_text}"'
            )
        system += f"\n\n[LIVE: {', '.join(live_parts)}]"

        text_buffer = ""
        # States: ACTION → SPEECH_PREFIX → SPEECH_STREAMING → DONE
        parsing_state = "ACTION"
        reasoning_buffer = ""
        speech_buffer = ""
        speech_tail = ""
        action = ""

        try:
            async with self.client.messages.stream(
                model=SEVERUS_MODEL,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=self.conversation_history,
            ) as stream:
                self._active_stream = stream
                async for event in stream:
                    if event.type == "content_block_delta":
                        if event.delta.type == "text_delta":
                            chunk = event.delta.text

                            if parsing_state == "ACTION":
                                text_buffer += chunk
                                if "\n" in text_buffer:
                                    line, text_buffer = text_buffer.split("\n", 1)
                                    line = line.strip()
                                    if line.startswith("ACTION:"):
                                        action = line.split(":", 1)[1].strip()
                                        logger.info("Suggestion action: %s", action)
                                        await self._send_ws({
                                            "type": "suggestion_start",
                                            "action": action,
                                        })
                                        parsing_state = "SPEECH_PREFIX"

                            elif parsing_state == "SPEECH_PREFIX":
                                text_buffer += chunk
                                if "SPEECH:" in text_buffer:
                                    _, remainder = text_buffer.split("SPEECH:", 1)
                                    remainder = remainder.lstrip()
                                    if remainder:
                                        speech_buffer += remainder
                                        await self._send_ws({
                                            "type": "suggestion_token",
                                            "token": remainder,
                                        })
                                    text_buffer = ""
                                    parsing_state = "SPEECH_STREAMING"
                                elif "REASONING:" in text_buffer:
                                    _, remainder = text_buffer.split("REASONING:", 1)
                                    reasoning_buffer = remainder.strip()
                                    text_buffer = ""
                                    parsing_state = "DONE"

                            elif parsing_state == "SPEECH_STREAMING":
                                combined = speech_tail + chunk
                                if "REASONING:" in combined:
                                    before, after = combined.split("REASONING:", 1)
                                    new_speech = before[len(speech_tail):]
                                    if new_speech.rstrip("\n "):
                                        speech_buffer += new_speech.rstrip("\n ")
                                        await self._send_ws({
                                            "type": "suggestion_token",
                                            "token": new_speech.rstrip("\n "),
                                        })
                                    reasoning_buffer = after.strip()
                                    speech_tail = ""
                                    parsing_state = "DONE"
                                else:
                                    speech_buffer += chunk
                                    await self._send_ws({
                                        "type": "suggestion_token",
                                        "token": chunk,
                                    })
                                    speech_tail = combined[-10:]

                            elif parsing_state == "DONE":
                                reasoning_buffer += chunk

                self._active_stream = None
                final_message = await stream.get_final_message()

            self.conversation_history.append({
                "role": "assistant",
                "content": final_message.content,
            })

            # Parse INTENT from reasoning/done buffer
            intent_text = reasoning_buffer
            if not action:
                # Fallback: extract from final text if streaming missed it
                intent_text = ""
                for block in final_message.content:
                    if block.type == "text":
                        for line in block.text.split("\n"):
                            line = line.strip()
                            if line.startswith("ACTION:"):
                                action = line.split(":", 1)[1].strip()
                                logger.info("Suggestion action (fallback): %s", action)
                                await self._send_ws({
                                    "type": "suggestion_start",
                                    "action": action,
                                })
                            elif line.startswith("SPEECH:") and action:
                                speech_buffer = line.split(":", 1)[1].strip()
                                if speech_buffer:
                                    await self._send_ws({
                                        "type": "suggestion_token",
                                        "token": speech_buffer,
                                    })
                            elif line.startswith("REASONING:") and action:
                                reasoning_buffer = line.split(":", 1)[1].strip()
                            elif line.startswith("INTENT:") and action:
                                intent_text = line.split(":", 1)[1].strip()
                        break  # only process the first text block

            # Extract intent from text (either reasoning_buffer or fallback)
            intent = ""
            confidence = 0.0
            for src in [intent_text, reasoning_buffer]:
                for iline in src.split("\n"):
                    iline = iline.strip()
                    if iline.startswith("INTENT:"):
                        raw = iline.split(":", 1)[1].strip()
                        # Parse "DEFLECTING (0.8)" or just "DEFLECTING"
                        if "(" in raw:
                            parts = raw.split("(", 1)
                            intent = parts[0].strip()
                            try:
                                confidence = float(parts[1].rstrip(") "))
                            except ValueError:
                                confidence = 0.0
                        else:
                            intent = raw.strip()
                        break
                if intent:
                    break
            if intent:
                # Strip reasoning_buffer to just the reasoning (before INTENT line)
                for iline in reasoning_buffer.split("\n"):
                    if iline.strip().startswith("INTENT:"):
                        reasoning_buffer = reasoning_buffer.split("INTENT:")[0].strip()
                        break
                logger.info("Intent detected: %s (confidence=%.2f)", intent, confidence)
                await self._send_ws({
                    "type": "intent",
                    "intent": intent,
                    "confidence": confidence,
                })

            logger.info("Suggestion done: action=%s, speech=%s", action, speech_buffer.strip())
            await self._send_ws({
                "type": "suggestion_done",
                "reasoning": reasoning_buffer,
            })

        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error(f"Severus generation error: {e}")
            await self._send_ws({"type": "suggestion_cancel"})

    async def _cancel_generation_async(self):
        """Cancel in-flight generation, closing the stream cleanly."""
        if self._generation_task and not self._generation_task.done():
            if self._active_stream:
                try:
                    await self._active_stream.close()
                except Exception:
                    pass
                self._active_stream = None
            self._generation_task.cancel()
            self._generation_task = None
            await self._send_ws({"type": "suggestion_cancel"})

    def _cancel_generation(self):
        """Sync wrapper — schedules async cancellation."""
        if self._generation_task and not self._generation_task.done():
            if self._active_stream:
                try:
                    self._active_stream = None
                except Exception:
                    pass
            self._generation_task.cancel()
            self._generation_task = None
            try:
                asyncio.get_running_loop().create_task(
                    self._send_ws({"type": "suggestion_cancel"})
                )
            except RuntimeError:
                pass

    def _parse_action_line(self, text: str) -> Optional[str]:
        """Parse ACTION: <value> from text. Returns None if incomplete."""
        if "\n" not in text:
            return None
        line = text.split("\n", 1)[0].strip()
        if line.startswith("ACTION:"):
            return line.split(":", 1)[1].strip()
        return None

    async def _send_ws(self, msg: dict):
        """Send a JSON message to the extension via WebSocket."""
        try:
            await self.websocket.send(json.dumps(msg))
        except Exception as e:
            logger.warning(f"WebSocket send failed: {e}")
