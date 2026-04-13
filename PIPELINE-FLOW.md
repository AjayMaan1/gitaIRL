# Gita IRL: Complete Pipeline Flow Diagrams

> Every step, every decision, every retry, every API call, every file read/write.
> All diagrams render natively on GitHub.

---

## Table of Contents

1. [Master Pipeline Overview](#1-master-pipeline-overview)
2. [Step 0: Initialize](#2-step-0-initialize)
3. [Step 1: Fetch + Preprocess](#3-step-1-fetch--preprocess)
4. [Step 2: Strategy + Structure Selection](#4-step-2-strategy--structure-selection)
5. [Step 3a: Generate Text Variants](#5-step-3a-generate-text-variants)
6. [Step 3b: 7 Expert Text Panel](#6-step-3b-7-expert-text-panel)
7. [Step 3c: Present + User Selects](#7-step-3c-present--user-selects)
8. [Step 3d: Create Version JSONs + Field Review](#8-step-3d-create-version-jsons--field-review)
9. [Step 4: Content QA Gate](#9-step-4-content-qa-gate)
10. [Step 5a: Generate Image Prompts](#10-step-5a-generate-image-prompts)
11. [Step 5b: 3 Expert Image Panel](#11-step-5b-3-expert-image-panel)
12. [Step 5c-e: Generate Images + Verify](#12-step-5c-e-generate-images--verify)
13. [Step 6: Render All Versions](#13-step-6-render-all-versions)
14. [Step 7: QA + Final Cut + Present](#14-step-7-qa--final-cut--present)
15. [Step 8: Post + Log](#15-step-8-post--log)
16. [Step 9: Calibration Feedback Loop](#16-step-9-calibration-feedback-loop)
17. [Hook System Detail](#17-hook-system-detail)
18. [Remotion Render Architecture](#18-remotion-render-architecture)
19. [Timeline Gantt](#19-timeline-gantt)

---

## 1. Master Pipeline Overview

```mermaid
flowchart TD
    START(["<b>/daily-verse</b><br/>or daily_pipeline.py"]) --> S0["<b>Step 0</b><br/>Initialize<br/>mkdir, read tracker"]
    S0 --> S1["<b>Step 1</b><br/>Fetch + Preprocess<br/>4 scripts PARALLEL ~2min"]
    S1 --> S2["<b>Step 2</b><br/>Strategy + Structure<br/>3 scripts PARALLEL ~10s"]
    S2 --> S3a["<b>Step 3a</b><br/>Generate 6-12 Text Variants<br/>Claude Opus 4.6 ~3min"]
    S3a --> S3b["<b>Step 3b</b><br/>7-Expert Panel<br/>42 parallel reviews ~2min"]
    S3b --> S3c{{"<b>Step 3c</b><br/>USER SELECTS 2-4<br/>(only manual step)"}}
    S3c --> S3d["<b>Step 3d</b><br/>Version JSONs + Field Review"]
    S3d --> S4["<b>Step 4</b><br/>Content QA Gate<br/>MUST PASS"]
    S4 --> S4b{{"<b>Step 4b</b><br/>User reviews slide text"}}
    S4b --> S5a["<b>Step 5a</b><br/>Image Prompts ~10s"]
    S5a --> S5b["<b>Step 5b</b><br/>3-Expert Image Panel ~1.5min"]
    S5b --> S5cd["<b>Step 5c-e</b><br/>Generate + Verify Images ~5-8min"]
    S5cd --> S6["<b>Step 6</b><br/>Render All Versions<br/>TRUE PARALLEL ~5min"]
    S6 --> S7["<b>Step 7</b><br/>QA + Final Cut + Present ~3min"]
    S7 --> S8["<b>Step 8</b><br/>Post + Log (manual)"]
    S8 -.->|"after 7+ posts"| S9["<b>Step 9</b><br/>Calibrate Panel (async)"]
    S9 -.->|"feeds next run"| S2

    style S3c fill:#fff3e0,stroke:#e65100,stroke-width:3px
    style S4b fill:#fff3e0,stroke:#e65100,stroke-width:3px
    style S4 fill:#ffebee,stroke:#c62828,stroke-width:3px
```

---

## 2. Step 0: Initialize

```mermaid
flowchart TD
    START(["Step 0: Initialize"]) --> MKDIR["mkdir -p output/YYYY-MM-DD"]

    MKDIR --> READ_TRACKER["Read scripts/data/verse-tracker.json<br/><i>fcntl.flock shared lock</i><br/>{current_chapter, current_verse, cycle, last_run, history[]}"]

    READ_TRACKER --> SPECIAL{"Special date<br/>override?"}

    SPECIAL -->|"Jan 1 or Jan 26"| V247["Override: BG 2.47<br/>Duty without attachment"]
    SPECIAL -->|"Jan 14"| V824["Override: BG 8.24<br/>Makar Sankranti / Uttarayana"]
    SPECIAL -->|"Jun 21"| V65["Override: BG 6.5<br/>International Yoga Day"]
    SPECIAL -->|"~Jul Guru Purnima"| V434["Override: BG 4.34<br/>Approach a teacher"]
    SPECIAL -->|"~Aug Janmashtami"| V47["Override: BG 4.7-4.8<br/>Krishna's birth"]
    SPECIAL -->|"~Oct Dussehra"| V1133["Override: BG 11.33<br/>Victory of dharma"]
    SPECIAL -->|"~Nov Diwali"| V1011["Override: BG 10.11<br/>Destroy darkness"]
    SPECIAL -->|"~Dec Gita Jayanti"| V11["Override: BG 1.1 or 4.7<br/>Birthday of the Gita"]
    SPECIAL -->|"Normal day"| SEQ

    subgraph SEQ["Sequential Advance"]
        ALREADY{"Already<br/>ran today?"}
        ALREADY -->|"Yes"| REUSE["Reuse today's verse<br/>(no double-advance)"]
        ALREADY -->|"No"| INC["Increment verse:<br/>verse + 1"]
        INC --> WRAP_V{"verse ><br/>chapter verses_count?"}
        WRAP_V -->|"Yes"| NEXT_CH["chapter + 1, verse = 1"]
        WRAP_V -->|"No"| SKIP
        NEXT_CH --> WRAP_C{"chapter > 18?"}
        WRAP_C -->|"Yes"| CYCLE["chapter = 1, verse = 1<br/>cycle + 1"]
        WRAP_C -->|"No"| SKIP
        CYCLE --> SKIP
        SKIP{"In skip range?<br/>(1.1 to 2.10:<br/>narrative, no teaching)"}
        SKIP -->|"Yes"| INC
        SKIP -->|"No"| SAVE_TRACKER
    end

    V247 & V824 & V65 & V434 & V47 & V1133 & V1011 & V11 --> SAVE_TRACKER

    SAVE_TRACKER["Save verse-tracker.json<br/><i>atomic write via tempfile + rename</i><br/><i>fcntl.flock exclusive lock</i>"]

    SAVE_TRACKER --> DONE(["Step 0 complete<br/>Verse selected: BG ch.vs"])

    style SPECIAL fill:#e8f5e9
    style SEQ fill:#f5f5f5
```

---

## 3. Step 1: Fetch + Preprocess

All 4 scripts run in parallel via `ThreadPoolExecutor`.

```mermaid
flowchart TD
    START(["Step 1: Fetch + Preprocess PARALLEL ~2min"]) --> PAR

    subgraph PAR["ThreadPoolExecutor: 4 parallel tasks"]
        direction TB

        subgraph FETCH["fetch_gita_verse.py"]
            F1["Build URL:<br/>bhagavadgitaapi.in/slok/{ch}/{sl}"]
            F2["fetch_json(url, retries=3)<br/>timeout=15s per attempt<br/>backoff: 2^attempt seconds"]
            F_FAIL{"API<br/>response?"}
            F_GH["Fallback: GitHub raw<br/>vedicscriptures/bhagavad-gita<br/>/main/slok/..._{ch}_slok_{sl}.json"]
            F_GH2["Or chapter-level file:<br/>/main/chapter/..._{ch}.json<br/>extract verse from array"]
            F_CH["Also fetch chapter context:<br/>bhagavadgitaapi.in/chapter/{ch}<br/>(name, verses_count, summary)"]
            F_EXTRACT["extract_translations()<br/>9 English translations from:<br/>siva.et, prabhu.et, sankar.et,<br/>raman.et, chinmay.hc, gambir.et,<br/>purohit.et, san.et, adi.et"]
            F_COMM["extract_commentaries()<br/>english_translations{},<br/>english_commentaries{},<br/>hindi{}, sanskrit{}"]
            F_HINDI["_pick_hindi_meaning()<br/>Priority: Tejomayananda ><br/>Ramsukhdas > Shankaracharya ><br/>first available"]
            F_BUILD["build_props()<br/>Merge verse + chapter + computed:<br/>_id, speaker, speakerSanskrit,<br/>sanskritLines[], transliteration,<br/>yogaPath, theme (stub),<br/>reelFlow (default template),<br/>imageSet[], stanzas[],<br/>350+ total fields"]
            F_WRITE["Write:<br/>output/latest_gita_verse.json<br/>output/YYYY-MM-DD/gita_verse.json"]

            F1 --> F2 --> F_FAIL
            F_FAIL -->|"200 OK"| F_CH
            F_FAIL -->|"Error / timeout<br/>after 3 retries"| F_GH --> F_GH2 --> F_CH
            F_CH --> F_EXTRACT --> F_COMM --> F_HINDI --> F_BUILD --> F_WRITE
        end

        subgraph CALENDAR["content_calendar.py --enforce"]
            CAL1["scan_recent_output(days=7)<br/>Scan output/ for last 7 days"]
            CAL2["detect_theme_streak()<br/>Check consecutive theme colors"]
            CAL3["detect structure/hook streaks"]
            CAL_T{"Theme streak<br/>length?"}
            CAL_BLOCK["EXIT 1: BLOCKED<br/>(unless --force)"]
            CAL_WARN["WARNING: 2-day streak<br/>recommend different theme"]
            CAL_OK["Calendar clear"]
            CAL_SENS["Check sensitive verses:<br/>War (1.1, 1.44-46),<br/>Caste (4.13, 18.41-44),<br/>Gender (1.40-41, 9.32),<br/>Demonic (Ch 16)"]
            CAL_PERF["get_recent_performance()<br/>avg shares/views trend:<br/>up (>1.15x) / down (<0.85x) / flat"]
            CAL_REC["compute_recommendations()<br/>3-5 contextual suggestions"]

            CAL1 --> CAL2 --> CAL3 --> CAL_T
            CAL_T -->|">= 3"| CAL_BLOCK
            CAL_T -->|"== 2"| CAL_WARN
            CAL_T -->|"< 2"| CAL_OK
            CAL_WARN --> CAL_SENS
            CAL_OK --> CAL_SENS
            CAL_SENS --> CAL_PERF --> CAL_REC
        end

        subgraph INSIGHTS["generate_content_insights.py"]
            INS1["Read performance-log.json"]
            INS_MIN{"MIN_ENTRIES<br/>(5) met?"}
            INS_NO["Status: insufficient_data<br/>Write empty insights"]
            INS_YES["classify_hook_style() per entry<br/>Heuristics: 'that person' = confrontation,<br/>'you' = second-person, '?' = question,<br/>emotional words = emotional"]
            INS_COMPUTE["compute_avg_by_field()<br/>Group by hook_style, theme, structure<br/>Avg shares per group"]
            INS_REC["Generate recommendations:<br/>If best_hook > avg x 1.3: recommend<br/>If worst_hook < avg x 0.7: flag<br/>Else: continue testing"]
            INS_WRITE["Write content-insights.json:<br/>{best_hook_style, best_theme,<br/>best_structure, recommendations[]}"]

            INS1 --> INS_MIN
            INS_MIN -->|"< 5"| INS_NO
            INS_MIN -->|">= 5"| INS_YES --> INS_COMPUTE --> INS_REC --> INS_WRITE
        end

        subgraph WEEKLY["weekly_consistency_check.py"]
            WK1["load_recent_posts(days=7)<br/>From performance-log.json<br/>or output dir scan"]
            WK2["check_streak(hook_types, limit=3)"]
            WK3["check_streak(themes, limit=3)"]
            WK4["check_dominance(angles, limit=4, window=5)"]
            WK5["check_streak(strategies, limit=3)"]
            WK6["check_streak(structures, limit=4)"]
            WK_OUT["Write consistency-check.json<br/>Warnings + 3 alternatives each"]

            WK1 --> WK2 --> WK3 --> WK4 --> WK5 --> WK6 --> WK_OUT
        end
    end

    PAR --> DONE(["Step 1 complete<br/>latest_gita_verse.json ready<br/>Calendar + insights + consistency checked"])

    style FETCH fill:#e3f2fd
    style CALENDAR fill:#fff3e0
    style INSIGHTS fill:#f3e5f5
    style WEEKLY fill:#e8f5e9
```

---

## 4. Step 2: Strategy + Structure Selection

```mermaid
flowchart TD
    START(["Step 2: Strategy + Structure PARALLEL ~10s"]) --> READ["Read latest_gita_verse.json<br/>Synthesize all 9 translations +<br/>22+ commentaries"]

    READ --> PAR

    subgraph PAR["3 scripts in parallel"]
        direction TB

        subgraph STRATEGY["select_daily_strategy.py"]
            ST1["_load_strategy_scores()<br/>Read retention-insights.json (hookStrategy3s)<br/>or content-insights.json (strategyEngagement)"]
            ST_ENOUGH{"10+ samples<br/>per arm?"}
            ST_EXPLORE["EXPLORE mode (30%):<br/>Random strategy<br/>(seeded by day_of_year)"]
            ST_EXPLOIT["EXPLOIT mode (70%):<br/>Pick best performer"]
            ST_STRATS["3 strategies:<br/><b>mirror</b>: 'You know that feeling when...'<br/><b>reversal</b>: 'Everyone gets this wrong...'<br/><b>therapist</b>: 'Your brain does X because Y...'"]
            ST_OUT["Write to verse JSON:<br/>activeStrategy, activeVisualNote"]

            ST1 --> ST_ENOUGH
            ST_ENOUGH -->|"< 10"| ST_EXPLORE
            ST_ENOUGH -->|">= 10"| ST_EXPLOIT
            ST_EXPLORE --> ST_STRATS --> ST_OUT
            ST_EXPLOIT --> ST_STRATS --> ST_OUT
        end

        subgraph HOOKTYPE["classify_hook_type.py"]
            HT1["Check verse characteristics"]
            HT_FAMOUS{"Famous verse?<br/>(2.47, 2.20, 3.21,<br/>4.7, 9.22, 11.32...)"}
            HT_FAM_TYPE["Force: nobody_talks<br/>or statistical_anchor"]
            HT_ANGLE["Angle-specific mapping:<br/>Career -> micro_scenario<br/>Psychology -> emotional_timestamp<br/>Relationships -> confession<br/>Modern Life -> pattern_interrupt"]
            HT_YOGA["Yoga path mapping:<br/>Karma -> counterintuitive/paradox<br/>Bhakti -> confession/emotional<br/>Jnana -> what_if_reframe/paradox<br/>Dhyana -> open_question"]
            HT_INTERLEAVE["Interleave angle + yoga<br/>preferences to preserve both"]
            HT_BOOST["Boost preferredHookTypes<br/>(from retention data)<br/>reorder to appear first"]
            HT_ROTATE["Rotate via variant_index<br/>to cycle through candidates"]
            HT_OUT["Output: hookType key +<br/>definition + prompt block"]

            HT1 --> HT_FAMOUS
            HT_FAMOUS -->|"Yes"| HT_FAM_TYPE --> HT_OUT
            HT_FAMOUS -->|"No"| HT_ANGLE --> HT_YOGA --> HT_INTERLEAVE --> HT_BOOST --> HT_ROTATE --> HT_OUT
        end

        subgraph STRUCTURE["classify_reel_structure.py --ab-test"]
            RS1["Analyze verse content"]
            RS_TREE{"Decision tree"}
            RS_FAM{"Famous<br/>verse?"}
            RS_META{"Metaphysical?<br/>(purple, Jnana)"}
            RS_DEV{"Devotional?<br/>(blue, Bhakti)"}
            RS_DESP{"Arjuna despair?<br/>(crimson, Ch<=2)"}
            RS_SHORT{"Short verse?<br/>(<50 words)"}
            RS_REV["Revelation<br/>hook->english->commentary->applyToday"]
            RS_STORY["Story<br/>hook->english->applyToday"]
            RS_PUNCHY["Punchy<br/>hook->english->applyToday"]
            RS_PS["Problem Solver<br/>hook->english->[commentary]->applyToday"]
            RS_DUR["estimate_total_duration()<br/>fixed slides + (wc/3.5 + 1s)"]
            RS_AB["classify_verse_candidates()<br/>rank-1 (0.85), rank-2 (0.55), rank-3 (0.35)"]
            RS_V6["classify_short_structure() for v6:<br/>Famous -> Sanskrit Drop<br/>Practical -> Gut Punch<br/>Default -> Short Mirror"]
            RS_OUT["Write: reelFlow[], reelStructure<br/>+ structure-candidates.json"]

            RS1 --> RS_TREE --> RS_FAM
            RS_FAM -->|"Yes"| RS_REV
            RS_FAM -->|"No"| RS_META
            RS_META -->|"Yes"| RS_REV
            RS_META -->|"No"| RS_DEV
            RS_DEV -->|"Yes"| RS_STORY
            RS_DEV -->|"No"| RS_DESP
            RS_DESP -->|"Yes"| RS_STORY
            RS_DESP -->|"No"| RS_SHORT
            RS_SHORT -->|"Yes"| RS_PUNCHY
            RS_SHORT -->|"No"| RS_PS
            RS_REV & RS_STORY & RS_PUNCHY & RS_PS --> RS_DUR --> RS_AB --> RS_V6 --> RS_OUT
        end
    end

    PAR --> DONE(["Step 2 complete<br/>Strategy: mirror/reversal/therapist<br/>Hook type: 1 of 12<br/>Structure: 1 of 7 + 2 alternates"])

    style STRATEGY fill:#e3f2fd
    style HOOKTYPE fill:#fff3e0
    style STRUCTURE fill:#e8f5e9
```

---

## 5. Step 3a: Generate Text Variants

```mermaid
flowchart TD
    START(["Step 3a: Generate Text Variants ~3-5min"]) --> LOAD["load_verse_data()<br/>Read latest_gita_verse.json"]

    LOAD --> DEDUP["Check creation_history<br/>get_created_angle_slugs(ch, vs)<br/>Skip already-created angles"]

    DEDUP --> MODE{"--full-mode?"}
    MODE -->|"Default: 6"| DIST6["6 angles:<br/>1. Career/Professional<br/>2. Relationships<br/>3. Self-Awareness<br/>4. Modern Life<br/>5. Psychology<br/>6. Short-Form"]
    MODE -->|"Full: 12"| DIST12["12 angles:<br/>Above 6 + Philosophical<br/>+ 2x duplicates of top angles"]

    DIST6 --> LOOP
    DIST12 --> LOOP

    subgraph LOOP["For each angle (sequential)"]
        direction TB
        CL_HOOK["classify_hook_type(verse, angle, idx)<br/>Select 1 of 12 structural types<br/>(see Hook System diagram)"]
        CL_HOOK --> GET_STRAT["Get activeStrategy from verse JSON<br/>(mirror / reversal / therapist)"]
        GET_STRAT --> BUILD_PROMPT["Build Claude prompt:<br/>verse ID, speaker, theme, yoga path,<br/>Sanskrit text, 3 sample translations,<br/>angle description,<br/>hookType prompt block,<br/>strategy instructions"]

        BUILD_PROMPT --> CALL_CLAUDE["call_claude()<br/>Subprocess: claude -p 'prompt'<br/>timeout: 120s"]

        CALL_CLAUDE --> PARSE{"Parse<br/>response?"}
        PARSE -->|"JSON OK"| EXTRACT["Extract fields:<br/>hookQuestion, overallSummary,<br/>takeaway, dailyLifeExample,<br/>applyToday, applyTodayContext,<br/>applyTodayEmphasis,<br/>captionExpansion"]
        PARSE -->|"Parse error"| FALLBACK["Return neutral variant<br/>with error indicators"]

        EXTRACT --> REEL_STRUCT["determine_reel_structure():<br/>Relatable angle (Relationships,<br/>Psychology, Modern Life) -> dailyLife<br/>Short-Form -> Punchy<br/>Others -> Teaching (english)"]

        REEL_STRUCT --> RATE["rate_variant() via Claude:<br/>5 dimensions (1-10):<br/>hookStrength, specificity,<br/>emotionalAngle, coherence,<br/>shareability"]

        RATE --> DUR["estimate_duration():<br/>Sum word counts of all text fields<br/>/ reading speed"]

        DUR --> VARIANT["Variant object:<br/>{id, angle, approach,<br/>hookType, hookTypeLabel,<br/>hookStrategy, reelStructure,<br/>reelFlow[], estimatedDuration,<br/>aiRating: {5 dims + overall},<br/>all text fields}"]
    end

    LOOP --> SORT["Sort all variants by<br/>aiRating.overall (descending)"]

    SORT --> SAVE["save_text_variants()<br/>Write text-variants.json<br/>to output/{ch}/{v}/"]

    SAVE --> DONE(["Step 3a complete<br/>6-12 variants ranked by AI score"])

    style LOOP fill:#f5f5f5
```

---

## 6. Step 3b: 7 Expert Text Panel

```mermaid
flowchart TD
    START(["Step 3b: 7-Expert Panel ~1.5-2min"]) --> LOAD["load_text_variants()<br/>Read text-variants.json"]
    LOAD --> LOAD_V["load_verse_data()<br/>Full verse context for experts"]
    LOAD_V --> LOAD_W["Load calibrated weights:<br/>panel-weights.json<br/>(or use defaults)"]

    LOAD_W --> BATCH["Build review matrix:<br/>N variants x 7 experts<br/>= up to 84 review tasks"]

    BATCH --> LAUNCH["run_all_panels_async()<br/>asyncio.gather() with<br/>ThreadPoolExecutor for<br/>subprocess blocking calls"]

    subgraph PARALLEL["All reviews launch simultaneously"]
        direction TB

        subgraph E1["Expert 1: Vedantic Scholar (20%)"]
            E1_FOCUS["Focus: doctrinal_accuracy,<br/>philosophical_depth, Sanskrit integrity"]
            E1_FLAGS["Flags: misquote, wrong attribution,<br/>superficial philosophy, wrong yoga path"]
        end

        subgraph E2["Expert 2: Psychologist (15%)"]
            E2_FOCUS["Focus: emotional_safety,<br/>psychological_depth, compassion"]
            E2_FLAGS["Flags: toxic positivity, guilt-tripping,<br/>bypassing, trauma-triggering language"]
        end

        subgraph E3["Expert 3: Social Media (15%)"]
            E3_FOCUS["Focus: hook_power, retention_pred,<br/>shareability, hookType execution"]
            E3_FLAGS["Flags: weak hook, generic opening,<br/>no scroll-stop, wrong hookType format"]
        end

        subgraph E4["Expert 4: Modern Practitioner (15%)"]
            E4_FOCUS["Focus: relatability,<br/>practical_clarity, daily integration"]
            E4_FLAGS["Flags: too abstract, forced relatability,<br/>disconnected from modern life"]
        end

        subgraph E5["Expert 5: Cultural Consultant (10%)"]
            E5_FOCUS["Focus: cultural_respect,<br/>accessible_authenticity"]
            E5_FLAGS["Flags: appropriation, stereotyping,<br/>diluted meaning, exoticization"]
        end

        subgraph E6["Expert 6: First-Time Viewer (15%)"]
            E6_FOCUS["Focus: beginner_clarity,<br/>zero_knowledge_access, immediate_value"]
            E6_FLAGS["Flags: assumed knowledge, jargon,<br/>confusing flow, no 'so what?'"]
        end

        subgraph E7["Expert 7: Effectiveness Coach (10%)"]
            E7_FOCUS["Focus: message_clarity,<br/>hook_content_coherence, actionability"]
            E7_FLAGS["Flags: vague CTA, hook/content mismatch,<br/>too many ideas per slide"]
        end
    end

    LAUNCH --> PARALLEL

    PARALLEL --> COLLECT["Collect all results"]

    COLLECT --> FAILED{"Any reviews<br/>failed?"}
    FAILED -->|"Yes"| EXCLUDE["Exclude failed reviews<br/>(don't average as 5.0)"]
    FAILED -->|"No"| CALC

    EXCLUDE --> CALC["calculate_consensus() per variant:<br/>weighted_avg = sum(expert_rating x weight)<br/>/ sum(weights of successful reviews)"]

    CALC --> FLAGS["Deduplicate red flags<br/>across all experts<br/>(exclude review_error flags)"]

    FLAGS --> SUGGEST["prioritize_suggestions()<br/>Rank by frequency across experts<br/>Return top 3 suggestions"]

    SUGGEST --> FINAL["Per variant:<br/>consensusRating = weighted_avg<br/>finalScore = (aiRating.overall + consensusRating) / 2<br/>redFlags[], topSuggestions[]<br/>panelReviewedAt = timestamp"]

    FINAL --> SAVE["Overwrite text-variants.json<br/>with panel review data"]

    SAVE --> DONE(["Step 3b complete<br/>All variants have<br/>AI + Panel scores"])

    style PARALLEL fill:#e3f2fd
```

---

## 7. Step 3c: Present + User Selects

```mermaid
flowchart TD
    START(["Step 3c: Present + Select INTERACTIVE"]) --> MODE{"--auto<br/>mode?"}

    MODE -->|"--auto"| AUTO["auto_select_top_variants()<br/>Pick top 4 by finalScore<br/>(AI + Panel combined)"]
    AUTO --> SELECTED

    MODE -->|"Interactive"| PRESENT["present_variants.py --markdown"]

    PRESENT --> TABLE["present_variants_table():<br/>Top 3 variants in table format<br/>Show AI vs Panel vs Final scores"]

    TABLE --> FULL["present_variants_full():<br/>ALL variants with FULL details"]

    subgraph FULL_DETAIL["Per variant shown"]
        FD1["hookQuestion (full text)"]
        FD2["overallSummary (full text)"]
        FD3["takeaway (full text)"]
        FD4["dailyLifeExample (full text)"]
        FD5["applyToday + context + emphasis"]
        FD6["AI rating (5 dims + overall)"]
        FD7["Panel consensus rating"]
        FD8["Final score"]
        FD9["Red flags from panel"]
        FD10["Top 3 suggestions"]
        FD11["Hook type + strategy label"]
        FD12["Reel structure + est. duration"]
    end

    FULL --> FULL_DETAIL

    FULL_DETAIL --> GUIDE["present_selection_guide():<br/>Instructions for user"]

    GUIDE --> USER{{"USER PICKS 2-4 VARIANTS<br/>Input: angle_id list<br/>Optional override:<br/>angle_id:dailyLife or<br/>angle_id:english"}}

    USER --> MD["save_markdown_review()<br/>Write variants-review.md"]

    MD --> PREF["track_user_preferences.py<br/>--selected {ids}<br/>Record which variants user chose<br/>Correlate with later performance"]

    PREF --> SELECTED(["Variants selected<br/>2-4 angle IDs chosen"])

    style USER fill:#fff3e0,stroke:#e65100,stroke-width:3px
```

---

## 8. Step 3d: Create Version JSONs + Field Review

```mermaid
flowchart TD
    START(["Step 3d: Version JSONs + Field Review"]) --> CREATE["create_version_jsons.py"]

    subgraph CREATE_LOOP["For each selected variant"]
        CJ1["Find variant in text-variants.json<br/>(exact match or slug match)"]
        CJ2["Compute angle_slug:<br/>normalize_angle(angle)"]
        CJ3["mkdir output/{ch}/{v}/{angle_slug}/"]
        CJ4["Merge verse metadata + variant content:<br/>All base fields from latest_gita_verse.json<br/>+ hookQuestion, overallSummary, takeaway,<br/>dailyLifeExample, applyToday, applyTodayContext,<br/>applyTodayEmphasis, reelFlow, hookType, etc."]
        CJ5["Add angleSlug, originalVariantId<br/>Remove variants[] array"]
        CJ6["Write gita_verse.json<br/>to output/{ch}/{v}/{angle_slug}/"]

        CJ1 --> CJ2 --> CJ3 --> CJ4 --> CJ5 --> CJ6
    end

    CREATE --> CREATE_LOOP

    CREATE_LOOP --> FIELD["field_level_review.py --fix"]

    subgraph FIELD_REVIEW["Field-Level Review (3-Expert Panel)"]
        FR_FIND["find_angle_jsons()<br/>Locate all angle/gita_verse.json files"]

        FR_FIND --> FR_BATCH["Batch: all angles x 3 experts<br/>asyncio.gather()"]

        subgraph FR_EXPERTS["3 Field Experts"]
            FE1["Precision Editor (35%)<br/>Word economy, sentence flow,<br/>redundancy removal, punch"]
            FE2["Voice Specialist (30%)<br/>Tone fit, emotional weight,<br/>immersion, modern voice"]
            FE3["Meaning Guardian (35%)<br/>Meaning preservation,<br/>no distortion, doctrinal soundness"]
        end

        FR_BATCH --> FR_EXPERTS

        subgraph FR_FIELDS["4 Fields Reviewed"]
            FF1["overallSummary"]
            FF2["takeaway"]
            FF3["dailyLifeExample"]
            FF4["applyToday"]
        end

        FR_EXPERTS --> FR_FIELDS

        FR_FIELDS --> FR_SCORE["Per field:<br/>field_score (weighted avg),<br/>meaning_preserved (bool),<br/>suggestion, rewrite"]

        FR_SCORE --> FR_FIX{"--fix flag<br/>AND score < 7.0<br/>AND meaning_preserved?"}
        FR_FIX -->|"Yes: auto-rewrite"| FR_APPLY["Apply expert rewrite<br/>Log old vs new text"]
        FR_FIX -->|"No / meaning lost"| FR_SKIP["Keep original<br/>Flag for manual review"]

        FR_APPLY --> FR_SAVE["Update angle JSON with<br/>fieldLevelReview metadata +<br/>rewritten fields"]
        FR_SKIP --> FR_SAVE
    end

    FIELD_REVIEW --> DONE(["Step 3d complete<br/>Version JSONs created<br/>Weak fields auto-rewritten"])

    style FR_EXPERTS fill:#e3f2fd
```

---

## 9. Step 4: Content QA Gate

```mermaid
flowchart TD
    START(["Step 4: Content QA Gate MUST PASS"]) --> RUN["qa_content.py --strict --side-by-side"]

    RUN --> LOAD["load_angles()<br/>Load all angle/gita_verse.json files"]

    LOAD --> CHECKS

    subgraph CHECKS["12 Quality Checks"]
        direction TB

        C1["<b>1. HYPHENS (HARD FAIL)</b><br/>check_hyphens()<br/>Detect: em dash, en dash,<br/>hyphenated compounds<br/>in ALL text fields"]

        C2["<b>2. Word Count Limits</b><br/>check_field_limits()<br/>hookQuestion: 4-18 words, max 80 chars<br/>overallSummary: 18-50 words (hard: 55)<br/>takeaway: 8-30 words<br/>dailyLifeExample: 25-65 words<br/>applyToday: 4-14 words, max 60 chars<br/>applyTodayContext: 3-20 words<br/>applyTodayEmphasis: 3-14 words"]

        C3["<b>3. Cross-Version Uniqueness</b><br/>check_cross_version_uniqueness()<br/>Similarity = max(SequenceMatcher, word_bag)<br/>Hooks: >55% = ISSUE, 40-55% = WARN<br/>Takeaways: >95% = ISSUE, 65-95% = WARN<br/>Daily Life: >95% = ISSUE, 60-95% = WARN<br/>Summary: >95% = ISSUE, 70-95% = WARN"]

        C4["<b>4. Within-Version Repetition</b><br/>check_within_version_repetition()<br/>hook vs summary vs takeaway<br/>overlap check"]

        C5["<b>5. Reel Flow Coherence</b><br/>check_reel_flow_coherence()<br/>Slides match available content<br/>applyToday MUST end the reel<br/>No outro after applyToday"]

        C6["<b>6. Vague Language</b><br/>Detect: 'things', 'stuff', 'somehow',<br/>'somewhat', 'various', 'certain',<br/>'basically', 'quite', 'perhaps', 'maybe'"]

        C7["<b>7. Filler Patterns</b><br/>Regex: 'really important',<br/>'very special', 'just a', etc."]

        C8["<b>8. Scholarly Framing</b><br/>Detect: 'this verse teaches',<br/>'in Bhagavad Gita',<br/>'according to Krishna'"]

        C9["<b>9. Weak Hooks</b><br/>Yes/no questions ('Have you...'),<br/>'Ever...' pattern"]

        C10["<b>10. Passive Voice</b><br/>Flag in hook/takeaway/applyToday"]

        C11["<b>11. Hook Type Validation</b><br/>check_hook_type_match()<br/>Each of 12 types has 2-4 regex<br/>patterns; warn if none match"]

        C12["<b>12. Side-by-Side Display</b><br/>print_side_by_side()<br/>All hooks, summaries, examples,<br/>applyToday shown together"]
    end

    CHECKS --> RESULT{"Result?"}

    RESULT -->|"ISSUES found"| FAIL["EXIT 1<br/>Pipeline BLOCKED"]
    RESULT -->|"WARNINGS only<br/>+ --strict"| FAIL
    RESULT -->|"WARNINGS only<br/>(no --strict)"| PASS
    RESULT -->|"All clear"| PASS

    FAIL --> FIX["Fix flagged issues<br/>in angle/gita_verse.json files"]
    FIX --> RUN

    PASS --> SLIDE_REVIEW{{"Step 4b: User reviews slide text<br/>Show per version:<br/>1. Hook slide text<br/>2. English slide text<br/>3. Apply today text<br/>4. Daily life text"}}

    SLIDE_REVIEW -->|"Changes requested"| EDIT["Edit version JSONs"] --> RUN
    SLIDE_REVIEW -->|"Approved"| DONE(["Step 4 complete<br/>Content QA passed"])

    style C1 fill:#ffebee,stroke:#c62828
    style FAIL fill:#ffebee,stroke:#c62828
    style SLIDE_REVIEW fill:#fff3e0,stroke:#e65100,stroke-width:3px
```

---

## 10. Step 5a: Generate Image Prompts

```mermaid
flowchart TD
    START(["Step 5a: Image Prompts ~10s"]) --> LOAD["Load angle/gita_verse.json<br/>for each selected version"]

    LOAD --> STYLE["_select_visual_style()<br/>Daily rotation (seeded by date):<br/><b>classical</b>: Raja Ravi Varma, Ajanta<br/><b>minimal</b>: sumi-e, ink-wash<br/><b>photorealistic</b>: cinema, Deakins"]

    STYLE --> TRADITION["_select_krishna_tradition()<br/>Daily rotation:<br/>north_indian / south_indian / abstract"]

    TRADITION --> MEANING["_get_verse_meaning()<br/>Concatenate: hook + summary +<br/>stanzas + takeaway + dailyLife"]

    MEANING --> EMOTION["_infer_emotion()<br/>Keyword mapping:<br/>war/battle -> moral weight<br/>death/soul -> awe<br/>love/devotion -> longing<br/>anger/desire -> tension"]

    EMOTION --> SLIDES

    subgraph SLIDES["Generate Prompt Per Slide"]
        direction TB

        SL_HOOK["<b>HOOK</b> (always)<br/>Extreme close-up, high contrast<br/>Subject off-center, zoom-in<br/>Dark center for text overlay<br/>Visual from _suggest_hook_visuals()"]

        SL_SPEAKER{"_needs_speaker_slide()?<br/>Ch 1? Non-Krishna?<br/>Ch 11? Multi-stanza?"}
        SL_SPEAKER_Y["<b>SPEAKER</b><br/>Med close-up, Rembrandt lighting<br/>_get_speaker_desc() (12 lines per speaker)"]

        SL_CONTEXT{"_needs_context_slide()?<br/>First verse? Ch 1/11?<br/>Multi-stanza?"}
        SL_CONTEXT_Y["<b>CONTEXT</b><br/>Wide establishing shot<br/>_get_chapter_setting() per chapter"]

        SL_STANZA["<b>STANZA</b> (1+ per stanza)<br/>Visual from _build_visual_metaphor()<br/>fire -> yajna, ocean -> vast waves,<br/>soul -> light within form"]

        SL_ENG_COUNT["compute_english_image_count()<br/>Based on overallSummary word count:<br/><25 words -> 2 images<br/>25-40 words -> 3 images<br/>>40 words -> 4 images"]

        SL_ENG["<b>ENGLISH SLIDE</b> (2-4 images)<br/>_split_summary_for_images()<br/>Arc: Setup -> Teaching -> Landing<br/>or: Ground -> Challenge -> Turn -> See"]

        SL_APPLY["<b>APPLY TODAY</b><br/>Warm, hopeful, centered<br/>Single subject, zoom-out<br/>Matches applyToday text"]

        SL_DAILY["<b>DAILY LIFE</b><br/>Eye-level medium shot<br/>Natural light, modern scene<br/>Matches dailyLifeExample"]

        SL_ARC{"Multi-verse<br/>special?"}
        SL_ARC_Y["<b>ARC</b><br/>Wide aerial resolution shot"]

        SL_HOOK --> SL_SPEAKER
        SL_SPEAKER -->|"Yes"| SL_SPEAKER_Y --> SL_CONTEXT
        SL_SPEAKER -->|"No"| SL_CONTEXT
        SL_CONTEXT -->|"Yes"| SL_CONTEXT_Y --> SL_STANZA
        SL_CONTEXT -->|"No"| SL_STANZA
        SL_STANZA --> SL_ENG_COUNT --> SL_ENG --> SL_APPLY --> SL_DAILY --> SL_ARC
        SL_ARC -->|"Yes"| SL_ARC_Y
    end

    SLIDES --> BASE["Append base style to EVERY prompt:<br/>'Cinematic digital painting, volumetric light.<br/>Portrait 9:16 (1080x1920). No text, no watermarks.<br/>Top 40% dark for text. Bottom 25% dark for captions.<br/>Keep details 10% from edges. Deep DoF with bokeh.'"]

    BASE --> THEME["Append theme color direction:<br/>saffron -> 'amber, gold, copper, fire at dusk'<br/>gold -> 'yellow, cream, honey, temple light'<br/>blue -> 'Krishna-blue, indigo, monsoon sky'<br/>teal -> 'sage green, aquamarine, sacred river'<br/>purple -> 'violet, lavender, between worlds'<br/>crimson -> 'deep red, maroon, war drums'"]

    THEME --> WRITE["Write per angle:<br/>image-prompts.md (human-readable)<br/>image-prompts.json (structured)"]

    WRITE --> QA_PROMPT["qa_image_prompts.py --fix<br/>Detect generic/vague prompts<br/>Auto-rewrite using dailyLifeExample"]

    QA_PROMPT --> DONE(["Step 5a complete<br/>6-12 slide prompts per version"])
```

---

## 11. Step 5b: 3 Expert Image Panel

```mermaid
flowchart TD
    START(["Step 5b: 3-Expert Image Panel ~1-1.5min"]) --> LOAD["Load image-prompts.json<br/>for all angle versions"]

    LOAD --> BATCH["Build review matrix:<br/>N prompts x 3 experts<br/>All launch in single parallel batch"]

    BATCH --> LAUNCH["expert_panel_images.py --fix<br/>asyncio.gather()"]

    subgraph PANEL["3 Image Experts Review Each Prompt"]
        direction LR

        subgraph ART["Art Director (40%)"]
            ART1["Composition quality"]
            ART2["Dark zone compliance<br/>(top 40%, bottom 25%)"]
            ART3["Color palette match to theme"]
            ART4["Visual hierarchy"]
            ART5["Animation crop safety<br/>(10% edge buffer)"]
        end

        subgraph ICON["Iconography Expert (30%)"]
            ICON1["Krishna/Arjuna accuracy<br/>(attributes, mudras, clothing)"]
            ICON2["Cultural symbol correctness"]
            ICON3["No anachronisms"]
            ICON4["Appropriate reverence level"]
        end

        subgraph VIS["Visual Strategist (30%)"]
            VIS1["Scroll-stopping power"]
            VIS2["Emotion match to slide job<br/>(hook=gut-punch, teach=awe)"]
            VIS3["Visual continuity across slides"]
            VIS4["Thumbnail readability"]
        end
    end

    LAUNCH --> PANEL

    PANEL --> SCORE["Weighted consensus per prompt:<br/>score = (ArtDir x 0.4) + (Icon x 0.3) + (Vis x 0.3)"]

    SCORE --> CHECK{"Score<br/>check"}

    CHECK -->|"All >= 6"| APPROVED["All prompts approved"]

    CHECK -->|"Any < 6"| REWRITE["--fix: Auto-rewrite<br/>using highest-weight expert's<br/>suggested rewrite"]

    REWRITE --> RECHECK{"Any still<br/>< 4/10?"}

    RECHECK -->|"Yes"| MANUAL["EXIT with error<br/>Manual review required<br/>Prompt too weak to auto-fix"]

    RECHECK -->|"No (4-6 range)"| APPROVED

    APPROVED --> SAVE["Write image-prompt-panel-review.json<br/>Per prompt: scores, suggestions, rewrites"]

    SAVE --> DONE(["Step 5b complete<br/>All prompts expert-reviewed"])

    style MANUAL fill:#ffebee,stroke:#c62828
```

---

## 12. Step 5c-e: Generate Images + Verify

```mermaid
flowchart TD
    START(["Step 5c-e: Generate + Verify ~5-8min"]) --> REF

    subgraph REF["5c. Pick Reference Images"]
        REF1["Browse library/ folders:<br/>krishna/ arjuna/ sanjaya/<br/>dhritarashtra/ scenes/ modern/ symbols/"]
        REF2["Match mood per slide:<br/>hook -> scenes/ (emotion match)<br/>stanza (Krishna) -> krishna/<br/>stanza (Arjuna) -> arjuna/<br/>daily_life -> modern/<br/>context -> scenes/"]
        REF3["Write reference-picks.json:<br/>[{slide, reference, reason}]"]
        REF1 --> REF2 --> REF3
    end

    REF --> GEN

    subgraph GEN["5d. Generate Images PARALLEL with captions"]
        direction TB

        subgraph IMG_GEN["generate_daily_images.py --sequential"]
            IG1["Launch Chromium<br/>(automation profile,<br/>logged-in Google session)"]
            IG2["For each slide prompt<br/>(SEQUENTIAL, single tab)"]

            subgraph PER_IMAGE["Per image generation"]
                PI1["Upload reference image<br/>from library/ as style guide"]
                PI2["Send prompt to Gemini web chat<br/>Include on-screen text context:<br/>'THE TEXT ON THIS SLIDE: ...'"]
                PI3["[LOG] Model: imagen-4.0-generate-001<br/>[LOG] Aspect: 9:16<br/>[LOG] Prompt length: N chars"]
                PI4["Wait for generation ~30-60s"]
                PI5["[LOG] Response: N image(s)"]

                PI_OK{"Success?"}
                PI_SAVE["Download 1080x1920 PNG<br/>[LOG] Saved to file (N bytes)"]

                PI_FAIL["[LOG] Exception type, detail,<br/>HTTP status, response body"]
                PI_SAFETY{"Safety<br/>filter?"}
                PI_SOFTEN["Soften prompt:<br/>remove sensitive keywords"]
                PI_RETRY{"Attempt<br/>< 3?"}
                PI_FALLBACK["Library fallback:<br/>keyword-matched image<br/>from reference_image_map.json"]

                PI1 --> PI2 --> PI3 --> PI4 --> PI5 --> PI_OK
                PI_OK -->|"Yes"| PI_SAVE
                PI_OK -->|"No"| PI_FAIL --> PI_SAFETY
                PI_SAFETY -->|"Yes"| PI_SOFTEN --> PI_RETRY
                PI_SAFETY -->|"No (network/crash)"| PI_RETRY
                PI_RETRY -->|"Yes"| PI2
                PI_RETRY -->|"No (3 failures)"| PI_FALLBACK
            end

            IG1 --> IG2 --> PER_IMAGE

            PER_IMAGE --> WM["remove_gemini_watermark.py<br/>NCC template matching +<br/>reverse alpha blending<br/>(automatic per image)"]

            WM --> WM_OK{"Watermark<br/>removed?"}
            WM_OK -->|"Yes"| NEXT_IMG["Next slide"]
            WM_OK -->|"Detection failed"| WM_FLAG["Flag for manual removal<br/>at pilio.ai"]
            WM_FLAG --> NEXT_IMG
        end

        subgraph CAP_GEN["generate_instagram_caption.py --json<br/>(runs in parallel with images)"]
            CG1["For each angle version:"]
            CG2["Build caption:<br/>Hook line from hookQuestion<br/>Verse ref + ch/speaker context<br/>Full Sanskrit shloka (Devanagari)<br/>Transliteration<br/>The Essence (takeaway)<br/>English explanation<br/>Commentary (if present)<br/>CTA + pinned comment<br/>Auto-generated hashtags"]
            CG3["Write instagram-captions.md"]
            CG1 --> CG2 --> CG3
        end
    end

    GEN --> VERIFY

    subgraph VERIFY["5e. Visual Verify + Technical QA"]
        V1["View every generated image<br/>(Claude Vision reads each PNG)"]

        subgraph V_CHECKS["3 checks per image"]
            VC1["No baked-in text?<br/>(Gemini sometimes renders words)"]
            VC2["Right subject?<br/>(matches prompt request)"]
            VC3["Dark zones intact?<br/>(top/bottom dark enough for text)"]
        end

        V1 --> V_CHECKS

        V_PASS{"All<br/>pass?"}
        V_CHECKS --> V_PASS

        V_PASS -->|"Any fail"| V_REGEN["Regenerate:<br/>--sequential --force<br/>(back to image gen loop)"]
        V_REGEN --> V1

        V_PASS -->|"All pass"| TECH["qa_images.py --theme THEME<br/>Dimensions check (1080x1920)<br/>Luminance check<br/>Watermark remnant scan<br/>Theme color consistency"]
    end

    TECH --> DONE(["Step 5 complete<br/>All images generated, verified, clean"])
```

---

## 13. Step 6: Render All Versions

```mermaid
flowchart TD
    START(["Step 6: Render TRUE PARALLEL ~5min"]) --> COPY["cp latest_gita_verse.json<br/>to output/{ch}/{v}/gita_verse.json"]

    COPY --> DETECT["render_all_versions.sh<br/>Auto-detect angle subdirs<br/>in output/{ch}/{v}/"]

    DETECT --> LAUNCH["Launch ALL as background processes<br/>(true parallel, not sequential)"]

    subgraph PER_ANGLE["For each angle version"]
        direction TB

        subgraph REEL["Reel: GitaVerseDaily"]
            R1["npx remotion render src/index.ts<br/>GitaVerseDaily<br/>--props=angle/gita_verse.json<br/>--codec=h264"]

            subgraph R_SLIDES["Data-driven slide sequence"]
                RS1["Parse reelFlow[] array<br/>Compute per-slide durations<br/>Total = sum of all"]
                RS2["For each SlideConfig in reelFlow:"]
                RS3["<Sequence> wrapper with<br/>from={cumulative offset}<br/>durationInFrames={slide frames}"]
            end

            subgraph R_PER_SLIDE["Per slide render"]
                BG["KenBurnsImage<br/>from imageSet[index]<br/>Motion: hook=zoom-in,<br/>english=zoom-out,<br/>dailyLife=pan"]
                OV["Overlay stack:<br/>1. 5-stop gradient (WCAG AA)<br/>2. FilmGrainOverlay 7%<br/>3. VignetteOverlay 10%"]
                CT{"Slide type?"}
                CT_HOOK["HookSlide<br/>hookQuestion<br/>52-76px (dynamic by char count)"]
                CT_ENG["EnglishSlide<br/>BHAGAVAD GITA 62px gold<br/>Ch.Verse 39px gold 80%<br/>Gold line 650px x 1px<br/>Sanskrit 58px amber 85%<br/>Yoga name 32px gold italic 70%<br/>KaraokeCaption 45px white<br/>3.5 words/sec"]
                CT_APPLY["ApplyTodaySlide<br/>Context (italic lead-in)<br/>Separator<br/>Emphasis (bold key phrase)<br/>'TRY THIS TODAY' label"]
                CT_COMM["CommentarySlide<br/>Scholar quote + attribution"]
                CT_DAILY["DailyLifeSlide<br/>'IN YOUR DAILY LIFE' label<br/>Modern scenario text"]
                CT_PUNCH["KaraokeCaption 60px<br/>punchline at 3.5 wps"]
                CT_SETUP["SetupSlide 64px<br/>Static micro-scenario"]
                CT_STAMP["VerseStampSlide<br/>Ch/verse ref + applyToday"]

                BG --> OV --> CT
                CT -->|"hook"| CT_HOOK
                CT -->|"english"| CT_ENG
                CT -->|"applyToday"| CT_APPLY
                CT -->|"commentary"| CT_COMM
                CT -->|"dailyLife"| CT_DAILY
                CT -->|"punchline"| CT_PUNCH
                CT -->|"setup"| CT_SETUP
                CT -->|"verseStamp"| CT_STAMP
            end

            subgraph R_TRANS["Transitions between slides"]
                TR1["White flash: 2-frame<br/>between hook and next slide"]
                TR2["Hard cut: 3 frames<br/>out of hook (energy)"]
                TR3["Slow dissolve: 10 frames<br/>reflective transitions"]
                TR4["Short reel: all transitions<br/>scaled 60%"]
            end

            R1 --> R_SLIDES --> R_PER_SLIDE --> R_TRANS
            R_TRANS --> R_OUT["Output: gita-irl-{angle}-final.mp4<br/>1080x1920, H.264, SILENT"]
        end

        subgraph STORY["Story: InstagramStory"]
            ST1["npx remotion still<br/>InstagramStory<br/>--props=angle/gita_verse.json"]
            ST1 --> ST_OUT["gita-story-{angle}.png<br/>1080x1920"]
        end

        subgraph TEASER["Teaser: InstagramStoryTeaser"]
            TS1["npx remotion still<br/>InstagramStoryTeaser<br/>--props=angle/gita_verse.json"]
            TS1 --> TS_OUT["gita-story-teaser-{angle}.png<br/>1080x1920"]
        end

        subgraph COVER["Cover: GitaVerseCover"]
            CV1["npx remotion still<br/>GitaVerseCover<br/>--props=angle/gita_verse.json"]
            CV2["Layout:<br/>Background: stanza mood image + dark overlay<br/>Top: 'BHAGAVAD GITA' gold/saffron<br/>Center: First Sanskrit line (Devanagari)<br/>Below: Chapter + verse badge<br/>Bottom: Date + @GitaIRL"]
            CV1 --> CV2 --> CV_OUT["cover-{angle}.png<br/>1080x1080 (square grid)"]
        end
    end

    LAUNCH --> PER_ANGLE

    PER_ANGLE --> DONE(["Step 6 complete<br/>Per angle: 1 reel + 1 story +<br/>1 teaser + 1 cover"])
```

---

## 14. Step 7: QA + Final Cut + Present

```mermaid
flowchart TD
    START(["Step 7: QA + Final Cut + Present ~3min"]) --> QA

    subgraph QA["7a. Render QA (technical)"]
        QA1["qa_render.py --fix --thumbnails"]

        subgraph QA_CHECKS["30+ checks per asset"]
            QC1["All reels exist with valid file sizes"]
            QC2["Duration sanity:<br/>Standard: 15-45s<br/>Short-form: under 15s"]
            QC3["Resolution: 1080x1920"]
            QC4["No unexpected audio tracks<br/>(all reels must be SILENT)"]
            QC5["Cross-version visual diversity<br/>(different hook images)"]
            QC6["All stories exist (1080x1920 PNG)"]
            QC7["All teasers exist (1080x1920 PNG)"]
            QC8["All covers exist (1080x1080 PNG)"]
            QC9["All version JSONs valid"]
            QC10["--thumbnails: Extract frame 0<br/>at 161x286 (IG grid size)<br/>Check hook text readable"]
        end

        QA1 --> QA_CHECKS

        QA_FAIL{"Any<br/>broken?"}
        QA_CHECKS --> QA_FAIL
        QA_FAIL -->|"Yes"| QA_FIX["--fix: Auto-rerender<br/>broken assets only"]
        QA_FIX --> QA_REQA["Selective re-QA<br/>(only check fixed assets)"]
        QA_REQA --> QA_CHECKS
        QA_FAIL -->|"All pass"| FC
    end

    subgraph FC["7b. Final Cut Review ~2-3min"]
        FC1["final_cut_review.py"]
        FC2["Extract key frames from each reel:<br/>hook frame, mid frame, end frame"]

        subgraph FC_PANEL["3 Review Perspectives"]
            FP1["<b>Viewer Proxy (40%)</b><br/>Would I stop scrolling?<br/>Watch to end?<br/>Save or share?<br/>Does it feel like advice<br/>or a conversation?"]
            FP2["<b>Text Readability (30%)</b><br/>Hook text instant on first frame?<br/>Body text legible on background?<br/>Readable at thumbnail 161x286?<br/>Sanskrit decorative, not competing?"]
            FP3["<b>Arc Coherence (30%)</b><br/>hook -> teach -> apply<br/>feels like one story?<br/>Visual progression across slides?<br/>Ending feels earned, not abrupt?"]
        end

        FC1 --> FC2 --> FC_PANEL

        FC_SCORE{"Version<br/>score?"}
        FC_PANEL --> FC_SCORE
        FC_SCORE -->|"< 5/10"| FC_KILL["KILL: Remove version<br/>from final lineup"]
        FC_SCORE -->|">= 5/10"| FC_PASS["Version survives"]
        FC_SAVE["Write final-cut-review.json"]
        FC_KILL --> FC_SAVE
        FC_PASS --> FC_SAVE
    end

    FC_SAVE --> PRESENT

    subgraph PRESENT["7c. Rate + Present + Pre-Post"]
        PR1["View all covers and story images"]

        PR2["Rate each surviving version 1-10:"]
        subgraph PR_DIMS["5 Rating Dimensions"]
            D1["Hook strength:<br/>Scroll-stop power?<br/>hookType executed well?"]
            D2["Daily life specificity:<br/>Hyper-specific scenario?<br/>Names an archetype?"]
            D3["Emotional angle:<br/>Fresh entry into verse?<br/>Not a recent repeat?"]
            D4["Coherence:<br/>Hook through takeaway<br/>feels like one arc?"]
            D5["Shareability:<br/>Would someone tag a friend?<br/>Would someone save this?"]
        end

        PR3["Assign platform per version:<br/>Highest rated -> Instagram (primary)<br/>Emotional hook -> TikTok<br/>Intellectual hook -> YouTube Shorts<br/>Short-form -> Instagram (2nd post, 4-6h later)<br/>Lowest rated -> Carousel or skip"]

        PR4["Write versions-comparison.md:<br/>Ratings table + full content<br/>+ platform recommendations"]

        PR5["pre_post_check.py --version N<br/>Caption present + under IG limit<br/>Hashtags valid<br/>All assets exist<br/>No hyphens in caption<br/>Video is silent<br/>Hook text matches caption"]

        PR1 --> PR2 --> PR_DIMS --> PR3 --> PR4 --> PR5
    end

    PRESENT --> DONE(["Step 7 complete<br/>Versions rated, platforms assigned<br/>Ready to post"])

    style FC_KILL fill:#ffebee,stroke:#c62828
```

---

## 15. Step 8: Post + Log

```mermaid
flowchart TD
    START(["Step 8: Post + Log MANUAL"]) --> POST

    subgraph POST["Instagram Posting Flow"]
        P1["Open instagram-captions.md<br/>Copy caption for selected version"]
        P2["Upload SILENT mp4 to Instagram<br/>(gita-irl-{angle}-final.mp4)"]
        P3["Paste caption"]
        P4["Post the reel"]
        P5["Immediately post PINNED COMMENT<br/>(from captions file) as first comment"]
        P6["Post teaser story<br/>(gita-story-teaser-{angle}.png)<br/>when reel goes live"]
        P7["Post daily-life story<br/>(gita-story-{angle}.png)<br/>2-3 hours later for re-engagement"]

        P1 --> P2 --> P3 --> P4 --> P5 --> P6 --> P7
    end

    subgraph CROSS["Cross-Platform (rating-driven)"]
        CP1["<b>Instagram (primary):</b><br/>Highest-rated version"]
        CP2["<b>TikTok:</b><br/>Strongest emotional/relationship hook"]
        CP3["<b>YouTube Shorts:</b><br/>Clean intellectual/paradox hook"]
        CP4["<b>Instagram (2nd post):</b><br/>Short-form variant, 4-6h later"]
    end

    POST --> CROSS

    CROSS --> LOG["log_performance.py --quick --version N<br/>Record: date, verse, angle,<br/>hookType, hookStrategy,<br/>reelStructure, theme"]

    LOG --> REMIND["Remind user to update<br/>engagement in 24-48 hours"]

    REMIND --> UPDATE["log_performance.py --update<br/>--views N --likes N<br/>--saves N --shares N<br/>--comments N<br/>--retention-3s N<br/>--retention-half N<br/>--retention-full N<br/>--drop-off-slide SLIDE_TYPE"]

    UPDATE --> WRITE_ENG["Update engagement-log.json"]
    UPDATE --> WRITE_RET["Update retention-insights.json"]

    WRITE_ENG & WRITE_RET --> DONE(["Step 8 complete<br/>Posted + metrics logged"])
```

---

## 16. Step 9: Calibration Feedback Loop

```mermaid
flowchart TD
    START(["Step 9: Calibration ASYNC"]) --> CHECK{"engagement-log.json<br/>has 7+ posts<br/>with metrics?"}

    CHECK -->|"Not yet"| SKIP["Skip calibration<br/>Accumulate more data<br/>Use default weights"]
    CHECK -->|"Yes"| CAL

    subgraph CAL["calibrate_panel.py"]
        CAL1["Load engagement-log.json<br/>(all posts with metrics)"]
        CAL2["Load text-variants.json archives<br/>(historical panel predictions)"]

        CAL3["Correlate per expert:<br/>expert_predicted_score vs<br/>actual_engagement (saves + shares)"]

        subgraph ADJUST["3 Calibration Outputs"]
            ADJ1["<b>Expert Weights</b><br/>Experts who better predicted<br/>saves/shares get more weight<br/>Experts who missed get less<br/>Write: panel-weights.json"]

            ADJ2["<b>Hook Type Ranking</b><br/>Rank all 12 hook types<br/>by actual 3s retention<br/>Update bandit in<br/>classify_hook_type.py"]

            ADJ3["<b>Strategy Ranking</b><br/>Rank mirror/reversal/therapist<br/>by actual 3s retention<br/>Update bandit in<br/>select_daily_strategy.py"]
        end

        CAL1 --> CAL2 --> CAL3 --> ADJUST

        PREF["track_user_preferences.py<br/>Record which variants user selected<br/>Learn angle selection patterns<br/>Write: user-preferences.json"]
    end

    CAL --> PREF

    subgraph METRICS["8 Tracked Metrics"]
        M1["3-second retention<br/>(did they stop scrolling?)"]
        M2["Half-way retention<br/>(did they stay engaged?)"]
        M3["Full completion rate<br/>(did they watch to end?)"]
        M4["Drop-off slide type<br/>(which slide lost them?)"]
        M5["Saves (high-quality engagement)"]
        M6["Shares (viral potential)"]
        M7["Comments (community)"]
        M8["Hook type x strategy<br/>correlation matrix"]
    end

    PREF --> FEEDBACK

    subgraph FEEDBACK["Feedback into Next Run"]
        FB1["panel-weights.json<br/>-> Stage 3b: Calibrated expert weights"]
        FB2["Hook type bandit<br/>-> Stage 2: Promote top performers"]
        FB3["Strategy bandit<br/>-> Stage 2: Promote top tone"]
        FB4["user-preferences.json<br/>-> Stage 3c: Personalized recommendations"]
        FB5["content-insights.json<br/>-> Stage 2: Best performing patterns"]
        FB6["retention-insights.json<br/>-> Stage 2: Best 3s retention patterns"]
    end

    FEEDBACK -.->|"Next daily run"| NEXT(["Stage 2: Strategy Selection<br/>(informed by all feedback)"])

    style FEEDBACK fill:#e8f5e9
```

---

## 17. Hook System Detail

```mermaid
flowchart TD
    VERSE["Input: verse content +<br/>yoga path + speaker + angle"] --> AX

    subgraph AX["Two Independent Axes"]
        direction LR

        subgraph AXIS1["Axis 1: STRATEGY (tone)<br/>select_daily_strategy.py"]
            B1["Explore/Exploit Bandit<br/>MIN_SAMPLES = 10 per arm<br/>EXPLORE_RATIO = 0.3"]
            B1 --> B1_CHECK{"10+ samples<br/>per strategy?"}
            B1_CHECK -->|"No"| B1_EXP["30% explore:<br/>random (day-seeded)<br/>70% rotate"]
            B1_CHECK -->|"Yes"| B1_EXP2["30% explore: random<br/>70% exploit: best performer"]

            B1_EXP --> MIRROR["<b>mirror</b><br/>'You know that feeling when...'<br/>Hyper-specific relatable moment"]
            B1_EXP --> REVERSAL["<b>reversal</b><br/>'Everyone gets this wrong...'<br/>Challenge conventional wisdom"]
            B1_EXP --> THERAPIST["<b>therapist</b><br/>'Your brain does X because Y...'<br/>Clinical psychological insight"]
            B1_EXP2 --> MIRROR
            B1_EXP2 --> REVERSAL
            B1_EXP2 --> THERAPIST
        end

        subgraph AXIS2["Axis 2: HOOK TYPE (structure)<br/>classify_hook_type.py"]
            HT_PRI["Priority cascade:"]
            HT_FAM{"Famous<br/>verse?"}
            HT_FAM -->|"Yes"| HT_LOCK["Force: nobody_talks<br/>or statistical_anchor"]
            HT_FAM -->|"No"| HT_ANG["Angle preference"]
            HT_ANG --> HT_YOG["Yoga path preference"]
            HT_YOG --> HT_INT["Interleave both"]
            HT_INT --> HT_BOOST["Boost by retention data"]
            HT_BOOST --> HT_ROT["Rotate by variant_index"]

            HT_PRI --> HT_FAM

            HT_ROT --> TYPES

            subgraph TYPES["12 Structural Types"]
                T1["<b>paradox</b><br/>Two ideas in tension<br/>'but', 'yet', 'and yet'"]
                T2["<b>pattern_interrupt</b><br/>Bold declarative statement"]
                T3["<b>confession</b><br/>First-person vulnerability ('I')"]
                T4["<b>micro_scenario</b><br/>Vivid scene ('you', 'your',<br/>time refs, short sentences)"]
                T5["<b>open_question</b><br/>What/When/Why/How/Where<br/>(non yes/no)"]
                T6["<b>direct_address</b><br/>'This is for anyone who...'"]
                T7["<b>counterintuitive</b><br/>Advice that sounds wrong"]
                T8["<b>cliffhanger</b><br/>Unfinished thought (...)"]
                T9["<b>nobody_talks</b><br/>'Nobody', 'everyone', 'most people'"]
                T10["<b>statistical_anchor</b><br/>Contains specific number/date"]
                T11["<b>emotional_timestamp</b><br/>Names unarticulated feeling"]
                T12["<b>what_if_reframe</b><br/>Reframes negative as positive"]
            end
        end
    end

    MIRROR & REVERSAL & THERAPIST --> COMBINE
    TYPES --> COMBINE["Combined hook:<br/>e.g. 'paradox' type written<br/>in 'therapist' tone"]

    COMBINE --> EXAMPLE["Example:<br/>Type: micro_scenario<br/>Strategy: therapist<br/>Result: 'Your brain labeled that<br/>3am anxiety as a problem.<br/>Krishna calls it the door.'"]
```

---

## 18. Remotion Render Architecture

```mermaid
flowchart TD
    PROPS["angle/gita_verse.json"] --> VALIDATE["schema.ts (Zod validation)<br/>Validate all required fields"]

    VALIDATE --> DAILY["GitaVerseDaily.tsx"]

    DAILY --> PARSE["Parse reelFlow[] array<br/>Each: {type, durationSeconds?}"]

    PARSE --> CALC["Calculate frame counts:<br/>fps = 30<br/>Per slide: durationSeconds x 30<br/>english/punchline: auto from<br/>word_count / 3.5 wps + buffer"]

    CALC --> TOTAL["Total composition duration<br/>= sum of all slide frames"]

    CALC --> RENDER_LOOP["For each slide in reelFlow"]

    subgraph RENDER_LOOP_DETAIL["Render Stack Per Slide"]
        direction TB

        LAYER1["<b>Layer 1: Background</b><br/>KenBurnsImage.tsx<br/>Image from imageSet[slideIndex]"]

        subgraph KEN["Ken Burns Motion"]
            K1["hook: zoom-in (1.0 -> 1.08)"]
            K2["english: zoom-out (1.05 -> 1.0)"]
            K3["dailyLife: pan-right"]
            K4["applyToday: slow zoom-in"]
            K5["commentary: drift left"]
            K6["setup: static hold"]
        end

        LAYER2["<b>Layer 2: Gradient Overlay</b><br/>5-stop linear gradient:<br/>top 0%: rgba(0,0,0,0.85)<br/>20%: rgba(0,0,0,0.45)<br/>50%: rgba(0,0,0,WCAG_MIN 0.45)<br/>80%: rgba(0,0,0,0.55)<br/>100%: rgba(0,0,0,0.75)"]

        LAYER3["<b>Layer 3: Film Grain</b><br/>FilmGrainOverlay.tsx<br/>7% opacity, per-frame noise"]

        LAYER4["<b>Layer 4: Vignette</b><br/>VignetteOverlay.tsx<br/>10% intensity, 0.7 radius"]

        LAYER5["<b>Layer 5: Content</b><br/>(varies by slide type)"]

        LAYER1 --> KEN --> LAYER2 --> LAYER3 --> LAYER4 --> LAYER5
    end

    RENDER_LOOP --> RENDER_LOOP_DETAIL

    subgraph TRANSITIONS["Between-Slide Transitions"]
        T1["hook -> next: WHITE FLASH (2 frames)<br/>+ hard cut (3 frames)"]
        T2["english -> applyToday:<br/>slow dissolve (10 frames)"]
        T3["commentary -> next:<br/>slow dissolve (10 frames)"]
        T4["Short reels: ALL transitions<br/>scaled to 60% duration"]
    end

    RENDER_LOOP_DETAIL --> TRANSITIONS

    subgraph FONTS["Font Stack"]
        F1["Sanskrit: Noto Serif Devanagari<br/>(serif, all sizes)"]
        F2["English headings: Cormorant Garamond<br/>(elegant serif)"]
        F3["English body: Inter<br/>(clean sans-serif)"]
    end

    subgraph THEMES["Theme Color System (themes.ts)"]
        TH1["saffron: #D4A017 primary, #E8C547 accent"]
        TH2["gold: #D4AF37 primary, #F0D060 accent"]
        TH3["blue: #1E3A5F primary, #4A90D9 accent"]
        TH4["teal: #0D7377 primary, #2DB5B5 accent"]
        TH5["purple: #4A2574 primary, #8B5FC7 accent"]
        TH6["crimson: #8B0000 primary, #C62828 accent"]
    end

    TRANSITIONS --> OUTPUT["Final output:<br/>1080x1920 H.264 MP4<br/>30 fps, SILENT<br/>Duration: 15-35s"]
```

---

## 19. Timeline Gantt

```mermaid
gantt
    title Daily Pipeline Execution (Default ~17-22 min)
    dateFormat mm:ss
    axisFormat %M:%S

    section Stage 0-1
    Initialize + mkdir                :s0, 00:00, 5s
    Fetch verse (API + fallback)      :s1a, after s0, 30s
    Content calendar (parallel)       :s1b, after s0, 15s
    Content insights (parallel)       :s1c, after s0, 10s
    Weekly consistency (parallel)     :s1d, after s0, 10s

    section Stage 2
    Select strategy (bandit)          :s2a, 00:35, 5s
    Classify hook type                :s2b, 00:35, 3s
    Classify reel structure           :s2c, 00:35, 5s

    section Stage 3
    Generate 6 text variants (Opus)   :s3a, 00:40, 3m
    7-Expert panel (42 parallel)      :s3b, after s3a, 2m
    Present variants to user          :s3c, after s3b, 15s
    USER SELECTS 2-4                  :milestone, m1, after s3c, 0m
    Create version JSONs              :s3d, after s3c, 10s
    Field-level review (3 experts)    :s3e, after s3d, 45s

    section Stage 4
    Content QA gate                   :s4, after s3e, 20s
    User reviews slide text           :milestone, m2, after s4, 0m

    section Stage 5
    Generate image prompts            :s5a, after s4, 10s
    QA image prompts (auto-fix)       :s5aq, after s5a, 5s
    3-Expert image panel              :s5b, after s5aq, 1m20s
    Pick reference images             :s5c, after s5b, 20s
    Generate images (Gemini seq)      :s5d, after s5c, 6m
    Generate captions (parallel)      :s5cap, after s5c, 10s
    Visual verify (Claude Vision)     :s5e, after s5d, 30s
    Image technical QA                :s5f, after s5e, 10s

    section Stage 6
    Render reels (parallel)           :s6r, after s5f, 4m
    Render stories (parallel)         :s6s, after s5f, 1m
    Render teasers (parallel)         :s6t, after s5f, 1m
    Render covers (parallel)          :s6c, after s5f, 45s

    section Stage 7
    Render QA (30+ checks)            :s7a, after s6r, 25s
    Final Cut Review (3 perspectives) :s7b, after s7a, 2m30s
    Rate + present + pre-post check   :s7c, after s7b, 45s

    section Stage 8
    User posts to Instagram           :milestone, m3, after s7c, 0m
```

---

## Data Files Reference

| File | Location | Read by | Written by |
|------|----------|---------|------------|
| `verse-tracker.json` | `scripts/data/` | Step 0, 1 | Step 0 (atomic) |
| `chapter-metadata.json` | `scripts/data/` | Step 1 | Setup (cached) |
| `content-calendar.json` | `scripts/data/` | Step 1 | Step 1 |
| `content-insights.json` | `scripts/data/` | Step 2 | Step 1 |
| `retention-insights.json` | `scripts/data/` | Step 2 | Step 8 |
| `engagement-log.json` | `scripts/data/` | Step 1, 9 | Step 8 |
| `panel-weights.json` | `scripts/data/` | Step 3b, 5b | Step 9 |
| `user-preferences.json` | `scripts/data/` | Step 3c | Step 3c, 9 |
| `latest_gita_verse.json` | `output/` | Step 2, 3, 5, 6 | Step 1 |
| `text-variants.json` | `output/{ch}/{v}/` | Step 3b-d, 4 | Step 3a, 3b |
| `image-prompts.json` | per angle dir | Step 5b-d | Step 5a |
| `instagram-captions.md` | per angle dir | Step 8 | Step 5d |
| `final-cut-review.json` | per verse dir | Step 7c | Step 7b |
| `versions-comparison.md` | per verse dir | User | Step 7c |
| `pipeline-health.json` | `output/` | Monitoring | Pipeline end |
