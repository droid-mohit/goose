from agents.severus.tools import INTENT_VALUES

EXPECTED_INTENTS = [
    "INTERESTED", "ASKING_QUESTIONS", "SHARING_PAIN", "COMPARING", "READY_TO_COMMIT",
    "BUDGET_OBJECTION", "TIMING_OBJECTION", "AUTHORITY_OBJECTION", "NEED_OBJECTION",
    "TRUST_OBJECTION", "WRONG_ICP",
    "SMALL_TALK", "PROVIDING_CONTEXT", "CONFUSED", "DEFLECTING", "WRAPPING_UP",
]


def test_intent_values_matches_spec():
    assert INTENT_VALUES == EXPECTED_INTENTS


def test_intent_values_are_all_uppercase():
    for v in INTENT_VALUES:
        assert v == v.upper()
