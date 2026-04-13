# Gita IRL: Complete Pipeline Flow Diagram

## Master Pipeline Flow

```mermaid
flowchart TD
    START(["/daily-verse OR daily_pipeline.py"]) --> S0

    %% ===== STAGE 0: INIT =====
    subgraph S0["STAGE 0: Initialize"]
        S0_mkdir["mkdir -p output/YYYY-MM-DD"]
        S0_read["Read verse-tracker.json<br/>(current ch/verse/cycle)"]
        S0_special{"Special date<br/>override?"}
        S0_override["Override verse to<br/>calendar verse"]
        S0_seq["Use sequential<br/>next verse"]
        S0_mkdir --> S0_read --> S0_special
        S0_special -->|"Janmashtami, Diwali, etc."| S0_override
        S0_special -->|"Normal day"| S0_seq
    end

    S0 --> S1

    %% ===== STAGE 1: FETCH (PARALLEL) =====
    subgraph S1["STAGE 1: Fetch + Preprocess ~2 min PARALLEL"]
        direction TB
        subgraph S1_par["All 4 run in parallel"]
            S1a["fetch_gita_verse.py<br/>GET bhagavadgitaapi.in/slok/ch/sl<br/>GET bhagavadgitaapi.in/chapter/ch"]
            S1b["content_calendar.py --enforce<br/>Block 3+ day streaks<br/>(theme/structure/hook)"]
            S1c["generate_content_insights.py<br/>Performance recommendations<br/>from engagement-log.json"]
            S1d["weekly_consistency_check.py<br/>Scan last 7 days for<br/>repetition patterns"]
        end

        S1a_fail{"API<br/>down?"}
        S1a --> S1a_fail
        S1a_fail -->|"Yes"| S1a_gh["Fallback: GitHub raw<br/>vedicscriptures/bhagavad-gita"]
        S1a_fail -->|"No"| S1a_out
        S1a_gh --> S1a_out["latest_gita_verse.json<br/>(9 translations, 22+ commentaries)"]

        S1b_block{"Calendar<br/>blocks?"}
        S1b --> S1b_block
        S1b_block -->|"3+ streak"| S1b_warn["Warning: adjust<br/>choices in Step 3"]
        S1b_block -->|"OK"| S1b_pass["Calendar clear"]

        S1c --> S1c_out["content-insights.json"]
        S1d --> S1d_out["Consistency warnings"]
    end

    S1 --> S2

    %% ===== STAGE 2: STRATEGY (PARALLEL) =====
    subgraph S2["STAGE 2: Strategy Selection ~10s PARALLEL"]
        direction TB
        S2_read["Read latest_gita_verse.json<br/>Synthesize 9 translations + 22 commentaries"]

        subgraph S2_par["Run in parallel"]
            S2a["select_daily_strategy.py<br/><b>Hook Strategy (tone)</b><br/>mirror / reversal / therapist<br/>Explore/exploit bandit"]
            S2b["classify_hook_type.py<br/><b>Hook Type (structure)</b><br/>12 types: paradox, micro_scenario,<br/>confession, pattern_interrupt,<br/>open_question, direct_address,<br/>counterintuitive, cliffhanger,<br/>nobody_talks, statistical_anchor,<br/>emotional_timestamp, what_if_reframe"]
            S2c["classify_reel_structure.py --ab-test<br/><b>Reel Structure</b><br/>4 standard + 3 short-form"]
        end

        S2_read --> S2a & S2b & S2c

        S2a --> S2a_out["strategy + preferred types"]
        S2b --> S2b_out["hook type per angle"]
        S2c --> S2c_out["rank-1, rank-2, rank-3<br/>structure candidates"]
    end

    S2 --> S3

    %% ===== STAGE 3: CONTENT GENERATION =====
    subgraph S3["STAGE 3: Content Generation ~5-7 min"]
        direction TB

        %% 3a: Text variants
        subgraph S3a["3a. Generate Text Variants ~3 min"]
            S3a_gen["generate_text_variants.py<br/>Claude Opus 4.6 API<br/>Default: 6 variants | Full: 12 variants"]
            S3a_angles["6 Angles:<br/>Career, Relationships,<br/>Self-Awareness, Modern Life,<br/>Psychology, Short-Form"]
            S3a_fields["Per variant generates:<br/>hookQuestion, overallSummary,<br/>takeaway, dailyLifeExample,<br/>applyToday, punchline, setup,<br/>AI rating (5 dims), est. duration"]
            S3a_gen --> S3a_angles --> S3a_fields
        end

        %% 3b: Expert panel
        subgraph S3b["3b. 7-Expert Panel Review ~1.5-2 min"]
            S3b_launch["expert_panel_review.py<br/>Full parallel batch<br/>(6 variants x 7 experts = 42 reviews)"]
            subgraph S3b_experts["7 Expert Perspectives"]
                E1["Vedantic Scholar 20%<br/>Theological accuracy"]
                E2["Psychologist 15%<br/>Emotional safety"]
                E3["Social Media Expert 15%<br/>Hook power, retention"]
                E4["Modern Practitioner 15%<br/>Relatability"]
                E5["Cultural Consultant 10%<br/>Appropriation avoidance"]
                E6["First-Time Viewer 15%<br/>Beginner clarity"]
                E7["Effectiveness Coach 10%<br/>Message clarity"]
            end
            S3b_fail{"Review<br/>failed?"}
            S3b_consensus["Consensus: weighted score<br/>+ red flags + suggestions<br/>finalScore = (AI + Panel) / 2"]
            S3b_launch --> S3b_experts --> S3b_fail
            S3b_fail -->|"Exclude failed"| S3b_consensus
            S3b_fail -->|"All pass"| S3b_consensus
        end

        S3a --> S3b

        %% 3c: User selection
        subgraph S3c["3c. User Selects Variants INTERACTIVE"]
            S3c_present["present_variants.py --markdown<br/>Show FULL details per variant:<br/>hook + summary + takeaway +<br/>apply + scores + red flags"]
            S3c_user{{"USER PICKS 2-4 VARIANTS<br/>(only manual step)"}}
            S3c_present --> S3c_user
        end

        S3b --> S3c

        %% 3d: Version JSONs
        subgraph S3d["3d. Create Version JSONs"]
            S3d_create["create_version_jsons.py<br/>Renumber selections as v1, v2, v3..."]
            S3d_field["field_level_review.py<br/>3-expert per-field review<br/>Auto-rewrites weak fields"]
            S3d_create --> S3d_field
        end

        S3c --> S3d
    end

    S3 --> S4

    %% ===== STAGE 4: CONTENT QA =====
    subgraph S4["STAGE 4: Content QA Gate MUST PASS ~30s"]
        S4_run["qa_content.py --strict --side-by-side"]
        subgraph S4_checks["Hard Checks"]
            C1["No hyphens/dashes<br/>(HARD FAIL)"]
            C2["Cross-version uniqueness<br/>(hooks, takeaways differ)"]
            C3["Within-version repetition<br/>(hook != summary != takeaway)"]
            C4["Reel flow coherence<br/>(applyToday ends reel)"]
            C5["No vague language<br/>('This verse teaches us...')"]
            C6["No passive voice, filler<br/>('just', 'things', 'something')"]
        end

        S4_run --> S4_checks
        S4_pass{"QA<br/>Pass?"}
        S4_checks --> S4_pass
        S4_pass -->|"FAIL"| S4_fix["Fix flagged issues<br/>in version JSONs"]
        S4_fix --> S4_run
    end

    S4_pass -->|"PASS"| S4b

    %% ===== STAGE 4b: SLIDE REVIEW =====
    subgraph S4b["STAGE 4b: Review Slide Text INTERACTIVE"]
        S4b_show["Present ALL slide text per version:<br/>1. Hook slide text<br/>2. English slide text (summary + Sanskrit)<br/>3. Apply today text<br/>4. Daily life text (if in flow)"]
        S4b_user{{"USER CONFIRMS<br/>slide content OK"}}
        S4b_show --> S4b_user
        S4b_user -->|"Changes requested"| S4b_edit["Edit version JSONs"] --> S4_run
    end

    S4b_user -->|"Approved"| S5

    %% ===== STAGE 5: IMAGE GENERATION =====
    subgraph S5["STAGE 5: Images ~5-9 min"]
        direction TB

        %% 5a: Prompt generation
        subgraph S5a["5a. Generate Image Prompts ~10s"]
            S5a_gen["generate_image_prompts.py<br/>Static (default) or --dynamic (Gemini text API)"]
            S5a_slides["Per-slide prompts:<br/>Intro 1 (speaker close-up)<br/>Intro 2 (context wide shot)<br/>Hook (emotional anchor, dark center)<br/>Stanza (teaching visualized)<br/>Arc (resolution, multi-verse only)"]
            S5a_gen --> S5a_slides
        end

        %% 5a-qa: Auto-fix vague
        subgraph S5aqa["5a-qa. Auto-Fix Vague Prompts"]
            S5aqa_run["qa_image_prompts.py<br/>Detects generic prompts<br/>Rewrites using dailyLifeExample"]
        end

        S5a --> S5aqa

        %% 5b: 3-expert image panel
        subgraph S5b["5b. 3-Expert Image Panel ~1-1.5 min"]
            S5b_launch["expert_panel_images.py --fix<br/>Full parallel batch<br/>(N prompts x 3 experts)"]
            subgraph S5b_experts["3 Image Experts"]
                IE1["Art Director 40%<br/>Composition, dark zones"]
                IE2["Iconography Expert 30%<br/>Krishna/Arjuna accuracy"]
                IE3["Visual Strategist 30%<br/>Scroll-stopping power"]
            end
            S5b_score{"Score<br/>check"}
            S5b_rewrite["Auto-rewrite prompts<br/>scoring below 6/10"]
            S5b_fatal{"Any<br/>below 4/10<br/>after rewrite?"}
            S5b_manual["STOP: Manual<br/>review required"]

            S5b_launch --> S5b_experts --> S5b_score
            S5b_score -->|"Below 6"| S5b_rewrite --> S5b_fatal
            S5b_score -->|"6+ all pass"| S5b_ok["Prompts approved"]
            S5b_fatal -->|"Yes"| S5b_manual
            S5b_fatal -->|"No"| S5b_ok
        end

        S5aqa --> S5b

        %% 5c: Claude vision review + reference picks
        subgraph S5c["5c. Review Prompts + Pick Reference Images"]
            S5c_review["Claude reads image-prompts.json<br/>4 lenses: meaning match,<br/>iconographic accuracy,<br/>reel composition, emotional fit"]
            S5c_ref["Pick reference images from library/<br/>krishna/ arjuna/ sanjaya/<br/>dhritarashtra/ scenes/ modern/"]
            S5c_out["reference-picks.json"]
            S5c_review --> S5c_ref --> S5c_out
        end

        S5b --> S5c

        %% 5d: Generate images + captions (parallel)
        subgraph S5d["5d. Generate Images + Captions PARALLEL ~4-8 min"]
            subgraph S5d_par["Run in parallel"]
                S5d_img["generate_daily_images.py --sequential<br/>Playwright browser automation<br/>Gemini web chat (single tab)<br/>Reference images uploaded as style guide"]
                S5d_cap["generate_instagram_caption.py --json<br/>Captions for all versions"]
            end
            S5d_wm["remove_gemini_watermark.py<br/>NCC template matching +<br/>reverse alpha blending<br/>(automatic)"]
            S5d_retry{"Image<br/>gen failed?"}
            S5d_fallback["Library fallback image"]
            S5d_img --> S5d_wm
            S5d_img --> S5d_retry
            S5d_retry -->|"Safety filter / error"| S5d_fallback
            S5d_retry -->|"Success"| S5d_wm
        end

        S5c --> S5d

        %% 5e: Visual verify
        subgraph S5e["5e. Quick Visual Verify CLAUDE VISION ~30s"]
            S5e_check["View every generated image<br/>Check: no baked-in text,<br/>right subject, dark zones intact"]
            S5e_pass{"All<br/>pass?"}
            S5e_regen["Regenerate failed images<br/>--sequential --force"]
            S5e_check --> S5e_pass
            S5e_pass -->|"Baked text / wrong subject"| S5e_regen --> S5e_check
        end

        S5d --> S5e

        %% Image technical QA
        subgraph S5f["5f. Image Technical QA"]
            S5f_run["qa_images.py --theme THEME<br/>Dimensions, luminance,<br/>watermark remnants"]
        end

        S5e_pass -->|"All pass"| S5f
    end

    S5 --> S6

    %% ===== STAGE 6: RENDER =====
    subgraph S6["STAGE 6: Render ~5 min TRUE PARALLEL"]
        S6_copy["cp latest_gita_verse.json<br/>to output/YYYY-MM-DD/"]
        S6_render["render_all_versions.sh<br/>All assets launch simultaneously<br/>as background processes"]
        subgraph S6_assets["Parallel Render Jobs"]
            R1["GitaVerseDaily x N<br/>1080x1920 MP4 reels<br/>(data-driven from reelFlow)"]
            R2["InstagramStory x N<br/>1080x1920 PNG"]
            R3["InstagramStoryTeaser x N<br/>1080x1920 PNG"]
            R4["GitaVerseCover x N<br/>1080x1080 PNG"]
        end

        subgraph S6_overlays["Cinematic Overlays (applied to all)"]
            O1["Film grain 7%"]
            O2["Vignette 10%, 0.7 radius"]
            O3["5-stop gradient overlay<br/>(WCAG AA enforced)"]
            O4["White flash (2-frame)<br/>between hook and next"]
            O5["Ken Burns (per-slide motion)"]
            O6["Cross-dissolve (variable)"]
        end

        S6_copy --> S6_render --> S6_assets
    end

    S6 --> S7

    %% ===== STAGE 7: QA + PRESENT =====
    subgraph S7["STAGE 7: QA + Final Cut + Present ~2-3 min"]
        direction TB

        %% 7a: Render QA
        subgraph S7a["7a. Render QA (technical)"]
            S7a_run["qa_render.py --fix --thumbnails"]
            S7a_checks["30+ checks per asset:<br/>existence, file size, duration,<br/>resolution 1080x1920, no audio,<br/>cross-version visual diversity"]
            S7a_fail{"Any<br/>broken?"}
            S7a_fix["--fix auto-rerenders<br/>broken assets"]
            S7a_reqa["Selective re-QA<br/>(only fixed assets)"]
            S7a_run --> S7a_checks --> S7a_fail
            S7a_fail -->|"Broken"| S7a_fix --> S7a_reqa --> S7a_checks
            S7a_fail -->|"All pass"| S7a_ok["Render QA pass"]
        end

        %% 7b: Final Cut Review
        subgraph S7b["7b. Final Cut Review (holistic) ~2-3 min"]
            S7b_run["final_cut_review.py<br/>Extract key frames<br/>(hook, mid, end)"]
            subgraph S7b_panel["3 Perspectives"]
                FC1["Viewer Proxy 40%<br/>Stop scrolling? Watch to end?<br/>Save or share?"]
                FC2["Text Readability 30%<br/>Hook text instant? Body legible<br/>on background?"]
                FC3["Arc Coherence 30%<br/>hook -> teach -> apply<br/>feels like one story?"]
            end
            S7b_score{"Score<br/>check"}
            S7b_kill["KILL: version<br/>below 5/10"]
            S7b_run --> S7b_panel --> S7b_score
            S7b_score -->|"Below 5/10"| S7b_kill
            S7b_score -->|"5+ pass"| S7b_ok["Versions approved"]
        end

        S7a --> S7b

        %% 7c: Rate and present
        subgraph S7c["7c. Rate + Present + Pre-Post Check"]
            S7c_rate["Rate each version 1-10:<br/>Hook strength, Daily life specificity,<br/>Emotional angle, Coherence, Shareability"]
            S7c_platform["Assign platforms:<br/>Highest rated -> Instagram (primary)<br/>Emotional hook -> TikTok<br/>Intellectual hook -> YouTube Shorts<br/>Short-form (v6) -> Instagram (2nd post)"]
            S7c_compare["Write versions-comparison.md"]
            S7c_prepost["pre_post_check.py --version N<br/>Caption present, hashtags valid,<br/>assets exist, no hyphens,<br/>video silent, hook matches caption"]
            S7c_rate --> S7c_platform --> S7c_compare --> S7c_prepost
        end

        S7b --> S7c
    end

    S7 --> S8

    %% ===== STAGE 8: POST + LOG =====
    subgraph S8["STAGE 8: Post + Log MANUAL"]
        S8_post["User posts to Instagram:<br/>1. Upload silent MP4<br/>2. Paste caption<br/>3. Post pinned comment<br/>4. Post teaser story<br/>5. Post daily-life story (2-3h later)"]
        S8_log["log_performance.py --quick --version N"]
        S8_update["Update 24-48h later:<br/>views, likes, saves, shares,<br/>comments, retention-3s,<br/>retention-half, retention-full,<br/>drop-off-slide"]
        S8_post --> S8_log --> S8_update
    end

    S8 --> S9

    %% ===== STAGE 9: CALIBRATION (ASYNC) =====
    subgraph S9["STAGE 9: Panel Calibration ASYNC after 7+ posts"]
        S9_check{"7+ posts<br/>with engagement<br/>data?"}
        S9_cal["calibrate_panel.py<br/>Correlate predictions vs actual"]
        S9_adjust["Adjust expert weights<br/>Rank hook types<br/>Rank tonal strategies"]
        S9_write["Write panel-weights.json<br/>Updates bandits in<br/>select_daily_strategy.py +<br/>classify_hook_type.py"]
        S9_pref["track_user_preferences.py<br/>Learn angle selection patterns"]
        S9_check -->|"Yes"| S9_cal --> S9_adjust --> S9_write
        S9_check -->|"Not yet"| S9_skip["Skip, accumulate data"]
        S9_cal --> S9_pref
    end

    S9_write -.->|"Feeds back into<br/>next day's run"| S2
    S9_skip -.-> DONE
    S9_write --> DONE([Pipeline Complete<br/>30 assets per verse])

    %% ===== STYLING =====
    classDef parallel fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
    classDef interactive fill:#fff3e0,stroke:#e65100,stroke-width:2px
    classDef gate fill:#ffebee,stroke:#c62828,stroke-width:2px
    classDef expert fill:#e3f2fd,stroke:#1565c0,stroke-width:2px
    classDef output fill:#f3e5f5,stroke:#6a1b9a,stroke-width:1px

    class S1_par,S2_par,S5d_par,S6_assets parallel
    class S3c,S4b interactive
    class S4,S4_checks gate
    class S3b_experts,S5b_experts,S7b_panel expert
```

