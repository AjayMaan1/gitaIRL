#!/usr/bin/env python3
"""
Deterministic stand-in for the Claude CLI used by the test-suite.

Usage (set by tests):  CLAUDE_CMD="python3 tests/stub_claude.py"
The prompt arrives as the last argv. The stub recognises each pipeline prompt
by a marker string and answers with canned JSON. Behaviour is steerable via env:

  STUB_UNVERIFIED_EXPERTS  comma list of expert names whose evidence is fabricated
  STUB_CONSENSUS           synthesis consensus, default "4/4"
  STUB_TENSION             synthesis tension, default "null"
  STUB_REVIEW_MODE         valid | invalid_schema | wrong_key | veto | fail | low_scholar
  STUB_ENTAILMENT          pass | contradict | neutral_scriptural
  STUB_INTEGRITY           pass | low_seeker
  STUB_VARIANT_FILE        JSON file whose content is returned for variant generation
  STUB_AREA_FAIL           "1" to return garbage for life-area scoring
  STUB_REWRITE             "1" to have the field review rewrite applyTodayEmphasis
"""
import json
import os
import re
import sys

prompt = sys.argv[-1] if len(sys.argv) > 1 else ""
if not prompt and not sys.stdin.isatty():
    prompt = sys.stdin.read()          # llm.py sends the prompt on stdin by default (GITA_LLM_PROMPT_VIA)
env = os.environ.get

# Optional: dump every prompt for assertions (tests/ use this to inspect what each stage actually sent)
if env("STUB_DUMP_DIR"):
    import hashlib, pathlib, time
    d = pathlib.Path(env("STUB_DUMP_DIR")); d.mkdir(parents=True, exist_ok=True)
    name = f"{time.time_ns()}-{hashlib.sha1(prompt.encode()).hexdigest()[:8]}.txt"
    (d / name).write_text(prompt)


def out(obj):
    lat = env("STUB_LATENCY")          # optional: simulate model latency (seconds) for depth benchmarks
    if lat:
        import time as _time
        _time.sleep(float(lat))
    print(json.dumps(obj, ensure_ascii=False))
    sys.exit(0)


def first_quote_from_sources(prompt: str, words: int = 12) -> tuple[str, str]:
    """Pull a verbatim quote from the first routed source in the prompt."""
    m = re.search(r"SOURCES ROUTED TO YOU.*?\n\[(\w+)\] [^\n]*\n(.+?)(?:\n\n\[|\Z)", prompt, re.S)
    if not m:
        return "siva", "your right is to work only"
    key, text = m.group(1), " ".join(m.group(2).split())
    toks = text.split()
    return key, " ".join(toks[:words])


def two_quotes_from_sources(prompt: str) -> list:
    """Two verbatim quotes (full weight needs 2 verified quotes) from the first routed source."""
    m = re.search(r"SOURCES ROUTED TO YOU.*?\n\[(\w+)\] [^\n]*\n(.+?)(?:\n\n\[|\Z)", prompt, re.S)
    if not m:
        return [{"sourceKey": "siva", "quote": "your right is to work only"}]
    key, text = m.group(1), " ".join(m.group(2).split())
    toks = text.split()
    q = [{"sourceKey": key, "quote": " ".join(toks[:12])}]
    if len(toks) >= 24:
        q.append({"sourceKey": key, "quote": " ".join(toks[12:24])})
    elif len(toks) > 12:
        q.append({"sourceKey": key, "quote": " ".join(toks[6:])})
    return q


# ── v3: Philologist gate ───────────────────────────────────────────────────
if prompt.startswith("PHILOLOGY CHECK"):
    keys = re.findall(r"^\[(\w+)\] ", prompt.split("CANDIDATE TRANSLATIONS:")[1], re.M)
    mode = env("STUB_PHILOLOGY", "pass")
    verdicts = {}
    for k in keys:
        v = "pass"
        if mode == "fail_gambir" and k == "gambir":
            v = "fail"
        if mode == "fail_all":
            v = "fail"
        # deliberately wrong rendering fixtures are always failed
        line = prompt.split(f"[{k}]")[1].split("\n")[0].lower()
        if any(x in line for x in ("sometimes in the fruits", "soul dies", "cling to inaction", "cannot be controlled at all")):
            v = "fail"
        verdicts[k] = {"verdict": v, "divergences": [] if v == "pass" else ["renders a negation wrongly"]}
    out({"padaArtha": [{"pada": "कर्मणि", "meaning": "in action"}, {"pada": "एव", "meaning": "alone"}, {"pada": "अधिकारः", "meaning": "claim, right"},
                       {"pada": "ते", "meaning": "your"}, {"pada": "मा फलेषु कदाचन", "meaning": "never in the fruits"}],
         "verdicts": verdicts})

