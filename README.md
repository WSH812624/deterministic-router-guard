# deterministic-router-guard

**Deterministic multi-agent routing & state-machine ownership guard for openJiuwen and stateful AI workflows.**

Prevents LLMs and specialist agents from silently mutating workflow state, skipping required confirmation/review gates, or handing off to unauthorized agents.

## Highlights
- **Zero mandatory dependencies**: Pure Python `>= 3.11` stdlib; automatically subclasses `openjiuwen.core.single_agent.rail.base.AgentRail` when `openjiuwen` is installed.
- **State-Machine Ownership Isolation**: Automatically strips protected state/routing keys (`current_state`, `next_state`, `stage`, `approved`, `next_agent`, etc.) from untrusted LLM structured outputs.
- **Explicit Transition Graph + Agent Allowlist**: Every `(from_state, to_state)` edge declares `allowed_agents` and `required_gates`.
- **Auditable Transition Receipts**: Every accepted or rejected transition produces a `TransitionDecision` with a deterministic SHA-256 `receipt_id`.

## Quickstart

```bash
# Run multi-agent routing & rogue-mutation demo
python examples/01_multi_agent_routing_demo.py

# Run unit tests
python -m unittest discover -s tests -v
```

## License
Apache-2.0