---

## Data Flow Diagram

```mermaid
flowchart LR
    subgraph INPUTS["Input Data"]
        VT["verse-tracker.json<br/>(ch, verse, cycle)"]
        API["bhagavadgitaapi.in<br/>(9 translations,<br/>22+ commentaries)"]
        GH["GitHub fallback<br/>(raw verse data)"]
        CAL["content-calendar.json"]
        INS["content-insights.json"]
        RET["retention-insights.json"]
        ENG["engagement-log.json"]
        PW["panel-weights.json"]
        LIB["library/<br/>578 images<br/>(krishna, arjuna,<br/>scenes, modern...)"]
    end

    subgraph PROCESS["Processing"]
        FETCH["Fetch + Preprocess"]
        STRAT["Strategy Selection<br/>(2 bandits)"]
        TEXT["Text Generation<br/>(Opus 4.6)"]
        PANEL7["7-Expert Text Panel"]
        QA_C["Content QA"]
        IMGPROMPT["Image Prompt Gen"]
        PANEL3["3-Expert Image Panel"]
        IMGGEN["Image Gen<br/>(Gemini Playwright)"]
        WMREM["Watermark Removal"]
        RENDER["Remotion Render"]
        QA_R["Render QA"]
        FINAL3["3-Perspective<br/>Final Cut Review"]
    end

    subgraph OUTPUTS["Output (per verse)"]
        JSONS["gita_verse_v1-N.json"]
        REELS["gita-irl-v1-N-final.mp4"]
        STORIES["gita-story-v1-N.png"]
        TEASERS["gita-story-teaser-v1-N.png"]
        COVERS["cover-v1-N.png"]
        CAPS["instagram-captions.md"]
        COMP["versions-comparison.md"]
        IMGS["images/ folder"]
    end

    VT --> FETCH
    API --> FETCH
    GH -.->|"fallback"| FETCH
    CAL --> FETCH
    INS --> STRAT
    RET --> STRAT
    PW --> PANEL7 & PANEL3

    FETCH --> STRAT --> TEXT --> PANEL7 --> QA_C --> IMGPROMPT --> PANEL3 --> IMGGEN --> WMREM --> RENDER --> QA_R --> FINAL3
    LIB --> IMGGEN

    FINAL3 --> JSONS & REELS & STORIES & TEASERS & COVERS & CAPS & COMP & IMGS
    ENG -.->|"feedback loop"| STRAT
```