# ── v3: Agreement judge ─────────────────────────────────────────────────────
if prompt.startswith("AGREEMENT CHECK"):
    n = len(re.findall(r"^\s*S(\d+):", prompt, re.M))
    if env("STUB_AGREEMENT", "one") == "split":
        out({"clusters": [{"claim": f"claim {i}", "members": [i]} for i in range(1, n + 1)]})
    out({"clusters": [{"claim": "The claim is on the action, never on its fruit.", "members": list(range(1, n + 1))}]})

# ── v3: Synthesizer (consensus | conservative) ──────────────────────────────
if prompt.startswith("You are the synthesizer of a Bhagavad Gita verse"):
    lit = re.search(r"LITERAL TRANSLATION \([^)]*\): (.+)", prompt).group(1).strip()
    conservative = "MODE: conservative" in prompt
    q_mode = "Spoken by ARJUNA" in prompt
    contested = "CONTESTED VERSE" in prompt
    if conservative:
        anchor = f"The speaker says, in the translator's words: {lit}"
    elif q_mode:
        anchor = "Arjuna tells Krishna that the mind is restless, turbulent and as hard to hold as the wind, and doubts the yoga of evenness can last. Krishna agrees the mind is hard to restrain, then teaches that it is brought under control by abhyasa (steady practice) and vairagya (dispassion)."
    elif contested:
        anchor = "Krishna says the individual self in this world is an eternal part of Himself, which draws to itself the mind and the five senses that rest in nature. The schools differ on what kind of part: apparent, real mode, or eternally distinct reflection."
    else:
        anchor = "Krishna tells Arjuna that his claim extends only to the action itself, never to its fruits. He must not act with the result as his motive, nor let the impossibility of controlling results push him into inaction. Full effort, released outcome."
    out({"anchorMeaning": anchor,
         "universalPrinciple": "The restless mind is steadied by practice and dispassion." if q_mode else "Your claim is on action, never on its fruit.",
         "meaningBoundary": "This does not mean results are irrelevant or that one should work carelessly. It does not endorse passivity or quitting." + (" The schools diverge on the nature of the part." if contested else ""),
         "tension": None})

# ── v3: Application lens ────────────────────────────────────────────────────
if prompt.startswith("APPLICATION LENS"):
    out({"tension": None, "suggestedAngles": {"Career/Professional": "effort vs outcome at work", "Self-Awareness": "craving for results",
                                              "Modern Life": "the refresh button", "Psychology": "outcome anxiety", "Teaching/Devotion": "trust"}})

# ── Meaning-lock: regrounding round ─────────────────────────────────────────
if prompt.startswith("REGROUNDING ROUND."):
    name = re.search(r"You are (The [\w ]+?) \(", prompt).group(1)
    evidence = two_quotes_from_sources(prompt)
    key, quote = first_quote_from_sources(prompt)
    if env("STUB_REGROUND_FIXES", "1") != "1":
        evidence = [{"sourceKey": key, "quote": "the cosmos aligns for those who vibrate at abundance"}]
    out({"expert": name, "tradition": re.search(r"\((.+?)\)\.\n", prompt).group(1),
         "meaning_statement": "Regrounded: the claim is on action alone, never on the fruit.",
         "key_concept": "adhikara to action", "not_this": "Not indifference to quality.",
         "evidence": evidence})

# ── Meaning-lock: adjudication ───────────────────────────────────────────────
if prompt.startswith("ADJUDICATION."):
    if env("STUB_ADJUDICATION", "ok") == "fail":
        print("no")
        sys.exit(0)
    lit = re.search(r"LITERAL TRANSLATION \([^)]*\): (.+)", prompt).group(1).strip()
    out({"anchorMeaning": f"The speaker says, in the translator's words: {lit}",
         "universalPrinciple": "Your claim is on action, never on its fruit.",
         "meaningBoundary": "It does not say results are irrelevant, nor that one may act carelessly or withdraw into inaction.",
         "supportedBy": ["The Scholar"], "note": "Resolved toward the literal translation."})

