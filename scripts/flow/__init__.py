"""
flow — async DAG orchestrator for the GitaIRL pipeline (reference implementation).

Design goals (see ARCHITECTURE-AUDIT.md):
  * one Python process, one event loop; stages are imported, not spawned
  * every stage is a Node(inputs -> artifacts); the DAG schedules, actors own resources
  * LLM calls go through one bounded async client (concurrency, retries, budget, telemetry)
  * resume is by artifact fingerprint, not by step name
  * gate vs advisory failure policy is declared on the node, not scattered in if/else
"""
from .dag import Flow, Node, Policy, NodeFailed, GateFailed  # noqa: F401
from .artifacts import atomic_write_json, read_json, fingerprint  # noqa: F401
from .llm import AsyncLLM, CliBackend, install_sync_bridge  # noqa: F401