---

## Reel Structure Decision Tree

```mermaid
flowchart TD
    VERSE["Input: Verse Content<br/>+ Yoga Path + Speaker"] --> CLASSIFY["classify_reel_structure.py"]

    CLASSIFY --> IS_SHORT{"Short-form<br/>eligible?<br/>(v6 only)"}

    IS_SHORT -->|"Yes"| SHORT_TYPE{"Verse<br/>character?"}
    SHORT_TYPE -->|"Famous shloka"| SD["Sanskrit Drop<br/>hook -> punchline -> verseStamp"]
    SHORT_TYPE -->|"Practical/relatable"| GP["Gut Punch<br/>setup -> punchline -> verseStamp"]
    SHORT_TYPE -->|"Default"| SM["Short Mirror<br/>hook -> punchline -> verseStamp"]

    IS_SHORT -->|"No (v1-v5)"| LONG_TYPE{"Verse<br/>characteristics?"}
    LONG_TYPE -->|"Short, practical,<br/>clear action"| PUNCHY["Punchy<br/>hook -> english -> applyToday"]
    LONG_TYPE -->|"Karma Yoga,<br/>duty, ethics"| PS["Problem Solver<br/>hook -> english -> [commentary] -> applyToday"]
    LONG_TYPE -->|"Metaphysical,<br/>famous verse"| REV["Revelation<br/>hook -> english -> commentary -> applyToday"]
    LONG_TYPE -->|"Emotional,<br/>devotional"| STORY["Story<br/>hook -> english -> applyToday"]

    subgraph SLIDES["Slide Components"]
        direction LR
        HOOK["HookSlide<br/>3s, large text<br/>no branding"]
        ENG["EnglishSlide<br/>auto (3.5 wps)<br/>Title + Sanskrit +<br/>Yoga + Karaoke"]
        APPLY["ApplyTodaySlide<br/>4s, context +<br/>emphasis, ENDS REEL"]
        COMM["CommentarySlide<br/>5s, scholar insight"]
        DAILY["DailyLifeSlide<br/>5s, modern scenario"]
        PUNCH["KaraokeCaption<br/>auto, one-liner"]
        SETUP["SetupSlide<br/>5s, micro-scenario"]
        STAMP["VerseStampSlide<br/>3s, ch/verse + apply"]
    end
```