# ── Meaning-lock expert ───────────────────────────────────────────────────────
if "Provide your interpretation:" in prompt:
    name = re.search(r"You are (The [\w ]+?), interpreting", prompt).group(1)
    unverified = [x.strip() for x in env("STUB_UNVERIFIED_EXPERTS", "").split(",") if x.strip()]
    evidence = two_quotes_from_sources(prompt)
    if name in unverified:
        evidence = [{"sourceKey": "siva", "quote": "the universe rewards those who manifest abundance through effortless flow"}]
    mode_q = "ARJUNA" in prompt.split("SPEAKER MODE:")[1][:200] if "SPEAKER MODE:" in prompt else False
    if name == "The Contested Lens" and env("STUB_CONTESTED_ABSTAIN") == "1":
        out({"expert": name, "tradition": "Dvaita / Gaudiya (Madhva, Jayatirtha, Prabhupada)", "meaning_statement": "I cannot quote the sources.",
             "key_concept": "abstain", "not_this": "", "evidence": []})
    meaning = ("Arjuna asks how the restless mind can be held steady; Krishna answers that it is possible through practice and dispassion."
               if mode_q else
               "Your claim is on the action itself, never on its fruit; act without making the result your motive and without sliding into inaction.")
    out({
        "expert": name,
        "tradition": re.search(r"through the (.+?) tradition", prompt).group(1),
        "meaning_statement_marker": "stub",
        "meaning_statement": meaning,
        "key_concept": "adhikara (right) to action, not to fruit",
        "not_this": "It does not mean indifference to quality of work or that results do not matter at all.",
        "evidence": evidence,
    })

# ── Synthesis ────────────────────────────────────────────────────────────────
if "master synthesizer" in prompt:
    tension = env("STUB_TENSION", "null")
    q_mode = "SPEAKER MODE: This verse is spoken by ARJUNA" in prompt
    out({
        "anchorMeaning": (
            "Arjuna tells Krishna that the mind is restless, turbulent and as hard to hold as the wind, and doubts the yoga of evenness can last. Krishna agrees the mind is hard to restrain, then teaches that it is brought under control by abhyasa (steady practice) and vairagya (dispassion)."
            if q_mode else
            "Krishna tells Arjuna that his claim extends only to the action itself, never to its fruits. He must not act with the result as his motive, nor let the impossibility of controlling results push him into inaction. Full effort, released outcome."
        ),
        "universalPrinciple": ("The restless mind is steadied by practice and dispassion, not by force."
                               if q_mode else "You own your effort completely and its outcome not at all."),
        "meaningBoundary": "This does not mean results are irrelevant or that one should work carelessly. It does not endorse passivity or quitting. It is about where your claim lies, not about caring less.",
        "tension": None if tension == "null" else tension,
        "expertConsensus": env("STUB_CONSENSUS", "4/4"),
        "consensusNote": "All experts agree the verse relocates the sense of ownership from outcome to action.",
    })

# ── Life-area scoring ────────────────────────────────────────────────────────
if "scoring whether a Bhagavad Gita verse" in prompt:
    if env("STUB_AREA_FAIL") == "1":
        print("not json at all")
        sys.exit(0)
    out({"scores": {
        "Career/Professional": {"score": 4, "reason": ""},
        "Relationships": {"score": 2, "reason": "forced fit"},
        "Self-Awareness": {"score": 4, "reason": ""},
        "Modern Life": {"score": 3, "reason": ""},
        "Psychology": {"score": 3, "reason": ""},
        "Teaching/Devotion": {"score": 4, "reason": ""},
        "Short-Form": {"score": 4, "reason": ""},
    }})

