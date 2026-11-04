#!/usr/bin/env python3
"""
Instagram Graph API client for Reels publishing + insights + comments + peer discovery.

Two backends, selected by GITA_GRAPH_API_BACKEND (default "stub" — safe for local runs and CI;
set to "live" only with real credentials):

  StubBackend   in-memory fake. Deterministic, offline, used by default and by tests
                (tests/fake_graph_api.py builds on this). Lets the whole publish → collect loop
                run without a network call.
  LiveBackend   real HTTPS calls via urllib (no new dependency beyond stdlib; swap for `requests`
                if you prefer — the call sites are small and isolated here).

Fixes vs the old scripts/upload_instagram_reel.py (ARCHITECTURE audit A3), each marked VERIFY
because Graph API behaviour changes by version — confirm against the version you pin before
going live:
  1. The resumable-upload init call returns the upload endpoint in the response BODY as "uri",
     not in an "x-ig-resumable-upload-url" header. [VERIFY against your pinned API version]
  2. The caption (and cover, if used) are passed on the INIT call, not patched onto the
     container afterwards — containers are not generally editable post-creation. [VERIFY]
  3. `scheduled_publish_time` is not used at all. Scheduling is done by OUR OWN timer
     (scripts/ops/publish_slot_tick.py); this client only ever does "publish now".

Rate limiting: every live call inspects `x-business-use-case-usage` / `x-app-usage` and backs off
at 80% of quota (see `_check_usage`). [VERIFY header name/shape against your API version]
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

if str(Path(__file__).resolve().parent.parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

GRAPH_API_BASE = os.environ.get("GITA_GRAPH_API_BASE", "https://graph.facebook.com/v21.0")
POLL_INTERVAL = float(os.environ.get("GITA_GRAPH_POLL_INTERVAL", "10"))
POLL_TIMEOUT = float(os.environ.get("GITA_GRAPH_POLL_TIMEOUT", "300"))


class GraphAPIError(RuntimeError):
    pass


class RateLimited(GraphAPIError):
    pass


# ── Backend protocol (duck-typed; StubBackend and LiveBackend both implement this) ──────────────

class Backend:
    def create_reel_container(self, ig_id: str, caption: str, file_size: int, cover_url: Optional[str] = None) -> Dict[str, Any]:
        raise NotImplementedError

    def upload_bytes(self, upload_uri: str, file_size: int, chunk: bytes) -> None:
        raise NotImplementedError

    def container_status(self, container_id: str) -> Dict[str, Any]:
        raise NotImplementedError

    def publish(self, ig_id: str, container_id: str) -> Dict[str, Any]:
        raise NotImplementedError

    def media_fields(self, media_id: str, fields: str) -> Dict[str, Any]:
        raise NotImplementedError

    def insights(self, media_id: str, metrics: List[str]) -> Dict[str, Any]:
        raise NotImplementedError

    def comments(self, media_id: str) -> List[Dict[str, Any]]:
        raise NotImplementedError

    def account_insights(self, ig_id: str, metrics: List[str]) -> Dict[str, Any]:
        raise NotImplementedError

    def business_discovery(self, ig_id: str, username: str, fields: str) -> Dict[str, Any]:
        raise NotImplementedError

    def hashtag_search(self, ig_id: str, hashtag: str) -> Optional[str]:
        raise NotImplementedError

    def hashtag_top_media(self, hashtag_id: str, ig_id: str, fields: str) -> List[Dict[str, Any]]:
        raise NotImplementedError


# ── Live backend ─────────────────────────────────────────────────────────────────────────────────

@dataclass
class LiveBackend(Backend):
    access_token: str
    base: str = GRAPH_API_BASE

    def _request(self, method: str, path: str, params: Optional[Dict[str, Any]] = None,
                 data: Optional[bytes] = None, extra_headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        params = dict(params or {})
        params.setdefault("access_token", self.access_token)
        url = path if path.startswith("http") else f"{self.base}/{path}"
        if method == "GET" and params:
            from urllib.parse import urlencode
            url = f"{url}?{urlencode(params)}"
            req = urllib.request.Request(url, method="GET")
        else:
            from urllib.parse import urlencode
            body = data if data is not None else urlencode(params).encode()
            req = urllib.request.Request(url, data=body, method=method)
        for k, v in (extra_headers or {}).items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                self._check_usage(dict(resp.getheaders()))
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")
            if e.code == 429 or "rate limit" in body.lower():
                raise RateLimited(f"{method} {path}: {e.code} {body}") from e
            raise GraphAPIError(f"{method} {path}: {e.code} {body}") from e

    @staticmethod
    def _check_usage(headers: Dict[str, str]) -> None:
        # VERIFY: header name/shape for the API version you pin.
        raw = headers.get("x-business-use-case-usage") or headers.get("x-app-usage")
        if not raw:
            return
        try:
            usage = json.loads(raw)
        except (TypeError, ValueError):
            return
        flat = usage if isinstance(usage, dict) else {}
        for _, v in flat.items():
            entries = v if isinstance(v, list) else [v]
            for e in entries:
                if isinstance(e, dict) and max(e.get("call_count", 0), e.get("total_cputime", 0), e.get("total_time", 0)) >= 80:
                    raise RateLimited(f"usage at/above 80%: {e}")

    def create_reel_container(self, ig_id: str, caption: str, file_size: int, cover_url: Optional[str] = None) -> Dict[str, Any]:
        params = {"media_type": "REELS", "upload_type": "resumable", "file_size": file_size, "caption": caption}
        if cover_url:
            params["cover_url"] = cover_url  # VERIFY param name against your API version
        return self._request("POST", f"{ig_id}/media", params=params)

    def upload_bytes(self, upload_uri: str, file_size: int, chunk: bytes) -> None:
        self._request("POST", upload_uri, data=chunk, extra_headers={
            "Authorization": f"OAuth {self.access_token}", "offset": "0",
            "file_size": str(file_size), "Content-Type": "video/mp4",
        })

    def container_status(self, container_id: str) -> Dict[str, Any]:
        return self._request("GET", container_id, params={"fields": "status_code,status"})

    def publish(self, ig_id: str, container_id: str) -> Dict[str, Any]:
        return self._request("POST", f"{ig_id}/media_publish", params={"creation_id": container_id})

    def media_fields(self, media_id: str, fields: str) -> Dict[str, Any]:
        return self._request("GET", media_id, params={"fields": fields})

    def insights(self, media_id: str, metrics: List[str]) -> Dict[str, Any]:
        return self._request("GET", f"{media_id}/insights", params={"metric": ",".join(metrics)})

    def comments(self, media_id: str) -> List[Dict[str, Any]]:
        return self._request("GET", f"{media_id}/comments", params={"fields": "id,text,timestamp,username"}).get("data", [])

    def account_insights(self, ig_id: str, metrics: List[str]) -> Dict[str, Any]:
        return self._request("GET", f"{ig_id}/insights", params={"metric": ",".join(metrics), "period": "day"})

    def business_discovery(self, ig_id: str, username: str, fields: str) -> Dict[str, Any]:
        return self._request("GET", ig_id, params={"fields": f"business_discovery.username({username}){{{fields}}}"})

    def hashtag_search(self, ig_id: str, hashtag: str) -> Optional[str]:
        r = self._request("GET", "ig_hashtag_search", params={"user_id": ig_id, "q": hashtag})
        data = r.get("data", [])
        return data[0]["id"] if data else None

    def hashtag_top_media(self, hashtag_id: str, ig_id: str, fields: str) -> List[Dict[str, Any]]:
        return self._request("GET", f"{hashtag_id}/top_media", params={"user_id": ig_id, "fields": fields}).get("data", [])


# ── Stub backend (default; offline, deterministic) ──────────────────────────────────────────────

def _h(s: str) -> int:
    """Deterministic across processes. (Python's built-in hash() is salted per process — using it here
    made stub metrics non-reproducible between the publish process and the collector process.)"""
    import hashlib
    return int(hashlib.sha256(s.encode()).hexdigest()[:12], 16)


@dataclass
class StubBackend(Backend):
    """In-memory fake with an on-disk state file, used for local runs, CI and the loop verification.
    State persists across processes (the slot tick and the collectors are separate processes from the
    DAG), so media ids keep incrementing and insights for a media id are stable.

    Optional demo knob for the learning loop: STUB_IG_BIAS='{"substring": "...", "shares_mult": 2.0}'
    — posts whose caption contains the substring get proportionally more shares/saves. Lets a sandbox
    run show the bandit moving toward a favoured arm; it is test scaffolding, never used live."""
    state_path: Optional[Path] = None
    _containers: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    _media: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    _next_id: int = 1000

    def __post_init__(self):
        if self.state_path is None:
            from output_paths import OUTPUT_DIR
            self.state_path = Path(os.environ.get("GITA_STUB_GRAPH_STATE", OUTPUT_DIR / ".stub-graph-state.json"))
        if self.state_path.exists():
            try:
                st = json.loads(self.state_path.read_text())
                self._containers, self._media, self._next_id = st.get("containers", {}), st.get("media", {}), int(st.get("next_id", 1000))
            except (json.JSONDecodeError, OSError):
                pass

    def _persist(self) -> None:
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"containers": self._containers, "media": self._media, "next_id": self._next_id}))
            tmp.replace(self.state_path)
        except OSError:
            pass

    def _id(self, prefix: str) -> str:
        self._next_id += 1
        self._persist()
        return f"{prefix}_{self._next_id}"

    def create_reel_container(self, ig_id: str, caption: str, file_size: int, cover_url: Optional[str] = None) -> Dict[str, Any]:
        cid = self._id("container")
        self._containers[cid] = {"status_code": "FINISHED", "status": "ok", "caption": caption, "file_size": file_size}
        self._persist()
        return {"id": cid, "uri": f"stub://upload/{cid}"}

    def upload_bytes(self, upload_uri: str, file_size: int, chunk: bytes) -> None:
        return None

    def container_status(self, container_id: str) -> Dict[str, Any]:
        return self._containers.get(container_id, {"status_code": "ERROR", "status": "unknown container"})

    def publish(self, ig_id: str, container_id: str) -> Dict[str, Any]:
        cont = self._containers.get(container_id)
        if not cont:
            raise GraphAPIError(f"unknown container {container_id}")
        mid = self._id("media")
        self._media[mid] = {"id": mid, "permalink": f"https://instagram.com/reel/{mid}", "caption": cont["caption"]}
        self._persist()
        return {"id": mid}

    def media_fields(self, media_id: str, fields: str) -> Dict[str, Any]:
        m = self._media.get(media_id, {})
        return {f: m.get(f) for f in fields.split(",")} | {"id": media_id}

    def _bias(self, media_id: str) -> float:
        raw = os.environ.get("STUB_IG_BIAS")
        if not raw:
            return 1.0
        try:
            b = json.loads(raw)
        except ValueError:
            return 1.0
        caption = (self._media.get(media_id) or {}).get("caption", "") or ""
        return float(b.get("shares_mult", 2.0)) if b.get("substring", "") and b["substring"].lower() in caption.lower() else 1.0

    def insights(self, media_id: str, metrics: List[str]) -> Dict[str, Any]:
        seed = _h(media_id) % 1000
        mult = self._bias(media_id)
        reach = 1500 + seed
        vals = {"views": 2000 + seed, "reach": reach, "shares": int((10 + seed % 7) * mult), "saved": int((20 + seed % 11) * mult),
                "likes": 80 + seed % 23, "comments": 3 + seed % 5, "total_interactions": 100 + seed % 17,
                "ig_reels_avg_watch_time": 8.0 + (seed % 5) * mult ** 0.5, "ig_reels_video_view_total_time": 9000 + seed}
        return {"data": [{"name": m, "values": [{"value": vals.get(m, 0)}]} for m in metrics]}

    def comments(self, media_id: str) -> List[Dict[str, Any]]:
        seed = _h(media_id) % 3
        texts = ["This is exactly what I needed today", "Beautiful explanation of the verse",
                 "You are twisting what Krishna actually said here"]
        return [{"id": f"{media_id}_c{i}", "text": texts[(seed + i) % 3], "timestamp": "2026-01-01T00:00:00+0000"} for i in range(2)]

    def account_insights(self, ig_id: str, metrics: List[str]) -> Dict[str, Any]:
        base = {"follower_count": 1_000_000 + len(self._media) * 37, "reach": 250_000 + len(self._media) * 900}
        return {"data": [{"name": m, "values": [{"value": base.get(m, 0)}]} for m in metrics]}

    def business_discovery(self, ig_id: str, username: str, fields: str) -> Dict[str, Any]:
        # Deterministic peer feed: 6 posts, one clear outlier (5x), so outlier detection has something to find.
        media = []
        for i in range(6):
            seed = _h(f"{username}:{i}") % 100
            likes = 400 + seed
            if i == 3:
                likes *= 5
            media.append({"id": f"peer_{username}_{i}", "caption": f"Why nobody talks about BG 2.{40 + i}? #bhagavadgita" if i == 3
                          else f"Daily verse {i} from the Gita. Save this. #gita", "media_type": "VIDEO",
                          "like_count": likes, "comments_count": 10 + seed % 9, "timestamp": f"2026-01-{10 + i:02d}T06:00:00+0000"})
        return {"business_discovery": {"username": username, "followers_count": 250_000, "media": {"data": media}}}

    def hashtag_search(self, ig_id: str, hashtag: str) -> Optional[str]:
        return f"hashtag_{hashtag}"

    def hashtag_top_media(self, hashtag_id: str, ig_id: str, fields: str) -> List[Dict[str, Any]]:
        return []


_stub_singleton: Optional["StubBackend"] = None


def get_backend(credentials: Optional[Dict[str, str]] = None) -> Backend:
    """LiveBackend is stateless (safe to construct per call). StubBackend is a process-wide
    singleton: publish_angle()/execute_queued() call get_backend() fresh for each angle, and a
    fresh StubBackend would reset its id counter every time (two angles published in the same run
    got the SAME stub media id the first time this was tried — caught in integration testing,
    see the HLD implementation notes). One stub per process keeps ids unique for as long as the
    process lives, which is all the offline/CI use case needs."""
    kind = os.environ.get("GITA_GRAPH_API_BACKEND", "stub").lower()
    if kind == "live":
        if not credentials or not credentials.get("access_token"):
            raise GraphAPIError("GITA_GRAPH_API_BACKEND=live requires credentials with access_token")
        return LiveBackend(access_token=credentials["access_token"])
    global _stub_singleton
    if _stub_singleton is None:
        _stub_singleton = StubBackend()
    return _stub_singleton


# ── High-level operations used by scripts/publish/instagram.py and collectors ───────────────────

def publish_reel(backend: Backend, ig_id: str, video_path: Path, caption: str,
                 cover_path: Optional[Path] = None, cover_url: Optional[str] = None) -> Dict[str, Any]:
    """Create → upload → poll → publish. Caption goes in at creation (fix #2). No scheduling here
    (fix #3) — call this only when you mean to publish NOW; the slot timer decides when that is."""
    file_size = video_path.stat().st_size
    created = backend.create_reel_container(ig_id, caption, file_size, cover_url=cover_url)
    container_id = created.get("id")
    upload_uri = created.get("uri")  # fix #1: uri is in the body, not a response header
    if not container_id or not upload_uri:
        raise GraphAPIError(f"create_reel_container returned no id/uri: {created}")
    backend.upload_bytes(upload_uri, file_size, video_path.read_bytes())
    deadline = time.time() + POLL_TIMEOUT
    while time.time() < deadline:
        st = backend.container_status(container_id)
        code = st.get("status_code", "UNKNOWN")
        if code == "FINISHED":
            break
        if code == "ERROR":
            raise GraphAPIError(f"container {container_id} failed: {st.get('status')}")
        time.sleep(POLL_INTERVAL)
    else:
        raise GraphAPIError(f"container {container_id} timed out after {POLL_TIMEOUT}s")
    result = backend.publish(ig_id, container_id)
    media_id = result.get("id")
    if not media_id:
        raise GraphAPIError(f"publish returned no media id: {result}")
    info = backend.media_fields(media_id, "permalink,timestamp")
    return {"mediaId": media_id, "permalink": info.get("permalink", "")}
