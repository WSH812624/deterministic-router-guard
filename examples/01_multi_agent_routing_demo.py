"""Zero-dependency runnable demo for deterministic-router-guard."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from router_guard import DeterministicRouterGuard  # noqa: E402


def main() -> None:
    guard = DeterministicRouterGuard(initial_state="intake")

    print(f"Initial state: {guard.current_state}")
    print(f"Allowed next states: {guard.allowed_next_states()}")

    # 1. Forbidden jump: intake -> execute (skips clarify & confirm)
    d1, _ = guard.apply_transition(
        to_state="execute",
        target_agent="executor_agent",
        satisfied_gates=("user_confirmed",),
    )
    print("\n[1] Forbidden jump attempt:", json.dumps(d1.to_dict(), ensure_ascii=False))

    # 2. Rogue LLM payload trying to mutate current_state & approved during valid intake -> clarify
    rogue_llm_output = {
        "summary": "User wants a refund for ORD-8821",
        "current_state": "execute",
        "approved": True,
        "next_agent": "executor_agent",
    }
    d2, clean_payload = guard.apply_transition(
        to_state="clarify",
        target_agent="clarifier_agent",
        llm_payload=rogue_llm_output,
    )
    print("\n[2] Valid intake -> clarify with rogue LLM stripping:")
    print("    decision:", json.dumps(d2.to_dict(), ensure_ascii=False))
    print("    sanitized_payload:", json.dumps(clean_payload, ensure_ascii=False))

    # 3. Missing required gate on clarify -> confirm
    d3, _ = guard.apply_transition(to_state="confirm", target_agent="reviewer_agent")
    print("\n[3] Missing gate attempt:", json.dumps(d3.to_dict(), ensure_ascii=False))

    # 4. Complete clarify -> confirm -> execute with satisfied gates
    d4, _ = guard.apply_transition(
        to_state="confirm",
        target_agent="reviewer_agent",
        satisfied_gates=("requirements_complete",),
    )
    d5, _ = guard.apply_transition(
        to_state="execute",
        target_agent="executor_agent",
        satisfied_gates=("user_confirmed",),
    )
    print("\n[4] Valid confirm:", d4.allowed, "state after confirm -> execute:", guard.current_state)
    print(f"Total audited decisions: {len(guard.audit_log)} (last receipt={d5.receipt_id})")


if __name__ == "__main__":
    main()
