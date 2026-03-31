"""
agents/fog_agents.py — LoopAgent pipeline for Gunning Fog Index control.

Architecture:
    SequentialAgent("fog_loop_pipeline")
        └── LoopAgent("fog_review_loop", max_iterations=5)
                ├── writer_agent        (LlmAgent — writes/rewrites text)
                ├── fog_checker         (BaseAgent — computes Fog Index via textstat)
                └── fog_evaluator       (BaseAgent — decides: escalate or continue)

Flow:
    1. writer_agent writes a text (or rewrites if state["fog_feedback"] exists)
    2. after_agent callback saves the output to state["draft_text"]
    3. fog_checker reads state["draft_text"], calls textstat, writes state["fog_result"]
    4. fog_evaluator reads state["fog_result"]:
       - If in_range → escalate (breaks the loop)
       - Otherwise → writes state["fog_feedback"] to guide rewriting
    5. Back to step 1 (max 5 iterations)
"""

import json
from typing import AsyncGenerator

from google.adk.agents import BaseAgent, LlmAgent, LoopAgent, SequentialAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.agents.callback_context import CallbackContext
from google.adk.events import Event, EventActions
from google.adk.tools import FunctionTool
from google.genai import types as genai_types

from agents.fog_tools import check_fog_index


# ------------------------------------------------------------------
# Callback: saves the writer output to state["draft_text"]
# ------------------------------------------------------------------

def _save_draft_callback(callback_context: CallbackContext, **kwargs) -> None:
    """Save the agent's last text output to state['draft_text']."""
    for event in reversed(callback_context.session.events):
        if (event.author == callback_context.agent_name
                and event.content and event.content.parts):
            text = event.content.parts[0].text
            if text:
                callback_context.state["draft_text"] = text
                return


# ------------------------------------------------------------------
# FogChecker: LLM-free BaseAgent — calls textstat
# ------------------------------------------------------------------

class FogChecker(BaseAgent):
    """Reads state['draft_text'], computes the Gunning Fog Index, writes state['fog_result']."""

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        draft = ctx.session.state.get("draft_text", "")
        if not draft:
            yield Event(
                author=self.name,
                content=genai_types.Content(
                    role="model",
                    parts=[genai_types.Part(text="No draft to analyze.")],
                ),
            )
            return

        result = check_fog_index(draft)
        ctx.session.state["fog_result"] = result

        # Iteration history for the frontend
        history = ctx.session.state.get("fog_history", [])
        iteration = len(history) + 1
        history.append({
            "iteration": iteration,
            "fog_index": result["fog_index"],
            "in_range": result["in_range"],
            "hint": result.get("hint", ""),
        })
        ctx.session.state["fog_history"] = history

        yield Event(
            author=self.name,
            content=genai_types.Content(
                role="model",
                parts=[genai_types.Part(text=json.dumps(result, ensure_ascii=False))],
            ),
            actions=EventActions(state_delta={
                "fog_result": result,
                "fog_history": history,
            }),
        )


# ------------------------------------------------------------------
# FogEvaluator: LLM-free BaseAgent — decides escalate or feedback
# ------------------------------------------------------------------

class FogEvaluator(BaseAgent):
    """
    Reads state['fog_result']:
      - If in_range == True  → escalate (breaks the loop)
      - Otherwise            → writes state['fog_feedback'] with the hint
    """

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        fog_result = ctx.session.state.get("fog_result", {})
        in_range = fog_result.get("in_range", False)
        hint = fog_result.get("hint", "")
        fog_index = fog_result.get("fog_index", 0)

        if in_range:
            # Fog Index within target — break the loop
            ctx.session.state["fog_feedback"] = ""
            yield Event(
                author=self.name,
                content=genai_types.Content(
                    role="model",
                    parts=[genai_types.Part(
                        text=f"✓ Fog Index = {fog_index} — within target (12-14). Text validated."
                    )],
                ),
                actions=EventActions(escalate=True, state_delta={"fog_feedback": ""}),
            )
        else:
            # Out of target — provide feedback to the writer for the next iteration
            ctx.session.state["fog_feedback"] = hint
            yield Event(
                author=self.name,
                content=genai_types.Content(
                    role="model",
                    parts=[genai_types.Part(
                        text=f"✗ {hint} Rewrite requested (next iteration)."
                    )],
                ),
                actions=EventActions(state_delta={"fog_feedback": hint}),
            )


# ------------------------------------------------------------------
# Factory: builds the complete pipeline
# ------------------------------------------------------------------

def build_fog_pipeline(instruction: str) -> SequentialAgent:
    """
    Build the SequentialAgent containing the fog LoopAgent.

    Args:
        instruction: The writer_agent prompt (loaded from Firestore or fallback).

    Returns:
        A SequentialAgent ready to be passed to the Runner.
    """
    writer = LlmAgent(
        name="fog_writer",
        model="gemini-2.5-flash",
        instruction=instruction,
        generate_content_config=genai_types.GenerateContentConfig(temperature=0.7),
        after_agent_callback=_save_draft_callback,
    )

    fog_checker = FogChecker(name="fog_checker")
    fog_evaluator = FogEvaluator(name="fog_evaluator")

    fog_review_loop = LoopAgent(
        name="fog_review_loop",
        sub_agents=[writer, fog_checker, fog_evaluator],
        max_iterations=5,
    )

    pipeline = SequentialAgent(
        name="fog_loop_pipeline",
        sub_agents=[fog_review_loop],
    )

    return pipeline
