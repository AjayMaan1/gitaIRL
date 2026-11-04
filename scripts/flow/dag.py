"""
Minimal async DAG scheduler (~250 lines, stdlib only).

A Node is:   name, async fn(ctx) -> dict, deps, policy, outputs (paths), version
The Flow:    runs every node as soon as all its deps are done, bounded only by resource semaphores the
             nodes themselves acquire (LLM client, browser actor, render slots).

Resume is by fingerprint, not by step name:
    fp(node) = hash(node.version, fp(dep) for dep in deps, node.key(ctx))
If the manifest shows the same fp for the node AND its declared outputs exist, the node is skipped.
Change a prompt template -> bump node.version -> that node and everything downstream re-runs.
`--resume-from` and its hand-maintained RESUME_POINTS list go away.

Failure policy is declared, not scattered:
    Policy.GATE      failure cancels all downstream nodes, run exits non-zero
    Policy.ADVISORY  failure is recorded, downstream continues
"""
from __future__ import annotations

import asyncio
import enum
import logging
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional

from .artifacts import atomic_write_json, read_json, fingerprint, all_exist

log = logging.getLogger("flow")


class Policy(enum.Enum):
    GATE = "gate"
    ADVISORY = "advisory"


class NodeFailed(RuntimeError):
    def __init__(self, node: str, cause: BaseException):
        super().__init__(f"{node}: {cause}")
        self.node, self.cause = node, cause


class GateFailed(NodeFailed):
    pass


@dataclass
class Node:
    name: str
    fn: Callable[[Any], Awaitable[Dict[str, Any]]]
    deps: List[str] = field(default_factory=list)
    policy: Policy = Policy.GATE
    outputs: Callable[[Any], List[Path]] = lambda ctx: []
    key: Callable[[Any], Any] = lambda ctx: None          # extra inputs that should invalidate the node
    version: str = "1"                                    # bump when the node's logic/prompts change
    timeout: Optional[float] = None
    skippable: bool = True                                # False = always run (e.g. tracker commit)


@dataclass
class NodeResult:
    name: str
    status: str                 # ok | skipped | failed | cancelled
    elapsed: float = 0.0
    fingerprint: str = ""
    result: Dict[str, Any] = field(default_factory=dict)
    error: str = ""