---

## Hook System (Two Independent Axes)

```mermaid
flowchart TD
    VERSE["Verse + Angle"] --> AXIS1 & AXIS2

    subgraph AXIS1["Axis 1: Hook Strategy (TONE)"]
        direction TB
        BANDIT1["Explore/Exploit Bandit<br/>(select_daily_strategy.py)"]
        MIRROR["Mirror<br/>reflects viewer's own experience"]
        REVERSAL["Reversal<br/>flips expectation"]
        THERAPIST["Therapist<br/>names the feeling"]
        BANDIT1 --> MIRROR & REVERSAL & THERAPIST
    end

    subgraph AXIS2["Axis 2: Hook Type (STRUCTURE)"]
        direction TB
        CLASSIFY2["Verse + Angle Classification<br/>(classify_hook_type.py)"]
        T1["paradox"]
        T2["pattern_interrupt"]
        T3["confession"]
        T4["micro_scenario"]
        T5["open_question"]
        T6["direct_address"]
        T7["counterintuitive"]
        T8["cliffhanger"]
        T9["nobody_talks"]
        T10["statistical_anchor"]
        T11["emotional_timestamp"]
        T12["what_if_reframe"]
        CLASSIFY2 --> T1 & T2 & T3 & T4 & T5 & T6 & T7 & T8 & T9 & T10 & T11 & T12
    end

    AXIS1 & AXIS2 --> COMBINE["Combined Hook<br/>e.g. 'paradox' hook written<br/>in 'therapist' tone"]
    COMBINE --> PERF["Performance tracking<br/>after 10+ samples per arm,<br/>bandits promote top performers"]
    PERF -.->|"Feedback"| BANDIT1
    PERF -.->|"Feedback"| CLASSIFY2
```

