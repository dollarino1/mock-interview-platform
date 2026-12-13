"""Interviewer tools: one definition for the live agent and the offline bake-off.

The agent registers these as LiveKit raw-schema tools; the bake-off sends the same schemas to the
provider. Arguments are validated with the Pydantic models below, never used as bare dicts.
"""

from dataclasses import dataclass
from typing import Any

from openai.types.chat import ChatCompletionFunctionToolParam
from openai.types.shared_params import FunctionDefinition
from pydantic import BaseModel, ConfigDict, Field

from interview_core.phases import Phase


class PhaseDoneArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    phase: Phase = Field(
        description="The phase whose goal is met: the current one, from the latest [Phase] message."
    )


class RequirementRevealedArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    number: int = Field(ge=1, description="The number of the hidden requirement you are revealing.")


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args: type[BaseModel]

    def raw_schema(self) -> dict[str, Any]:
        """{"name", "description", "parameters"}: LiveKit's raw_schema and OpenAI's `function`."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.args.model_json_schema(),
        }

    def openai_tool(self) -> ChatCompletionFunctionToolParam:
        return ChatCompletionFunctionToolParam(
            type="function",
            function=FunctionDefinition(
                name=self.name,
                description=self.description,
                parameters=self.args.model_json_schema(),
            ),
        )


PHASE_DONE = ToolSpec(
    name="phase_done",
    description="Call when the goal of the current interview phase has been met, before you speak.",
    args=PhaseDoneArgs,
)
REQUIREMENT_REVEALED = ToolSpec(
    name="requirement_revealed",
    description=(
        "Call when you tell the candidate one of the numbered hidden requirements, in that same "
        "turn and before you speak, so it appears in their Requirements tab."
    ),
    args=RequirementRevealedArgs,
)
INTERVIEWER_TOOLS = (PHASE_DONE, REQUIREMENT_REVEALED)