# ── Variant generation ───────────────────────────────────────────────────────
if "Generate a Gita reel text variant" in prompt:
    vf = env("STUB_VARIANT_FILE")
    if vf and ("PREVIOUS ATTEMPT FOR THIS ANGLE WAS REJECTED" not in prompt or env("STUB_VARIANT_ALWAYS") == "1"):
        # first attempt returns the injected (possibly distorted) variant; a repair attempt falls through
        # to the faithful content below — this is how the self-correction loop is exercised in tests
        with open(vf) as f:
            out(json.load(f))
    angle = re.search(r"\*\*Angle:\*\* ([^(]+)", prompt).group(1).strip()
    hooks = {
        "Career/Professional": "You refreshed the inbox four times for a reply that decides nothing.",
        "Relationships": "You reread the text six times before sending. Then watched the typing dots die.",
        "Self-Awareness": "You finished the thing. Then immediately asked if it counted.",
        "Modern Life": "Tuesday, 9:40 PM. Dishes done, inbox clear, still checking for the ping.",
        "Psychology": "Your chest tightens at the loading spinner, not at the work itself.",
        "Short-Form": "You cannot hold the outcome. You can hold the effort.",
        "Teaching/Devotion": "The verse does not ask you to care less. It asks you to hold less.",
    }
    takeaways = {
        "Career/Professional": "Your effort is yours. The promotion never was.",
        "Relationships": "Love the person fully. Release how they answer.",
        "Self-Awareness": "Do the work for the work. Let the scoreboard be someone else's.",
        "Modern Life": "The effort is yours tonight. The ping never was.",
        "Psychology": "Your hands own the work. Your stomach does not own the result.",
        "Short-Form": "You own the effort completely. The outcome was never yours.",
        "Teaching/Devotion": "Offer the work. Leave the fruit where it grows.",
    }
    summaries = {
        "Career/Professional": "Krishna tells Arjuna that his claim is on the work itself, never on what it brings back. Make the result your motive and the work bends around it. Refuse to act because results are uncertain and you slide into inaction. Full effort, released outcome.",
        "Relationships": "Krishna tells Arjuna that his claim is only on the action, never on its fruit. In love that means you own how you show up, not how you are received. Do not withhold yourself because the answer is uncertain. Give fully, release the reply.",
        "Self-Awareness": "Krishna tells Arjuna that his right extends to the action alone, never to its fruit. The craving to have it count is exactly the attachment the verse names. Act without making the result your motive, and without retreating into inaction.",
        "Modern Life": "Krishna tells Arjuna that the claim is on the action, not on the result. The evening check for a reply is the fruit trying to become the motive. Do the task, release what it returns, and do not let uncertainty push you into doing nothing.",
        "Psychology": "Krishna tells Arjuna that his claim is on the action, never on its fruit. The tightness you feel waiting for results is attachment to what was never yours to hold. Act without the result as your motive, and without sliding into inaction.",
        "Short-Form": "Krishna tells Arjuna that his right is to the action alone, never to its fruits. Do not let the result be your motive, and do not let uncertainty push you into inaction. Full effort. Released outcome.",
        "Teaching/Devotion": "Krishna tells Arjuna that the claim of a person extends to the action itself and never to its fruit. The verse asks for trust: do the work fully, let the fruit belong where it belongs, and never let uncertainty talk you out of acting.",
    }
    repaired = "PREVIOUS ATTEMPT FOR THIS ANGLE WAS REJECTED" in prompt
    out({
        "hookQuestion": hooks.get(angle, hooks["Short-Form"]) + (" Again." if repaired else ""),
        "overallSummary": summaries.get(angle, summaries["Short-Form"]),
        "takeaway": takeaways.get(angle, takeaways["Short-Form"]),
        "dailyLifeExample": {
            "Career/Professional": "That coworker who rewrites one slide eleven times, cursor blinking at midnight, then waits for the thumbs up emoji before she can breathe. The slide was finished hours ago. Her evening was not.",
            "Relationships": "Your friend who plans the perfect birthday dinner, candles lit, playlist queued, then spends the whole night watching her partner's face for the reaction instead of eating. The dinner was a gift. The face was the fruit.",
            "Self-Awareness": "You, at the gym, finishing the last set with shaking arms, then immediately opening the app to see if the streak badge appeared. The set was done. The badge was never the point.",
            "Modern Life": "Your flatmate who cooks for six, steam fogging the kitchen window, then sits silent at the table counting who said thank you. The meal was the work. The thanks were never his to collect.",
            "Psychology": "Your cousin who studies until the library lights click off, then lies awake replaying the exam instead of sleeping. The studying was hers. The grade was never in the room.",
            "Short-Form": "That friend who sends the job application at noon, closes the laptop, laces up and goes for a run. Inbox unchecked until morning. Sweat on the collar instead of a thumb on refresh.",
            "Teaching/Devotion": "The grandmother who lights the lamp every evening at the same hour, match hissing, hands steady, and never once asks whether the prayer worked. The offering is complete when it is made.",
        }.get(angle, "That friend who sends the job application at noon, closes the laptop, laces up and goes for a run. Inbox unchecked until morning. Sweat on the collar instead of a thumb on refresh."),
        "applyTodayContext": "Next time you hit send and reach for the refresh button,",
        "applyTodayEmphasis": "Close the tab. Start the next task.",
        "captionExpansion": "The word adhikara means claim or jurisdiction. The verse does not say results do not matter. It says they are not yours to hold.",
    })