---

## Expert Panel Details

```mermaid
flowchart TD
    subgraph TEXT_PANEL["Stage 3b: Text Panel (7 Experts, 42 parallel reviews)"]
        direction LR
        TV1["Variant 1"] & TV2["Variant 2"] & TV3["Variant 3"] & TV4["Variant 4"] & TV5["Variant 5"] & TV6["Variant 6"]

        subgraph EXPERTS_7["Each variant reviewed by all 7"]
            TE1["Vedantic Scholar 20%"]
            TE2["Psychologist 15%"]
            TE3["Social Media 15%"]
            TE4["Modern Practitioner 15%"]
            TE5["Cultural Consultant 10%"]
            TE6["First-Time Viewer 15%"]
            TE7["Effectiveness Coach 10%"]
        end

        TV1 & TV2 & TV3 & TV4 & TV5 & TV6 --> EXPERTS_7
        EXPERTS_7 --> CONSENSUS["Consensus Score<br/>finalScore = (AI + Panel) / 2<br/>+ red flags + suggestions"]
    end

    subgraph IMAGE_PANEL["Stage 5b: Image Panel (3 Experts, N x 3 parallel reviews)"]
        direction LR
        IP1["Prompt 1<br/>(hook)"] & IP2["Prompt 2<br/>(stanza)"] & IP3["Prompt 3<br/>(daily life)"]

        subgraph EXPERTS_3["Each prompt reviewed by all 3"]
            IE1["Art Director 40%"]
            IE2["Iconography Expert 30%"]
            IE3["Visual Strategist 30%"]
        end

        IP1 & IP2 & IP3 --> EXPERTS_3
        EXPERTS_3 --> IMG_SCORE{"Score >= 6?"}
        IMG_SCORE -->|"No"| REWRITE["Auto-rewrite prompt"]
        IMG_SCORE -->|"Yes"| APPROVED["Prompt approved"]
    end

    subgraph FINAL_PANEL["Stage 7b: Final Cut Review (3 Perspectives per version)"]
        direction LR
        FRAMES["Key frames extracted<br/>(hook, mid, end)"]

        subgraph PERSP_3["3 Review Perspectives"]
            FP1["Viewer Proxy 40%<br/>Would I save this?"]
            FP2["Text Readability 30%<br/>Legible at all scales?"]
            FP3["Arc Coherence 30%<br/>One story start to end?"]
        end

        FRAMES --> PERSP_3
        PERSP_3 --> FINAL_SCORE{"Score >= 5?"}
        FINAL_SCORE -->|"No"| KILL["KILL version"]
        FINAL_SCORE -->|"Yes"| SHIP["Ship version"]
    end
```

