"""Provider routing + request bodies (no network)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import image_providers as ip  # noqa: E402


class _P(ip.Provider):
    def __init__(self, name, cap=10):
        self.name, self.daily_cap = name, cap

    def configured(self):
        return True


def test_parse_routing_default_and_custom():
    r = ip.parse_routing(ip.DEFAULT_ROUTING)
    assert r["daily_life"] == "cloudflare" and r["speaker"] == "gemini-api" and r["english"] == "gemini-api"
    assert ip.parse_routing("cloudflare:hook;gemini-api:stanza") == {"hook": "cloudflare", "stanza": "gemini-api"}


def test_route_by_slide_prefix_and_iconography_override():
    provs = [_P("gemini-api"), _P("cloudflare")]
    routing = ip.parse_routing(ip.DEFAULT_ROUTING)
    assert [p.name for p in ip.route("daily_life", "a woman at a laptop at 2am", provs, routing)] == ["cloudflare", "gemini-api"]
    assert [p.name for p in ip.route("english_2", "misty river at dawn", provs, routing)] == ["gemini-api", "cloudflare"]
    # a modern-scene slide whose prompt names Krishna is forced to Gemini (iconography)
    assert [p.name for p in ip.route("apply_today", "Krishna's hand on Arjuna's shoulder", provs, routing)][0] == "gemini-api"
    # unknown slide keeps configured order
    assert [p.name for p in ip.route("mystery", "x", provs, routing)] == ["gemini-api", "cloudflare"]


def test_cloudflare_bodies_portrait_then_square(monkeypatch):
    monkeypatch.setenv("CF_ACCOUNT_ID", "acc"); monkeypatch.setenv("CF_API_TOKEN", "tok")
    monkeypatch.delenv("GITA_CF_IMAGE_MODEL", raising=False)
    cf = ip.CloudflareProvider()
    assert "lightning" in cf.model                                  # SDXL-lightning: native 9:16
    b = cf._body("temple at dusk", with_dims=True)
    assert (b["width"], b["height"]) == (896, 1600) and "negative_prompt" in b and "num_steps" in b
    assert "width" not in cf._body("temple at dusk", with_dims=False)
    monkeypatch.setenv("GITA_CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
    fl = ip.CloudflareProvider()
    b = fl._body("temple", True)
    assert b["steps"] <= 8 and "negative_prompt" not in b and b["width"] == 896


def test_quota_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(ip, "QUOTA_PATH", tmp_path / "q.json")
    p = _P("gemini-api", cap=2)
    assert p.available() and p.remaining() == 2
    ip.record_use("gemini-api"); ip.record_use("gemini-api")
    assert not p.available() and p.remaining() == 0


def test_fit_to_portrait_crops_square_to_9_16(tmp_path):
    from PIL import Image
    src = tmp_path / "sq.png"
    Image.new("RGB", (1024, 1024), (10, 20, 30)).save(src)
    assert ip.fit_to_portrait(src)
    assert Image.open(src).size == (1080, 1920)