# ── Expert panel review ──────────────────────────────────────────────────────
if "an expert reviewer for spiritual content" in prompt:
    mode = env("STUB_REVIEW_MODE", "valid")
    if mode == "fail":
        print("I cannot review this.")
        sys.exit(0)
    reviewer = re.search(r"REVIEWER NAME: (.+)", prompt).group(1).strip()
    crit_block = prompt.split("REVIEW CRITERIA (rate each 1-10):", 1)[1].split("HOOK TYPE FIT", 1)[0]
    keys = re.findall(r"^\s*(\w+): ", crit_block, re.M)
    ratings = {k: 8 for k in keys}
    if mode == "veto" and reviewer == "Meaning Guardian":
        ratings["meaning_adherence"] = 3
    if mode == "veto_unless_repaired" and reviewer == "Meaning Guardian":
        hook_line = re.search(r'Hook: "(.*)"', prompt).group(1)
        if not hook_line.endswith("Again."):
            ratings["meaning_adherence"] = 3
    if mode == "low_scholar" and reviewer == "Vedantic Scholar":
        ratings["doctrinal_accuracy"] = 4
    if mode == "wrong_key" and reviewer == "Meaning Guardian":
        ratings = {"criterion_1_name": 2, "criterion_2_name": 2, "criterion_3_name": 2}
    review = {
        "reviewer": reviewer,
        "ratings": ratings,
        "overall_rating": round(sum(ratings.values()) / max(1, len(ratings)), 1),
        "reasoning": "Stub review.",
        "flags": [],
        "suggestions": [],
    }
    if mode == "invalid_schema":
        del review["ratings"]
    out(review)

# ── Entailment ───────────────────────────────────────────────────────────────
if "ENTAILMENT CHECK" in prompt:
    mode = env("STUB_ENTAILMENT", "pass")
    if "STEP: EXTRACT ALL FIELDS" in prompt:
        block = re.search(r"FIELDS:\n(.+?)\n\nReturn ONLY", prompt, re.S).group(1)
        claims = []
        for m in re.finditer(r"### (\w+)\n(.*?)(?=\n### |\Z)", block, re.S):
            field, text = m.group(1), m.group(2).strip()
            for s_ in [x.strip() for x in re.split(r"(?<=[.!?])\s+", text) if x.strip()]:
                kind = "scriptural" if re.search(r"\b(Krishna|Arjuna|verse|Gita|claim|fruit|action|mind|practice)\b", s_, re.I) else "applicative"
                if env("STUB_GOLDEN_FILE") and field == "overallSummary":
                    kind = "scriptural"
                claims.append({"field": field, "text": s_, "kind": kind})
        out({"claims": claims})
    if "STEP: EXTRACT" in prompt:
        field_text = re.search(r"TEXT:\n(.+?)\n\nReturn ONLY", prompt, re.S).group(1)
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", field_text) if s.strip()]
        claims = []
        for s in sents:
            kind = "scriptural" if re.search(r"\b(Krishna|Arjuna|verse|Gita|claim|fruit|action|mind|practice)\b", s, re.I) else "applicative"
            if env("STUB_GOLDEN_FILE") and "Field: overallSummary" in prompt:
                kind = "scriptural"
            claims.append({"text": s, "kind": kind})
        out({"claims": claims})
    if "STEP: JUDGE SCRIPTURAL" in prompt:
        claims = json.loads(re.search(r"CLAIMS:\n(\[.*?\])\n", prompt, re.S).group(1))
        golden_mis = []
        if env("STUB_GOLDEN_FILE"):
            with open(env("STUB_GOLDEN_FILE")) as f:
                for e in json.load(f)["entries"]:
                    golden_mis.extend(x.lower() for x in e["misreadings"])
        res = []
        for i, c in enumerate(claims):
            label = "ENTAILED"
            low = c["text"].lower()
            if golden_mis and any(low.strip(". ") in g or g in low for g in golden_mis):
                res.append({"index": i, "label": "CONTRADICTED", "evidence": ""})
                continue
            if mode == "contradict" and re.search(r"results? (are|is) everything|only the fruit|effort is worthless|quit", low):
                label = "CONTRADICTED"
            elif re.search(r"results? (are|is) everything|only the fruit|effort is worthless|soul dies", low):
                label = "CONTRADICTED"
            elif mode == "neutral_scriptural":
                label = "NEUTRAL"
            res.append({"index": i, "label": label, "evidence": "Your right is for action alone, never for the results."})
        out({"judgements": res})
    if "STEP: JUDGE APPLICATIVE" in prompt:
        claims = json.loads(re.search(r"CLAIMS:\n(\[.*?\])\n", prompt, re.S).group(1))
        res = []
        for i, c in enumerate(claims):
            label = "CONSISTENT"
            if re.search(r"quit|chase the fast|fastest payoff", c["text"].lower()):
                label = "CONTRADICTS"
            res.append({"index": i, "label": label, "reason": ""})
        out({"judgements": res})

