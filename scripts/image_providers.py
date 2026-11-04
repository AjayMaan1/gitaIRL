#!/usr/bin/env python3
"""
Direct (HTTP) image providers — no browser, one request per image, tried BEFORE the Playwright Gemini-web
path in generate_daily_images.py. Each provider has a per-day cap so a free tier is never exceeded; when a
provider is out of quota or fails, the next one is tried, and finally the web path / library.

Order and caps come from the environment (all optional; nothing here runs without its key):

    GITA_IMAGE_PROVIDERS=gemini-api,cloudflare           order (default: every provider whose key is set,
                                                          in the order below; pollinations only if listed)
    GEMINI_API_KEY                 Gemini API (AI Studio). Free tier exists; quota is per model per day.
    GITA_GEMINI_IMAGE_MODEL        default gemini-2.5-flash-image (fallbacks: -preview, 2.0 flash image gen)
    GITA_GEMINI_API_DAILY_CAP      default 10
    CF_ACCOUNT_ID, CF_API_TOKEN    Cloudflare Workers AI (free tier: 10k neurons/day ≈ 100+ FLUX-schnell images)
    GITA_CF_IMAGE_MODEL            default @cf/black-forest-labs/flux-1-schnell
    GITA_CF_DAILY_CAP              default 20
    GITA_POLLINATIONS_DAILY_CAP    default 10 (keyless public endpoint; last resort, quality/ToS unverified)

Quota ledger: output/.image-quota.json  {"YYYY-MM-DD": {"gemini-api": n, ...}}

Per-slide routing (which provider is tried first for which slide):

    GITA_IMAGE_ROUTING="gemini-api:speaker,stanza,context,arc,hook,english;cloudflare:daily_life,apply_today"

  Iconography-bearing slides (Krishna/Arjuna, scripture) go to Gemini; modern scenes go to Cloudflare. A prompt
  that names a deity/character (see ICONOGRAPHY_WORDS) is always routed to Gemini first regardless of slide.
  Unavailable providers (no key / quota exhausted) fall through to the remaining ones, then the web path.

9:16 on Cloudflare: SDXL-family models (`@cf/bytedance/stable-diffusion-xl-lightning`,
`@cf/stabilityai/stable-diffusion-xl-base-1.0`) accept width/height and render portrait natively;
`@cf/black-forest-labs/flux-1-schnell` documents only prompt+steps — the code sends dimensions anyway and
falls back to square + centre-crop if the API rejects them. Default model is SDXL-lightning for native 9:16.

Images are normalised to 1080x1920 (resize + centre crop) by fit_to_portrait(); API output carries no
visible watermark (Gemini API images carry SynthID only), so the detect→remove→regenerate loop is skipped
for them by the caller.

Verify current free-tier limits and model ids before relying on a provider — they change.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from output_paths import OUTPUT_DIR  # noqa: E402

QUOTA_PATH = OUTPUT_DIR / ".image-quota.json"
PORTRAIT = (1080, 1920)
HTTP_TIMEOUT = 120


# ── quota ledger ───────────────────────────────────────────────────────────────────────────────────────

def _ledger() -> Dict[str, Dict[str, int]]:
    try:
        return json.loads(QUOTA_PATH.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def used_today(provider: str) -> int:
    return int(_ledger().get(date.today().isoformat(), {}).get(provider, 0))


def record_use(provider: str, n: int = 1) -> None:
    led = _ledger()
    today = date.today().isoformat()
    led.setdefault(today, {})[provider] = int(led.get(today, {}).get(provider, 0)) + n
    for d in [d for d in led if d < today][:-7]:          # keep a week of history
        led.pop(d, None)
    QUOTA_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = QUOTA_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(led, indent=2))
    tmp.replace(QUOTA_PATH)


# ── image normalisation ────────────────────────────────────────────────────────────────────────────────

def fit_to_portrait(path: Path, size=PORTRAIT) -> bool:
    """Resize + centre-crop to 9:16 1080x1920. Returns False if PIL is unavailable."""
    try:
        from PIL import Image
    except ImportError:
        return False
    with Image.open(path) as im:
        im = im.convert("RGB")
        w, h = im.size
        tw, th = size
        scale = max(tw / w, th / h)
        im = im.resize((max(tw, round(w * scale)), max(th, round(h * scale))), Image.LANCZOS)
        w, h = im.size
        left, top = (w - tw) // 2, (h - th) // 2
        im = im.crop((left, top, left + tw, top + th))
        im.save(path, "PNG", optimize=True)
    return True


def _http(url: str, data: Optional[bytes] = None, headers: Optional[Dict[str, str]] = None, method: str = "POST"):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
        return resp.status, resp.headers.get("Content-Type", ""), resp.read()


# ── providers ──────────────────────────────────────────────────────────────────────────────────────────

class Provider:
    name = "base"
    daily_cap = 0

    def configured(self) -> bool:
        return False

    def available(self) -> bool:
        return self.configured() and used_today(self.name) < self.daily_cap

    def remaining(self) -> int:
        return max(0, self.daily_cap - used_today(self.name))

    def generate(self, prompt: str, out_path: Path) -> bool:   # pragma: no cover — network
        raise NotImplementedError

    def _finish(self, out_path: Path, data: bytes) -> bool:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(data)
        fit_to_portrait(out_path)
        record_use(self.name)
        return True


class GeminiApiProvider(Provider):
    """Gemini API image generation (same model family as the web UI you use today)."""
    name = "gemini-api"
    MODELS = ["gemini-2.5-flash-image", "gemini-2.5-flash-image-preview", "gemini-2.0-flash-preview-image-generation"]

    def __init__(self):
        self.key = os.environ.get("GEMINI_API_KEY", "").strip()
        self.daily_cap = int(os.environ.get("GITA_GEMINI_API_DAILY_CAP", "10"))
        env_model = os.environ.get("GITA_GEMINI_IMAGE_MODEL", "").strip()
        self.models = ([env_model] if env_model else []) + [m for m in self.MODELS if m != env_model]

    def configured(self) -> bool:
        return bool(self.key)

    def _call(self, model: str, prompt: str, with_aspect: bool) -> bytes:
        body: Dict[str, Any] = {
            "contents": [{"parts": [{"text": f"Generate a single portrait 9:16 image (1080x1920), ultra detailed, "
                                             f"best quality, no text, no captions, no logos, no watermark: {prompt}"}]}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
        }
        if with_aspect:
            body["generationConfig"]["imageConfig"] = {"aspectRatio": "9:16"}
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        status, _, raw = _http(url, json.dumps(body).encode(), {"Content-Type": "application/json", "x-goog-api-key": self.key})
        res = json.loads(raw)
        for cand in res.get("candidates", []):
            for part in (cand.get("content") or {}).get("parts", []):
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    return base64.b64decode(inline["data"])
        raise RuntimeError(f"no image part in response: {str(res)[:300]}")

    def generate(self, prompt: str, out_path: Path) -> bool:
        last = ""
        for model in self.models:
            for with_aspect in (True, False):          # imageConfig is not accepted by every model version
                try:
                    data = self._call(model, prompt, with_aspect)
                    print(f"      [gemini-api] {model} ok ({len(data) // 1024} KB)")
                    return self._finish(out_path, data)
                except urllib.error.HTTPError as e:
                    msg = e.read().decode(errors="replace")[:300]
                    last = f"{model}: HTTP {e.code} {msg}"
                    if e.code == 429:
                        print(f"      [gemini-api] rate limited / quota exhausted: {msg[:120]}")
                        record_use(self.name, self.daily_cap)          # stop trying today
                        return False
                    if e.code == 400 and with_aspect:
                        continue                                       # retry without imageConfig
                    if e.code == 404:
                        break                                          # next model
                    break
                except (urllib.error.URLError, RuntimeError, json.JSONDecodeError, TimeoutError) as e:
                    last = f"{model}: {e}"
                    break
        print(f"      [gemini-api] failed: {last}")
        return False


class CloudflareProvider(Provider):
    """Cloudflare Workers AI. Native 9:16 with SDXL-family models (width/height honoured); FLUX-schnell
    documents prompt+steps only — dimensions are attempted, then square + centre-crop as fallback."""
    name = "cloudflare"
    # portrait request size: multiples of 64, ≈ 9:16, within SDXL's comfortable range; upscaled to 1080x1920
    REQ_W, REQ_H = 896, 1600
    NEGATIVE = ("text, caption, letters, watermark, logo, signature, frame, border, extra fingers, deformed hands, "
                "distorted face, blurry, low quality")

    def __init__(self):
        self.account = os.environ.get("CF_ACCOUNT_ID", "").strip()
        self.token = os.environ.get("CF_API_TOKEN", "").strip()
        self.model = os.environ.get("GITA_CF_IMAGE_MODEL", "@cf/bytedance/stable-diffusion-xl-lightning")
        self.daily_cap = int(os.environ.get("GITA_CF_DAILY_CAP", "20"))

    def configured(self) -> bool:
        return bool(self.account and self.token)

    def _body(self, prompt: str, with_dims: bool) -> Dict[str, Any]:
        text = f"vertical portrait composition, cinematic, {prompt}"[:2000]
        if "flux" in self.model:
            body: Dict[str, Any] = {"prompt": text, "steps": int(os.environ.get("GITA_CF_STEPS", "6"))}
            if with_dims:
                body.update({"width": self.REQ_W, "height": self.REQ_H})
            return body
        body = {"prompt": text, "negative_prompt": self.NEGATIVE,
                "num_steps": int(os.environ.get("GITA_CF_STEPS", "8" if "lightning" in self.model else "20"))}
        if with_dims:
            body.update({"width": self.REQ_W, "height": self.REQ_H})
        return body

    def generate(self, prompt: str, out_path: Path) -> bool:
        url = f"https://api.cloudflare.com/client/v4/accounts/{self.account}/ai/run/{self.model}"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"}
        for with_dims in (True, False):
            try:
                status, ctype, raw = _http(url, json.dumps(self._body(prompt, with_dims)).encode(), headers)
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="replace")[:200]
                if e.code == 429:
                    print(f"      [cloudflare] rate limited / quota: {msg}")
                    record_use(self.name, self.daily_cap)
                    return False
                if e.code == 400 and with_dims:
                    print("      [cloudflare] model rejected width/height; retrying square (will centre-crop)")
                    continue
                print(f"      [cloudflare] HTTP {e.code}: {msg}")
                return False
            except (urllib.error.URLError, TimeoutError) as e:
                print(f"      [cloudflare] {e}")
                return False
            if "json" in ctype:
                res = json.loads(raw)
                img = (res.get("result") or {}).get("image")
                if not img:
                    print(f"      [cloudflare] no image: {str(res)[:200]}")
                    return False
                data = base64.b64decode(img)
            else:
                data = raw
            print(f"      [cloudflare] {self.model} ok ({len(data) // 1024} KB, {'portrait' if with_dims else 'square→crop'})")
            return self._finish(out_path, data)
        return False


class PollinationsProvider(Provider):
    """Keyless public endpoint (FLUX). Only used when listed explicitly in GITA_IMAGE_PROVIDERS."""
    name = "pollinations"

    def __init__(self):
        self.daily_cap = int(os.environ.get("GITA_POLLINATIONS_DAILY_CAP", "10"))

    def configured(self) -> bool:
        return "pollinations" in os.environ.get("GITA_IMAGE_PROVIDERS", "")

    def generate(self, prompt: str, out_path: Path) -> bool:
        q = urllib.parse.quote(f"no text, no logos: {prompt}"[:1500])
        url = f"https://image.pollinations.ai/prompt/{q}?width=1080&height=1920&nologo=true&seed={int(time.time()) % 100000}"
        try:
            _, ctype, raw = _http(url, method="GET")
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"      [pollinations] {e}")
            return False
        if not ctype.startswith("image/") or len(raw) < 20_000:
            print(f"      [pollinations] unexpected response ({ctype}, {len(raw)} bytes)")
            return False
        print(f"      [pollinations] ok ({len(raw) // 1024} KB)")
        return self._finish(out_path, raw)


class LocalPlaceholderProvider(Provider):
    """Offline/CI only (GITA_IMAGE_PROVIDERS=local): deterministic textured placeholder images so the rest of the
    pipeline (QA, render, review page) can run without any network. Never use for a posted reel."""
    name = "local"

    def __init__(self):
        self.daily_cap = 10_000

    def configured(self) -> bool:
        return "local" in os.environ.get("GITA_IMAGE_PROVIDERS", "")

    def generate(self, prompt: str, out_path: Path) -> bool:
        try:
            from PIL import Image, ImageDraw, ImageFilter
        except ImportError:
            return False
        import hashlib
        import random as _r
        seed = int(hashlib.sha1(prompt.encode()).hexdigest()[:8], 16)
        rnd = _r.Random(seed)
        base = tuple(rnd.randint(20, 90) for _ in range(3))
        im = Image.new("RGB", (1080, 1920), base)
        d = ImageDraw.Draw(im)
        for _ in range(40):                                    # soft blobs → some "detail" for the QA checks
            x, y, r = rnd.randint(-200, 1080), rnd.randint(-200, 1920), rnd.randint(120, 520)
            col = tuple(min(255, c + rnd.randint(10, 120)) for c in base)
            d.ellipse([x, y, x + r, y + r], fill=col)
        im = im.filter(ImageFilter.GaussianBlur(60))
        noise = Image.effect_noise((1080, 1920), 18).convert("RGB")
        im = Image.blend(im, noise, 0.12)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        im.save(out_path, "PNG")
        print(f"      [local] placeholder image ({prompt[:50]}…)")
        record_use(self.name)
        return True


ALL = {"gemini-api": GeminiApiProvider, "cloudflare": CloudflareProvider, "pollinations": PollinationsProvider,
       "local": LocalPlaceholderProvider}

DEFAULT_ROUTING = "gemini-api:speaker,stanza,context,arc,hook,english;cloudflare:daily_life,apply_today"
ICONOGRAPHY_WORDS = ("krishna", "arjuna", "vishnu", "shiva", "deity", "god ", "lord ", "divine form", "chariot",
                     "kurukshetra", "flute", "peacock feather", "sanjaya", "dhritarashtra", "avatar", "temple idol")


def parse_routing(spec: Optional[str] = None) -> Dict[str, str]:
    """'prov:slide,slide;prov:slide' → {slide_prefix: provider}."""
    out: Dict[str, str] = {}
    for part in (spec if spec is not None else os.environ.get("GITA_IMAGE_ROUTING", DEFAULT_ROUTING)).split(";"):
        if ":" not in part:
            continue
        prov, slides = part.split(":", 1)
        for sl in slides.split(","):
            if sl.strip():
                out[sl.strip()] = prov.strip()
    return out


def route(slide: str, prompt: str, providers: List[Provider], routing: Optional[Dict[str, str]] = None) -> List[Provider]:
    """Order providers for this slide: the routed one first (Gemini forced for iconography prompts),
    then the rest in configured order. Availability (key/quota) is checked by the caller."""
    routing = routing if routing is not None else parse_routing()
    low = prompt.lower()
    preferred = None
    if any(w in low for w in ICONOGRAPHY_WORDS):
        preferred = "gemini-api"
    else:
        for prefix, prov in routing.items():
            if slide == prefix or slide.startswith(prefix):
                preferred = prov
                break
    first = [p for p in providers if p.name == preferred]
    return first + [p for p in providers if p.name != preferred]


def providers_from_env() -> List[Provider]:
    order = [p.strip() for p in os.environ.get("GITA_IMAGE_PROVIDERS", "gemini-api,cloudflare").split(",") if p.strip()]
    out: List[Provider] = []
    for name in order:
        cls = ALL.get(name)
        if cls is None:
            print(f"      [providers] unknown provider '{name}' ignored")
            continue
        prov = cls()
        if prov.configured():
            out.append(prov)
    return out


def status_line() -> str:
    provs = providers_from_env()
    if not provs:
        return "no direct image providers configured (web path only)"
    return ", ".join(f"{p.name}: {p.remaining()}/{p.daily_cap} left today" for p in provs)


if __name__ == "__main__":
    print(status_line())