class Flow:
    def __init__(self, name: str = "pipeline"):
        self.name = name
        self.nodes: Dict[str, Node] = {}

    # ── declaration ──────────────────────────────────────────────────────────
    def node(self, name: str, *, deps: Iterable[str] = (), policy: Policy = Policy.GATE,
             outputs: Callable[[Any], List[Path]] = lambda ctx: [], key: Callable[[Any], Any] = lambda ctx: None,
             version: str = "1", timeout: Optional[float] = None, skippable: bool = True):
        def deco(fn):
            if name in self.nodes:
                raise ValueError(f"duplicate node {name}")
            self.nodes[name] = Node(name, fn, list(deps), policy, outputs, key, version, timeout, skippable)
            return fn
        return deco

    def validate(self) -> None:
        for n in self.nodes.values():
            for d in n.deps:
                if d not in self.nodes:
                    raise ValueError(f"{n.name} depends on unknown node {d}")
        self.topological()  # raises on cycles

    def topological(self) -> List[str]:
        order, seen, visiting = [], set(), set()

        def visit(n: str):
            if n in seen:
                return
            if n in visiting:
                raise ValueError(f"cycle at {n}")
            visiting.add(n)
            for d in self.nodes[n].deps:
                visit(d)
            visiting.discard(n)
            seen.add(n)
            order.append(n)

        for n in self.nodes:
            visit(n)
        return order

    def subgraph(self, targets: Optional[Iterable[str]]) -> Dict[str, Node]:
        if not targets:
            return dict(self.nodes)
        keep: set = set()
        stack = list(targets)
        while stack:
            n = stack.pop()
            if n in keep:
                continue
            keep.add(n)
            stack.extend(self.nodes[n].deps)
        return {k: v for k, v in self.nodes.items() if k in keep}

    def mermaid(self) -> str:
        lines = ["graph TD"]
        for n in self.nodes.values():
            shape = ("[[", "]]") if n.policy is Policy.GATE else ("(", ")")
            lines.append(f"  {n.name}{shape[0]}{n.name}{shape[1]}")
            for d in n.deps:
                lines.append(f"  {d} --> {n.name}")
        return "\n".join(lines)

    # ── execution ────────────────────────────────────────────────────────────
    async def run(self, ctx: Any, *, manifest_path: Path, targets: Optional[Iterable[str]] = None,
                  force: Iterable[str] = (), dry_run: bool = False) -> Dict[str, NodeResult]:
        self.validate()
        nodes = self.subgraph(targets)
        manifest = read_json(manifest_path, default={"nodes": {}})
        force = set(force)
        results: Dict[str, NodeResult] = {}
        fps: Dict[str, str] = {}
        done: Dict[str, asyncio.Event] = {n: asyncio.Event() for n in nodes}
        cancelled_downstream: set = set()

        def node_fp(n: Node) -> str:
            return fingerprint(n.version, [fps[d] for d in n.deps], n.key(ctx))

        async def run_node(n: Node) -> None:
            for d in n.deps:
                await done[d].wait()
            # propagate cancellation: a cancelled dep (any policy) or a FAILED gate dep cancels us.
            # A failed ADVISORY dep does not.
            if any(results[d].status == "cancelled" or (results[d].status == "failed" and self.nodes[d].policy is Policy.GATE)
                   for d in n.deps):
                results[n.name] = NodeResult(n.name, "cancelled", error="upstream gate failed")
                fps[n.name] = "cancelled"
                cancelled_downstream.add(n.name)
                done[n.name].set()
                return
            fp = node_fp(n)
            fps[n.name] = fp
            prev = manifest["nodes"].get(n.name, {})
            # an upstream node that actually EXECUTED this run (LLM output is not deterministic) invalidates us,
            # even though our fingerprint (declared inputs) is unchanged
            upstream_ran = any(results[d].status == "ok" for d in n.deps)
            if (n.skippable and n.name not in force and not upstream_ran and prev.get("fingerprint") == fp
                    and prev.get("status") == "ok" and all_exist(n.outputs(ctx))):
                results[n.name] = NodeResult(n.name, "skipped", fingerprint=fp, result=prev.get("result", {}))
                log.info("SKIP  %-18s (fingerprint %s unchanged)", n.name, fp)
                done[n.name].set()
                return
            if dry_run:
                results[n.name] = NodeResult(n.name, "ok", fingerprint=fp, result={"dry_run": True})
                log.info("PLAN  %-18s deps=%s policy=%s", n.name, ",".join(n.deps) or "-", n.policy.value)
                done[n.name].set()
                return
            log.info("START %-18s", n.name)
            t0 = time.perf_counter()
            try:
                coro = n.fn(ctx)
                res = await (asyncio.wait_for(coro, n.timeout) if n.timeout else coro)
                el = time.perf_counter() - t0
                results[n.name] = NodeResult(n.name, "ok", el, fp, res or {})
                log.info("OK    %-18s %6.1fs %s", n.name, el, _short(res))
            except BaseException as e:  # noqa: BLE001 — we want asyncio.CancelledError too
                el = time.perf_counter() - t0
                err = f"{type(e).__name__}: {e}"
                results[n.name] = NodeResult(n.name, "failed", el, fp, error=err)
                lvl = logging.ERROR if n.policy is Policy.GATE else logging.WARNING
                log.log(lvl, "%s %-18s %6.1fs %s", "FAIL " if n.policy is Policy.GATE else "WARN ", n.name, el, err)
                log.debug("".join(traceback.format_exception(e)))
            finally:
                manifest["nodes"][n.name] = {
                    "fingerprint": fps[n.name], "status": results[n.name].status,
                    "elapsed": round(results[n.name].elapsed, 2), "result": results[n.name].result,
                    "error": results[n.name].error, "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                }
                if not dry_run:
                    atomic_write_json(manifest_path, manifest)
                done[n.name].set()

        await asyncio.gather(*(run_node(n) for n in nodes.values()))
        return results


def _short(res: Any) -> str:
    if not isinstance(res, dict):
        return ""
    items = [f"{k}={v}" for k, v in res.items() if isinstance(v, (int, float, str, bool)) and len(str(v)) < 40]
    return " ".join(items[:6])
