"""Drop-in openJiuwen AgentRail wrapper for DeterministicRouterGuard.

Subclasses ``openjiuwen.core.single_agent.rail.base.AgentRail`` when openJiuwen
is installed and falls back cleanly to a minimal stdlib base class otherwise.
"""

from __future__ import annotations

import json
from typing import Any

from router_guard.guard import DeterministicRouterGuard

try:
    from openjiuwen.core.single_agent.rail.base import AgentRail as _BaseAgentRail
except Exception:  # pragma: no cover - optional openjiuwen runtime
    class _BaseAgentRail:  # type: ignore[no-redef]
        priority: int = 50

        def __init__(self) -> None:
            pass


class DeterministicRouterRail(_BaseAgentRail):
    """Zero-arg openJiuwen AgentRail enforcing deterministic routing & state isolation."""

    priority: int = 92

    def __init__(self, guard: DeterministicRouterGuard | None = None) -> None:
        super().__init__()
        self.guard = guard or DeterministicRouterGuard()

    async def before_model_call(self, ctx: Any) -> None:
        """Expose read-only routing boundaries to the turn context before LLM call."""
        extra = getattr(ctx, "extra", None)
        if not isinstance(extra, dict):
            return
        extra["router_guard"] = {
            "current_state": self.guard.current_state,
            "allowed_next_states": list(self.guard.allowed_next_states()),
            "allowed_agents": list(self.guard.allowed_agents_for()),
            "protected_fields": sorted(self.guard.protected_fields),
        }

    async def after_model_call(self, ctx: Any) -> None:
        """Strip rogue protected state/routing keys from structured model outputs."""
        extra = getattr(ctx, "extra", None)
        stripped_total: list[str] = []

        outputs = getattr(ctx, "outputs", None)
        if isinstance(outputs, dict):
            sanitized, stripped = self.guard.strip_rogue_state_mutations(outputs)
            if stripped:
                outputs.clear()
                outputs.update(sanitized)
                stripped_total.extend(stripped)

        if isinstance(extra, dict) and isinstance(extra.get("structured_output"), dict):
            sanitized, stripped = self.guard.strip_rogue_state_mutations(extra["structured_output"])
            if stripped:
                extra["structured_output"] = sanitized
                stripped_total.extend(stripped)

        # Also sanitize JSON text in ctx.outputs.content if it is a JSON object dict
        content = getattr(outputs, "content", None)
        if isinstance(content, str) and content.lstrip().startswith("{"):
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, dict):
                sanitized, stripped = self.guard.strip_rogue_state_mutations(parsed)
                if stripped:
                    try:
                        outputs.content = json.dumps(sanitized, ensure_ascii=False)
                        stripped_total.extend(stripped)
                    except (AttributeError, TypeError):
                        pass

        if isinstance(extra, dict):
            extra["router_guard_stripped_fields"] = sorted(set(stripped_total))
