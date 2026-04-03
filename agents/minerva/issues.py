from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class TriggerType(Enum):
    WHILE_SPEAKING = "while_speaking"
    AFTER_SPEAKING = "after_speaking"


class Issue(Enum):
    LONG_MONOLOGUE = "Long Monologue"


@dataclass
class DetectionContext:
    transcript_log: list
    user_speaker: str
    industry: str
    prospect_speaking: bool = False
    user_speaking: bool = False


class IssueDetector(ABC):
    issue: Issue
    trigger: TriggerType

    @abstractmethod
    async def on_event(self, event: dict, context: DetectionContext) -> Optional[Issue]:
        ...

    @abstractmethod
    def reset(self):
        ...
