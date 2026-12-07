"""Core deterministic state-machine and multi-agent routing guard.

Decouples untrusted LLM outputs from authoritative workflow state transitions:
- Enforces an explicit (from_state, to_state) directed transition graph.
- Enforces per-edge specialist agent allowlists.
- Enforces explicit prerequisite gates (e.g. ``user_confirmed``).
- Strips rogue protected state/routing keys emitted by LLMs.
- Produces deterministic SHA-256 audit receipts for every decision.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable

DEFAULT_PROTECTED_FIELDS: frozenset[str] = frozenset(
    {
        "stage",
        "current_state",
        "next_state",
        "workflow_state",
        "approved",
        "confirmed",
        "next_agent",
        "target_agent",
        "route_override",
        "bypass_gate",
    }
)


@dataclass(frozen=True)
class RouteRule:
    """One allowed directed transition edge and its routing constraints."""

    from_state: str
    to_state: str
    allowed_agents: tuple[str, ...]
    required_gates: tuple[str, ...] = ()
    description: str = ""


@dataclass(frozen=True)
class TransitionDecision:
    """Auditable outcome of a transition validation or commit attempt."""

    allowed: bool
    from_state: str
    to_state: str
    target_agent: str
    reason: str
    missing_gates: tuple[str, ...] = ()
    stripped_fields: tuple[str, ...] = ()
    receipt_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "from_state": self.from_state,
            "to_state": self.to_state,
            "target_agent": self.target_agent,
            "reason": self.reason,
            "missing_gates": list(self.missing_gates),
            "stripped_fields": list(self.stripped_fields),
            "receipt_id": self.receipt_id,
        }


def default_workflow_rules() -> tuple[RouteRule, ...]:
    """Default 4-stage intake -> clarify -> confirm -> execute transition graph."""
    return (
        RouteRule(
            from_state="intake",
            to_state="clarify",
            allowed_agents=("intake_agent", "clarifier_agent"),
            description="Move from initial intake to clarification.",
        ),
        RouteRule(
            from_state="clarify",
            to_state="confirm",
            allowed_agents=("clarifier_agent", "reviewer_agent"),
            required_gates=("requirements_complete",),
            description="Present structured summary for explicit user confirmation.",
        ),
        RouteRule(
            from_state="confirm",
            to_state="execute",
            allowed_agents=("executor_agent",),
            required_gates=("user_confirmed",),
            description="Execute action only after explicit user confirmation.",
        ),
        RouteRule(
            from_state="confirm",
            to_state="clarify",
            allowed_agents=("clarifier_agent",),
            description="Return to clarification when user requests revisions.",
        ),
    )


def _compute_receipt(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()[:16]


class DeterministicRouterGuard:
    """Authoritative state-machine & multi-agent routing guard."""

    def __init__(
        self,
        *,
        initial_state: str = "intake",
        rules: Iterable[RouteRule] | None = None,
        protected_fields: Iterable[str] | None = None,
    ) -> None:
        self._state: str = initial_state
        self._rules: dict[tuple[str, str], RouteRule] = {}
        for rule in (rules if rules is not None else default_workflow_rules()):
            self._rules[(rule.from_state, rule.to_state)] = rule
        self._protected_fields: frozenset[str] = (
            frozenset(protected_fields) if protected_fields is not None else DEFAULT_PROTECTED_FIELDS
        )
        self._audit_log: list[TransitionDecision] = []

    @property
    def current_state(self) -> str:
        return self._state

    @property
    def protected_fields(self) -> frozenset[str]:
        return self._protected_fields

    @property
    def audit_log(self) -> tuple[TransitionDecision, ...]:
        return tuple(self._audit_log)

    def allowed_next_states(self, state: str | None = None) -> tuple[str, ...]:
        src = self._state if state is None else state
        return tuple(sorted(dst for (s, dst) in self._rules if s == src))

    def allowed_agents_for(self, state: str | None = None) -> tuple[str, ...]:
        src = self._state if state is None else state
        agents: set[str] = set()
        for (s, _dst), rule in self._rules.items():
            if s == src:
                agents.update(rule.allowed_agents)
        return tuple(sorted(agents))

    def strip_rogue_state_mutations(
        self, llm_payload: dict[str, Any]
    ) -> tuple[dict[str, Any], tuple[str, ...]]:
        """Remove any protected workflow/routing fields emitted by an untrusted LLM."""
        sanitized: dict[str, Any] = {}
        stripped: list[str] = []
        for key, value in llm_payload.items():
            if key in self._protected_fields:
                stripped.append(key)
            else:
                sanitized[key] = value
        return sanitized, tuple(sorted(stripped))

    def validate_transition(
        self,
        *,
        to_state: str,
        target_agent: str,
        satisfied_gates: Iterable[str] = (),
        from_state: str | None = None,
        stripped_fields: Iterable[str] = (),
    ) -> TransitionDecision:
        """Deterministically validate a proposed transition without mutating state."""
        src = self._state if from_state is None else from_state
        gates = set(satisfied_gates)
        stripped_tuple = tuple(sorted(stripped_fields))
        rule = self._rules.get((src, to_state))

        if rule is None:
            decision = self._build_decision(
                allowed=False,
                from_state=src,
                to_state=to_state,
                target_agent=target_agent,
                reason=f"forbidden_transition:{src}->{to_state}",
                stripped_fields=stripped_tuple,
            )
            return decision

        if target_agent not in rule.allowed_agents:
            decision = self._build_decision(
                allowed=False,
                from_state=src,
                to_state=to_state,
                target_agent=target_agent,
                reason=(
                    f"unauthorized_agent:{target_agent} not in "
                    f"{list(rule.allowed_agents)} for {src}->{to_state}"
                ),
                stripped_fields=stripped_tuple,
            )
            return decision

        missing = tuple(g for g in rule.required_gates if g not in gates)
        if missing:
            decision = self._build_decision(
                allowed=False,
                from_state=src,
                to_state=to_state,
                target_agent=target_agent,
                reason=f"missing_gates:{','.join(missing)}",
                missing_gates=missing,
                stripped_fields=stripped_tuple,
            )
            return decision

        return self._build_decision(
            allowed=True,
            from_state=src,
            to_state=to_state,
            target_agent=target_agent,
            reason="ok",
            stripped_fields=stripped_tuple,
        )

    def apply_transition(
        self,
        *,
        to_state: str,
        target_agent: str,
        satisfied_gates: Iterable[str] = (),
        llm_payload: dict[str, Any] | None = None,
    ) -> tuple[TransitionDecision, dict[str, Any]]:
        """Validate transition, strip rogue LLM fields, advance state only if allowed."""
        sanitized_payload: dict[str, Any] = {}
        stripped: tuple[str, ...] = ()
        if llm_payload is not None:
            sanitized_payload, stripped = self.strip_rogue_state_mutations(llm_payload)

        decision = self.validate_transition(
            to_state=to_state,
            target_agent=target_agent,
            satisfied_gates=satisfied_gates,
            stripped_fields=stripped,
        )
        if decision.allowed:
            self._state = to_state
        self._audit_log.append(decision)
        return decision, sanitized_payload

    def _build_decision(
        self,
        *,
        allowed: bool,
        from_state: str,
        to_state: str,
        target_agent: str,
        reason: str,
        missing_gates: tuple[str, ...] = (),
        stripped_fields: tuple[str, ...] = (),
    ) -> TransitionDecision:
        receipt = _compute_receipt(
            {
                "seq": len(self._audit_log) + 1,
                "allowed": allowed,
                "from_state": from_state,
                "to_state": to_state,
                "target_agent": target_agent,
                "reason": reason,
                "missing_gates": list(missing_gates),
                "stripped_fields": list(stripped_fields),
            }
        )
        return TransitionDecision(
            allowed=allowed,
            from_state=from_state,
            to_state=to_state,
            target_agent=target_agent,
            reason=reason,
            missing_gates=missing_gates,
            stripped_fields=stripped_fields,
            receipt_id=receipt,
        )
