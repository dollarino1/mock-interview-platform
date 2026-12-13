from interview_core.phases import Phase
from interview_core.tools import INTERVIEWER_TOOLS, PHASE_DONE, REQUIREMENT_REVEALED


def test_tool_names_are_unique_and_schemas_describe_the_args() -> None:
    assert [t.name for t in INTERVIEWER_TOOLS] == ["phase_done", "requirement_revealed"]
    phase = PHASE_DONE.raw_schema()["parameters"]
    assert phase["required"] == ["phase"]
    assert phase["$defs"]["Phase"]["enum"] == [p.value for p in Phase]
    number = REQUIREMENT_REVEALED.raw_schema()["parameters"]["properties"]["number"]
    assert number["type"] == "integer" and number["minimum"] == 1


def test_openai_tool_wraps_the_same_schema() -> None:
    tool = PHASE_DONE.openai_tool()
    assert tool["type"] == "function"
    assert tool["function"]["name"] == "phase_done"
    assert tool["function"].get("parameters") == PHASE_DONE.raw_schema()["parameters"]