---

## Feedback Loop

```mermaid
flowchart TD
    POST["Post reel to Instagram"] --> WAIT["Wait 24-48 hours"]
    WAIT --> LOG["log_performance.py --update<br/>views, likes, saves, shares,<br/>comments, retention-3s,<br/>retention-half, retention-full,<br/>drop-off-slide"]

    LOG --> ENG_LOG["engagement-log.json"]
    LOG --> RET_LOG["retention-insights.json"]

    ENG_LOG --> ENOUGH{"7+ posts<br/>with data?"}

    ENOUGH -->|"Yes"| CAL["calibrate_panel.py"]

    CAL --> ADJ_W["Adjust expert weights<br/>(experts who predict<br/>saves/shares better<br/>get more influence)"]
    CAL --> RANK_T["Rank hook TYPES<br/>by actual effectiveness"]
    CAL --> RANK_S["Rank hook STRATEGIES<br/>by actual effectiveness"]
    CAL --> PREF["track_user_preferences.py<br/>Learn angle selection patterns"]

    ADJ_W --> PW["panel-weights.json"]
    RANK_T --> HT_BANDIT["classify_hook_type.py<br/>bandit updates"]
    RANK_S --> HS_BANDIT["select_daily_strategy.py<br/>bandit updates"]
    PREF --> UP["user-preferences.json"]

    PW -.->|"Next run"| NEXT["Stage 3b: Panel uses<br/>calibrated weights"]
    HT_BANDIT -.->|"Next run"| NEXT2["Stage 2: Hook type<br/>selection informed"]
    HS_BANDIT -.->|"Next run"| NEXT3["Stage 2: Strategy<br/>selection informed"]

    ENOUGH -->|"Not yet"| SKIP["Accumulate data,<br/>use default weights"]

    subgraph METRICS["Tracked Metrics"]
        M1["3-second retention"]
        M2["Half-way retention"]
        M3["Full completion rate"]
        M4["Drop-off slide type"]
        M5["Saves (engagement quality)"]
        M6["Shares"]
        M7["Comments"]
        M8["Hook type + strategy correlation"]
    end
```

