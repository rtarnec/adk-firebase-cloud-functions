"""
agents/catalogue.py — Agent registry with dynamic prompts from Firestore.

Instructions (prompts) are loaded from Firestore at runtime.
DEFAULT_INSTRUCTIONS serve as fallback when no prompt exists in Firestore.

Flow:
  1. run_agent() calls get_agent_with_prompt(agent_name, prompt_service)
  2. PromptService retrieves the active instruction from Firestore
  3. If absent → fallback to DEFAULT_INSTRUCTIONS[agent_name]
  4. The pipeline agent is built on-the-fly with the current instruction
"""

from agents.fog_agents import build_fog_pipeline
from services.prompt_service import PromptService


# ------------------------------------------------------------------
# Default prompts (hardcoded) — used as fallback
# ------------------------------------------------------------------

DEFAULT_INSTRUCTIONS: dict[str, str] = {
    "fog_loop_pipeline": """You are a professional writer.
Write a structured and engaging text on the topic requested by the user.
The text should be between 200 and 400 words.

If you receive readability feedback (Fog Index out of target),
rewrite the text following the recommendations.
Keep the same topic and general structure,
but adjust sentence complexity and vocabulary.
Return ONLY the rewritten text, without any commentary.""",
}


# ------------------------------------------------------------------
# Static agent configuration
# ------------------------------------------------------------------

AGENT_CONFIGS: dict[str, dict] = {
    "fog_loop_pipeline": {
        "type": "pipeline",
    },
}


# ------------------------------------------------------------------
# Factory: builds the pipeline agent with the Firestore instruction
# ------------------------------------------------------------------

async def get_agent_with_prompt(
    agent_name: str,
    prompt_service: PromptService,
):
    """
    Build the fog pipeline agent by injecting the active instruction
    from Firestore. Falls back to DEFAULT_INSTRUCTIONS if no prompt
    exists in the database.

    Called on every invocation — intentionally not cached so that
    prompt changes are picked up immediately.
    """
    if agent_name not in AGENT_CONFIGS:
        available = list(AGENT_CONFIGS.keys())
        raise ValueError(
            f"Unknown agent '{agent_name}'. Available: {available}"
        )

    instruction = await prompt_service.get_active_instruction(
        agent_name=agent_name,
        fallback_instruction=DEFAULT_INSTRUCTIONS.get(agent_name),
    )

    if agent_name == "fog_loop_pipeline":
        return build_fog_pipeline(instruction)

    raise ValueError(f"Agent '{agent_name}' not implemented.")


def list_available_agents() -> list[str]:
    return list(AGENT_CONFIGS.keys())
