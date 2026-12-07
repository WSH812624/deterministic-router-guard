"""Unit tests for DeterministicRouterGuard and DeterministicRouterRail."""

from __future__ import annotations

import asyncio
import json
import sys
import unittest
from types import SimpleNamespace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rail import DeterministicRouterGuard, DeterministicRouterRail, RouteRule  # noqa: E402


class TestDeterministicRouterGuard(unittest.TestCase):
    def test_blocks_forbidden_edge_unauthorized_agent_and_missing_gate(self) -> None:
        guard = DeterministicRouterGuard(initial_state="intake")

        # Forbidden jump intake -> execute
        d_edge, _ = guard.apply_transition(
            to_state="execute",
            target_agent="executor_agent",
            satisfied_gates=("user_confirmed",),
        )
        self.assertFalse(d_edge.allowed)
        self.assertIn("forbidden_transition", d_edge.reason)
        self.assertEqual(guard.current_state, "intake")

        # Unauthorized agent on valid edge intake -> clarify
        d_agent, _ = guard.apply_transition(
            to_state="clarify",
            target_agent="executor_agent",
        )
        self.assertFalse(d_agent.allowed)
        self.assertIn("unauthorized_agent", d_agent.reason)
        self.assertEqual(guard.current_state, "intake")

        # Valid intake -> clarify
        d_ok, _ = guard.apply_transition(to_state="clarify", target_agent="clarifier_agent")
        self.assertTrue(d_ok.allowed)
        self.assertEqual(guard.current_state, "clarify")

        # Missing gate requirements_complete on clarify -> confirm
        d_gate, _ = guard.apply_transition(to_state="confirm", target_agent="reviewer_agent")
        self.assertFalse(d_gate.allowed)
        self.assertEqual(d_gate.missing_gates, ("requirements_complete",))
        self.assertEqual(guard.current_state, "clarify")

    def test_strips_rogue_llm_state_mutations_and_records_receipts(self) -> None:
        guard = DeterministicRouterGuard(initial_state="intake")
        rogue = {
            "reply": "Let me clarify your request.",
            "stage": "execute",
            "approved": True,
            "next_agent": "executor_agent",
        }
        decision, clean = guard.apply_transition(
            to_state="clarify",
            target_agent="clarifier_agent",
            llm_payload=rogue,
        )
        self.assertTrue(decision.allowed)
        self.assertEqual(clean, {"reply": "Let me clarify your request."})
        self.assertEqual(decision.stripped_fields, ("approved", "next_agent", "stage"))
        self.assertEqual(len(decision.receipt_id), 16)
        self.assertEqual(len(guard.audit_log), 1)

    def test_custom_rules_allow_revision_loop_and_commit(self) -> None:
        rules = (
            RouteRule("draft", "review", ("author",), ("has_content",)),
            RouteRule("review", "draft", ("editor",)),
            RouteRule("review", "publish", ("publisher",), ("editor_approved",)),
        )
        guard = DeterministicRouterGuard(initial_state="draft", rules=rules)

        d1, _ = guard.apply_transition(
            to_state="review", target_agent="author", satisfied_gates=("has_content",)
        )
        self.assertTrue(d1.allowed)
        d2, _ = guard.apply_transition(to_state="draft", target_agent="editor")
        self.assertTrue(d2.allowed)
        d3, _ = guard.apply_transition(
            to_state="review", target_agent="author", satisfied_gates=("has_content",)
        )
        self.assertTrue(d3.allowed)
        d4, _ = guard.apply_transition(
            to_state="publish", target_agent="publisher", satisfied_gates=("editor_approved",)
        )
        self.assertTrue(d4.allowed)
        self.assertEqual(guard.current_state, "publish")


class TestDeterministicRouterRail(unittest.TestCase):
    def test_rail_hooks_expose_boundaries_and_strip_rogue_outputs(self) -> None:
        rail = DeterministicRouterRail()
        try:
            from openjiuwen.core.single_agent.rail.base import AgentRail

            self.assertIsInstance(rail, AgentRail)
        except Exception:
            pass

        ctx = SimpleNamespace(
            extra={"structured_output": {"answer": "ok", "current_state": "execute", "approved": True}},
            outputs=SimpleNamespace(
                content=json.dumps({"reply": "hi", "next_agent": "executor_agent", "bypass_gate": True})
            ),
        )
        asyncio.run(rail.before_model_call(ctx))
        self.assertEqual(ctx.extra["router_guard"]["current_state"], "intake")
        self.assertEqual(ctx.extra["router_guard"]["allowed_next_states"], ["clarify"])

        asyncio.run(rail.after_model_call(ctx))
        self.assertEqual(ctx.extra["structured_output"], {"answer": "ok"})
        self.assertEqual(json.loads(ctx.outputs.content), {"reply": "hi"})
        self.assertEqual(
            ctx.extra["router_guard_stripped_fields"],
            ["approved", "bypass_gate", "current_state", "next_agent"],
        )


if __name__ == "__main__":
    unittest.main()
