---
name: deterministic-router-guard
description: Enforce deterministic state-machine ownership, allowed multi-agent routing edges, required confirmation gates, and rogue LLM state-field stripping for openJiuwen and multi-agent workflows. Use when decoupling LLM outputs from business state transitions, preventing agents from skipping confirmation/review stages, or auditing every multi-agent handoff.
---

# Deterministic Router Guard

A lightweight, zero-dependency (Python >=3.11 stdlib, with native `openjiuwen.core.single_agent.rail.base.AgentRail` support) control guard that decouples LLM generation from authoritative workflow state and multi-agent routing.

## Capabilities
- **State-Machine Ownership Isolation**: Strips rogue LLM attempts to overwrite protected state fields (`current_state`, `stage`, `approved`, `next_agent`, etc.) while keeping safe domain payload fields intact.
- **Multi-Agent Routing Allowlist**: Restricts which specialist agent may be invoked on each state transition edge.
- **Deterministic Transition & Gate Validation**: Blocks undefined/forbidden state jumps (e.g. `intake -> execute` skipping `confirm`) and enforces explicit prerequisite gates (`user_confirmed`, `policy_checked`, etc.).
- **Auditable Transition Receipts**: Records every allowed and blocked transition with a deterministic SHA-256 receipt digest for compliance and replay debugging.
- **Drop-In `openjiuwen` AgentRail**: Exports zero-arg `DeterministicRouterRail` (`priority=92`) ready for `AgentRail` lifecycle hooks (`before_model_call` / `after_model_call`).

## Quickstart

```bash
python examples/01_multi_agent_routing_demo.py
python -m unittest discover -s tests -v
```