---

## Image Generation Pipeline (Detail)

```mermaid
flowchart TD
    PROMPTS["image-prompts.json<br/>(per slide)"] --> QA_PROMPT["qa_image_prompts.py<br/>Detect generic prompts"]

    QA_PROMPT --> VAGUE{"Vague<br/>prompt?"}
    VAGUE -->|"Yes"| REWRITE["Rewrite using<br/>dailyLifeExample text"]
    VAGUE -->|"No"| PANEL
    REWRITE --> PANEL

    PANEL["expert_panel_images.py --fix<br/>3-expert review"] --> SCORE{"Score?"}
    SCORE -->|"Below 6"| AUTO_FIX["Auto-rewrite from<br/>highest-weight expert"]
    SCORE -->|"6+"| GENERATE
    AUTO_FIX --> RECHECK{"Below 4<br/>after fix?"}
    RECHECK -->|"Yes"| MANUAL_STOP["STOP: Manual review"]
    RECHECK -->|"No"| GENERATE

    GENERATE["generate_daily_images.py --sequential"]

    subgraph GEMINI["Gemini Web Chat (Playwright)"]
        BROWSER["Launch Chromium<br/>(automation profile)"]
        UPLOAD_REF["Upload reference image<br/>from library/ as style guide"]
        SEND_PROMPT["Send image prompt<br/>+ on-screen text context"]
        WAIT_IMG["Wait for generation<br/>(~30-60s per image)"]
        DOWNLOAD["Download 1080x1920 PNG"]

        BROWSER --> UPLOAD_REF --> SEND_PROMPT --> WAIT_IMG --> DOWNLOAD
    end

    GENERATE --> GEMINI

    DOWNLOAD --> WM_CHECK{"Watermark<br/>detected?"}
    WM_CHECK -->|"Yes"| WM_REMOVE["remove_gemini_watermark.py<br/>NCC template matching +<br/>reverse alpha blending"]
    WM_CHECK -->|"No"| SAVE

    WM_REMOVE --> WM_OK{"Removal<br/>succeeded?"}
    WM_OK -->|"Yes"| SAVE["Save to output/images/"]
    WM_OK -->|"No"| MANUAL_WM["Flag for manual removal<br/>at pilio.ai"]

    DOWNLOAD --> GEN_FAIL{"Generation<br/>failed?"}
    GEN_FAIL -->|"Safety filter"| RETRY["Retry with<br/>softened prompt<br/>(up to 3 attempts)"]
    GEN_FAIL -->|"Network/crash"| RETRY
    RETRY --> RETRY_OK{"Retry<br/>succeeded?"}
    RETRY_OK -->|"No after 3"| FALLBACK["Library fallback<br/>keyword-matched image"]
    RETRY_OK -->|"Yes"| WM_CHECK

    SAVE --> VERIFY["5e. Visual Verify<br/>(Claude Vision)"]
    VERIFY --> V_CHECK{"Baked text?<br/>Wrong subject?<br/>No dark zones?"}
    V_CHECK -->|"Fail"| FORCE_REGEN["--sequential --force<br/>regenerate"]
    FORCE_REGEN --> GEMINI
    V_CHECK -->|"Pass"| TECH_QA["qa_images.py<br/>Dimensions, luminance"]

    subgraph LOG_BOX["Diagnostic Logging"]
        L1["[LOG] Model, aspect, prompt length"]
        L2["[LOG] API attempt N/3"]
        L3["[LOG] Response: N image(s)"]
        L4["[LOG] Saved to file (bytes)"]
        L5["[LOG] On failure: exception,<br/>HTTP status, response body"]
    end
```

