"""Autonomous solver agents, their tools, prompts, and orchestration."""
from .blackboard import Blackboard
from .loop import MAX_CONSECUTIVE_ERRORS, Agent
from .orchestrator import ChallengeSolver, Orchestrator
from .tools import TOOL_NAMES, TOOLS, ToolContext, ToolOutcome, dispatch
from .triage import classify

__all__ = ["Agent", "MAX_CONSECUTIVE_ERRORS", "Orchestrator", "ChallengeSolver",
           "Blackboard", "classify", "TOOLS", "TOOL_NAMES", "ToolContext", "ToolOutcome", "dispatch"]