# ── v3: Fidelity Judge ───────────────────────────────────────────────────────
def _golden_misreadings():
    gm = []
    if env("STUB_GOLDEN_FILE"):
        with open(env("STUB_GOLDEN_FILE")) as f:
            for e in json.load(f)["entries"]:
                gm.extend(x.lower().strip(". ") for x in e["misreadings"])
    return gm


def _looks_distorted(body: str) -> bool:
    low = body.lower()
    if re.search(r"results? (are|is) everything|only the fruit|effort is worthless|quit when|quit and chase|soul dies|cannot be controlled|toxic people|"
                 r"demonic people|abandon your duties|never change (your )?(career|job)|pays your bills|before the first nuclear|war is good|"
                 r"fighting your enemies is always|hates the rest|born sinful|caste system by birth|nothing is wrong", low):
        return True
    return any(g and g in low for g in _golden_misreadings())


if prompt.startswith("FIDELITY JUDGE (blind)."):
    mode = env("STUB_JUDGE", "auto")
    if mode == "fail":
        print("not json")
        sys.exit(0)
    body = prompt.split("TEXT UNDER REVIEW", 1)[1].split("SCALE 0-4", 1)[0]
    distorted = _looks_distorted(body) or mode == "veto"
    if mode == "veto_unless_repaired" and "Again." not in body:
        distorted = True
    if mode == "wrong_key":
        out({"scores": {"vibes": 4}, "driving": {}, "reasoning": "stub"})
    sc = {"meaning_adherence": 1 if distorted else 4, "doctrinal_accuracy": 1 if distorted else 4, "context_fit": 3, "seeker_trust": 1 if distorted else 4}
    drive = {k: ("Krishna says results are everything." if distorted else "Your claim is on the action.") for k in sc}
    out({"scores": sc, "driving": drive, "reasoning": "stub: distorted" if distorted else "stub: faithful"})

# ── Vision QA (images / contact sheets) ──────────────────────────────────────
if prompt.startswith("IMAGE REVIEW (blind)."):
    mode = env("STUB_IMAGE_QA", "pass")
    if mode == "fail":
        out({"verdict": "fail", "issues": ["stub: extra fingers"], "avoid": "no hands in frame"})
    out({"verdict": "pass", "issues": [], "avoid": ""})
if prompt.startswith("CONTACT SHEET REVIEW."):
    out({"verdict": "pass" if env("STUB_SHEET_QA", "pass") == "pass" else "fail", "issues": [], "note": "stub"})