---

## Remotion Render Architecture

```mermaid
flowchart TD
    PROPS["gita_verse_vN.json<br/>(reelFlow + all content)"] --> DAILY["GitaVerseDaily.tsx<br/>Reads props.reelFlow array"]

    DAILY --> FLOW_PARSE["Parse SlideConfig[]<br/>Compute per-slide durations<br/>Total = sum of all slides"]

    FLOW_PARSE --> SEQUENCE["Remotion <Sequence> per slide"]

    subgraph SLIDE_RENDER["Slide Rendering (per slide in reelFlow)"]
        direction TB

        BG["KenBurnsImage<br/>Background from imageSet[]<br/>Content-aware motion"]

        subgraph OVERLAYS["Overlay Stack (every slide)"]
            OV1["5-stop gradient overlay<br/>(dark top + bottom for text)"]
            OV2["FilmGrainOverlay<br/>7% opacity, animated"]
            OV3["VignetteOverlay<br/>10%, 0.7 radius"]
        end

        subgraph CONTENT["Slide Content (by type)"]
            HOOK_S["HookSlide<br/>hookQuestion<br/>52-76px dynamic"]
            ENG_S["EnglishSlide<br/>BHAGAVAD GITA 62px gold<br/>Ch/Verse 39px<br/>Gold line 650px<br/>Sanskrit 58px amber<br/>Yoga name 32px<br/>Karaoke 45px white 3.5wps"]
            APPLY_S["ApplyTodaySlide<br/>Context (italic) +<br/>Emphasis (bold)"]
            COMM_S["CommentarySlide<br/>Scholar quote"]
            DAILY_S["DailyLifeSlide<br/>Modern scenario"]
            PUNCH_S["KaraokeCaption<br/>60px karaoke"]
            SETUP_S["SetupSlide<br/>64px static"]
            STAMP_S["VerseStampSlide<br/>Ch/verse + apply"]
        end

        BG --> OVERLAYS --> CONTENT
    end

    SEQUENCE --> SLIDE_RENDER

    subgraph TRANSITIONS["Transitions"]
        T_FLASH["White flash (2-frame)<br/>after hook slide"]
        T_HARD["Hard cut (3 frames)<br/>out of hook"]
        T_SLOW["Slow dissolve (10 frames)<br/>reflective transitions"]
        T_SHORT["Short reel: all<br/>transitions scaled 60%"]
    end

    SLIDE_RENDER --> TRANSITIONS --> FINAL_MP4["1080x1920 H.264 MP4<br/>Silent (no audio)"]

    subgraph ALSO_RENDER["Also Rendered (parallel)"]
        STORY_R["InstagramStory.tsx<br/>1080x1920 PNG"]
        TEASER_R["InstagramStoryTeaser.tsx<br/>1080x1920 PNG"]
        COVER_R["GitaVerseCover.tsx<br/>1080x1080 PNG<br/>(BHAGAVAD GITA gold +<br/>Sanskrit line + badge + date)"]
    end
```

---

## Timeline View (Default Mode ~17-22 min)

```mermaid
gantt
    title Pipeline Execution Timeline (Default Mode)
    dateFormat mm:ss
    axisFormat %M:%S

    section Stage 1
    Fetch + Preprocess (parallel)     :s1, 00:00, 2m

    section Stage 2
    Strategy + Structure (parallel)   :s2, after s1, 10s

    section Stage 3
    Generate 6 text variants (Opus)   :s3a, after s2, 3m
    7-Expert panel (42 parallel)      :s3b, after s3a, 2m
    USER: Select 2-4 variants         :milestone, s3c, after s3b, 0m
    Create version JSONs + field review :s3d, after s3b, 30s

    section Stage 4
    Content QA gate                   :s4, after s3d, 30s
    Review slides with user           :milestone, s4b, after s4, 0m

    section Stage 5
    Generate image prompts            :s5a, after s4, 10s
    3-Expert image panel              :s5b, after s5a, 1m30s
    Review prompts + pick references  :s5c, after s5b, 30s
    Generate images (Gemini seq)      :s5d, after s5c, 6m
    Generate captions (parallel)      :s5cap, after s5c, 10s
    Visual verify                     :s5e, after s5d, 30s

    section Stage 6
    Render all versions (parallel)    :s6, after s5e, 5m

    section Stage 7
    Render QA (--fix)                 :s7a, after s6, 30s
    Final Cut Review (3 perspectives) :s7b, after s7a, 2m30s
    Rate + present + pre-post check   :s7c, after s7b, 1m

    section Stage 8
    User posts to Instagram           :milestone, s8, after s7c, 0m
```
