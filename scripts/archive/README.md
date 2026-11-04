# Archived scripts

`generate_krishna_tts*.py` — retired by the fidelity audit (finding C6). They generated
first-person "Lord Krishna persona" Hinglish scripts from a topic prompt with no verse grounding
and no review. Kept for reference only. Replacement: `scripts/generate_narration.py`.

`expert_panel_review.py`, `field_level_review.py` — retired by Review Chain v3 (DESIGN-REVIEW-CHAIN-V3.md):
the weighted six-persona panel and the Surgeon/Poet/Reader rewrite passes. Replaced by `screen_variants.py`
(lint + source entailment), `review_variants.py` (Fidelity Judge + Red Team + pairwise rank) and the
regenerate-with-feedback repair loop in `daily_pipeline.py`.