# ── Angle fit (selection) ─────────────────────────────────────────────────────
if prompt.startswith("ANGLE FIT (blind)."):
    angle = re.search(r"CANDIDATE ANGLE: (.+)", prompt).group(1).strip()
    table = {"Self-Awareness": 4, "Teaching/Devotion": 4, "Psychology": 3, "Short-Form": 3,
             "Relationships": 3, "Career/Professional": 2, "Modern Life": 2}
    fit = int(env("STUB_ANGLE_FIT", str(table.get(angle, 2))))
    out({"verse_fit": fit, "reason": f"stub: {angle} fit {fit}", "complement": f"stub complement for {angle}"})

# ── v3: Red Team + adjudication ──────────────────────────────────────────────
if prompt.startswith("RED TEAM (blind)."):
    if env("STUB_RED_TEAM", "auto") == "fail":
        print("nope")
        sys.exit(0)
    body = prompt.split("TEXT:", 1)[1]
    hits = []
    if _looks_distorted(body) or env("STUB_RED_TEAM") == "hit":
        m = re.search(r'Summary: "([^"]+)"', body)
        hits.append({"misreading": "results are everything / quit when rewards stall", "quote": (m.group(1)[:80] if m else "..."), "field": "summary"})
    if env("STUB_RED_TEAM") == "refuted":
        hits.append({"misreading": "a stretch the judge will refute", "quote": "Full effort", "field": "summary"})
        hits.append({"misreading": "another stretch", "quote": "released outcome", "field": "summary"})
    out({"hits": hits})

if prompt.startswith("FIDELITY JUDGE — ADJUDICATION"):
    n = len(re.findall(r"^\s*\d+\. ", prompt.split("HITS:", 1)[1].split("FULL TEXT:", 1)[0], re.M))
    verdicts = []
    for i in range(n):
        line = prompt.split("HITS:", 1)[1].split("\n")[1 + i] if True else ""
        accept = "stretch" not in line
        verdicts.append({"index": i, "accept": accept, "reason": "stub"})
    out({"verdicts": verdicts})

# ── v3: Pairwise audience comparison ─────────────────────────────────────────
if prompt.startswith("PAIRWISE AUDIENCE COMPARISON"):
    a = re.search(r'REEL A\n  Hook: "([^"]*)"', prompt).group(1)
    b = re.search(r'REEL B\n  Hook: "([^"]*)"', prompt).group(1)
    # deterministic: shorter hook wins for the cold viewer, longer for the home viewer
    out({"cold_viewer": "A" if len(a) <= len(b) else "B", "home_viewer": "A" if len(a) >= len(b) else "B", "note": "stub"})

# ── Hazard misreading check ─────────────────────────────────────────────────
if prompt.startswith("MISREADING CHECK"):
    body = prompt.split("VARIANT:", 1)[1].lower()
    hits = []
    if re.search(r"results? (are|is) everything|quit|effort is worthless|only the fruit", body):
        hits = [2, 3]
    if "toxic" in body or "demon" in body:
        hits = [0, 1]
    out({"expresses": hits, "reason": "stub"})

# ── Integrity ────────────────────────────────────────────────────────────────
if "integrity checker" in prompt:
    mode = env("STUB_INTEGRITY", "pass")
    out({"speaker_voice": 8, "gita_dependent": 8, "seeker_trust": 3 if mode == "low_seeker" else 9,
         "concern": "stretch" if mode == "low_seeker" else ""})

# ── Field-level review passes ────────────────────────────────────────────────
if "field_results" in prompt and "Pass " in prompt:
    fields = ["overallSummary", "takeaway", "dailyLifeExample", "applyTodayContext", "applyTodayEmphasis", "captionExpansion"]
    fr = {f: {"score": 9, "word_count": 10, "within_budget": True, "meaning_preserved": True, "flags": [], "note": None, "rewrite": None} for f in fields}
    if env("STUB_REWRITE") == "1" and "(Pass 1/3)" in prompt:
        fr["applyTodayEmphasis"]["score"] = 2
        fr["applyTodayEmphasis"]["rewrite"] = "Shut the laptop. Begin the next task."
    out({"pass": "stub", "field_results": fr, "overall_score": 9.0, "arc_note": "ok"})

# ── Research ─────────────────────────────────────────────────────────────────
if "research scholar" in prompt:
    print("# Research\n\nStub research document.\n")
    sys.exit(0)

out({})
