# Text Data Flow: From Sanskrit to Instagram

Visual diagrams showing how text moves through the GitaIRL pipeline—from source retrieval to content generation.

---

## 1. Source Data Retrieval Flow

```mermaid
flowchart TB
    START["Daily Pipeline Start"] --> TRACKER["Read verse-tracker.json<br/>(current_chapter, current_verse)"]
    
    TRACKER --> SPECIAL{"Special Date?<br/>(Jan 1, Jun 21, etc.)"}
    SPECIAL -->|"Yes"| OVERRIDE["Override to Special Verse<br/>(e.g., BG 2.47 for Jan 1)"]
    SPECIAL -->|"No"| SEQUENTIAL["Use Sequential Verse<br/>(skip ranges: 1.1-2.10)"]
    
    OVERRIDE --> FETCH
    SEQUENTIAL --> FETCH
    
    FETCH["<b>GitHub API Fetch</b><br/>vedicscriptures/bhagavad-gita"]
    
    FETCH --> SLOK["Fetch Verse JSON<br/>/slok/bhagavadgita_chapter_{ch}_slok_{vs}.json"]
    FETCH --> CHAPTER["Fetch Chapter JSON<br/>/chapter/bhagavadgita_chapter_{ch}.json"]
    
    SLOK --> PARSE["<b>Parse Verse Data</b>"]
    CHAPTER --> PARSE
    
    subgraph PARSE ["Parse & Structure"]
        direction TB
        P1["Extract Sanskrit<br/>(Devanagari + transliteration)"]
        P2["Extract 9 Translations<br/>(Sivananda, Prabhupada, etc.)"]
        P3["Extract 22+ Commentaries<br/>(English, Hindi, Sanskrit)"]
        P4["Identify Speaker<br/>(Krishna/Arjuna/Sanjaya)"]
        P5["Add Chapter Context<br/>(theme, yoga path, summary)"]
    end
    
    PARSE --> OUTPUT["<b>Output: gita_verse.json</b><br/>{<br/>  _id: 'BG2.47',<br/>  chapter: 2,<br/>  verse: 47,<br/>  sanskritLines: [...],<br/>  transliteration: '...',<br/>  translations: {9 scholars},<br/>  commentaries: {22+ sources},<br/>  speaker: 'Sri Krishna',<br/>  chapterName: '...',<br/>  yogaPath: 'Karma Yoga'<br/>}"]
    
    OUTPUT --> SAVE["Save to:<br/>• output/latest_gita_verse.json<br/>• output/{chapter}/{verse}/gita_verse.json"]
    
    style FETCH fill:#e3f2fd,stroke:#1976d2,stroke-width:2px
    style OUTPUT fill:#fff3e0,stroke:#f57c00,stroke-width:2px
    style SAVE fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
```

---

## 2. Translation & Commentary Extraction

```mermaid
flowchart LR
    INPUT["Raw Verse JSON<br/>from GitHub API"] --> EXTRACT
    
    subgraph EXTRACT ["Data Extraction"]
        direction TB
        
        subgraph TRANS ["English Translations (et)"]
            T1["Swami Sivananda<br/>(Integral Yoga)"]
            T2["Swami Prabhupada<br/>(Gaudiya Vaishnavism)"]
            T3["Shri Purohit Swami<br/>(Classical)"]
            T4["Dr. S. Sankaranarayan<br/>(Academic)"]
            T5["Swami Adidevananda<br/>(Vishishtadvaita)"]
            T6["Swami Gambirananda<br/>(Advaita Vedanta)"]
            T7["Sri Shankaracharya<br/>(8th century)"]
            T8["Sri Ramanuja<br/>(11th century)"]
            T9["Sri Abhinavagupta<br/>(Kashmir Shaivism)"]
        end
        
        subgraph COMM ["English Commentaries (ec)"]
            C1["Deep explanations<br/>from each scholar"]
            C2["Historical context"]
            C3["Philosophical analysis"]
            C4["Practical implications"]
        end
        
        subgraph HINDI ["Hindi Translations (ht)"]
            H1["Swami Ramsukhdas"]
            H2["Swami Tejomayananda"]
            H3["Others (5-10 sources)"]
        end
        
        subgraph SANS ["Sanskrit Commentaries (sc)"]
            S1["Traditional bhashya texts"]
            S2["Ancient commentaries"]
        end
    end
    
    EXTRACT --> STRUCT["<b>Structured Output</b><br/>translations: {<br/>  'Swami Sivananda': 'text...',<br/>  'Swami Prabhupada': 'text...',<br/>  ...<br/>}<br/>commentaries: {<br/>  english_commentaries: {...},<br/>  hindi_translations: {...},<br/>  sanskrit_commentaries: {...}<br/>}"]
    
    style INPUT fill:#e3f2fd,stroke:#1976d2,stroke-width:2px
    style STRUCT fill:#fff3e0,stroke:#f57c00,stroke-width:2px
```

---

## 3. Meaning Lock Process (4-Expert Panel)

```mermaid
flowchart TD
    INPUT["gita_verse.json<br/>(Sanskrit + 9 translations + 22 commentaries)"] --> PANEL
    
    subgraph PANEL ["Stage 1.5: 4-Expert Interpretation Panel (PARALLEL)"]
        direction LR
        
        subgraph E1 ["Expert 1: The Scholar"]
            E1A["Tradition:<br/>Advaita Vedanta<br/>(Shankaracharya)"]
            E1B["Lens:<br/>Philosophical truth"]
            E1C["Question:<br/>What is the absolute<br/>principle here?"]
            E1D["Output:<br/>• meaning_statement<br/>• key_concept<br/>• not_this<br/>• confidence (1-10)"]
        end
        
        subgraph E2 ["Expert 2: The Devotee"]
            E2A["Tradition:<br/>Vishishtadvaita<br/>(Ramanujacharya)"]
            E2B["Lens:<br/>Relational/heart truth"]
            E2C["Question:<br/>What about connection<br/>and surrender?"]
            E2D["Output:<br/>• meaning_statement<br/>• key_concept<br/>• not_this<br/>• confidence (1-10)"]
        end
        
        subgraph E3 ["Expert 3: The Pragmatist"]
            E3A["Tradition:<br/>Karma Yoga<br/>(Tilak/Vivekananda)"]
            E3B["Lens:<br/>Action truth"]
            E3C["Question:<br/>What does this<br/>tell you to do?"]
            E3D["Output:<br/>• meaning_statement<br/>• key_concept<br/>• not_this<br/>• confidence (1-10)"]
        end
        
        subgraph E4 ["Expert 4: The Psychologist"]
            E4A["Tradition:<br/>Modern psychological<br/>lens"]
            E4B["Lens:<br/>Inner truth"]
            E4C["Question:<br/>What about the<br/>human mind/ego?"]
            E4D["Output:<br/>• meaning_statement<br/>• key_concept<br/>• not_this<br/>• confidence (1-10)"]
        end
    end
    
    PANEL --> SYNTHESIS["<b>Synthesis Phase</b><br/>Find what ALL experts agree on"]
    
    SYNTHESIS --> LOCKED["<b>Locked Meaning</b><br/>{<br/>  anchorMeaning: '40-50 word core teaching',<br/>  universalPrinciple: '10-15 word truth',<br/>  meaningBoundary: 'what it does NOT mean',<br/>  tension: 'paradox/counterintuitive truth',<br/>  expertConsensus: '4/4' or '3/4',<br/>  expertStatements: [4 expert outputs]<br/>}"]
    
    LOCKED --> SCORING["<b>Life Area Suitability</b><br/>Score each area (0-4):<br/>• Career/Professional<br/>• Relationships<br/>• Self-Awareness<br/>• Modern Life<br/>• Psychology<br/>• Short-Form"]
    
    SCORING --> FINAL["<b>Final Output</b><br/>lockedMeaning added to gita_verse.json<br/>{<br/>  ...existing verse data...,<br/>  lockedMeaning: {<br/>    ...locked meaning...,<br/>    approved_areas: ['Career', 'Psychology'],<br/>    rejected_areas: ['Relationships']<br/>  }<br/>}"]
    
    style INPUT fill:#e3f2fd,stroke:#1976d2,stroke-width:2px
    style SYNTHESIS fill:#fff3e0,stroke:#f57c00,stroke-width:2px
    style LOCKED fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
    style FINAL fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px
```

---

## 4. Content Generation Flow (Constrained by Locked Meaning)

```mermaid
flowchart TD
    INPUT["gita_verse.json + lockedMeaning"] --> STRATEGY["<b>Stage 2: Strategy Selection</b><br/>3 classifiers (PARALLEL):<br/>• Tonal strategy (mirror/reversal/therapist)<br/>• Hook type (paradox/scenario/etc.)<br/>• Reel structure (punchy/story/etc.)"]
    
    STRATEGY --> GEN["<b>Stage 3: Generate Text Variants</b>"]
    
    subgraph GEN ["Content Generation (6-12 variants)"]
        direction TB
        
        A1["For each APPROVED area:<br/>(rejected areas skipped)"]
        A1 --> A2["Career/Professional<br/>(agency entry point)"]
        A1 --> A3["Relationships<br/>(connection entry point)"]
        A1 --> A4["Self-Awareness<br/>(recognition entry point)"]
        A1 --> A5["Modern Life<br/>(integration entry point)"]
        A1 --> A6["Psychology<br/>(clarity entry point)"]
        A1 --> A7["Short-Form<br/>(impact entry point)"]
        
        subgraph PROMPT ["Build Prompt for Each Area"]
            direction TB
            PR1["LOCKED MEANING (invariant):<br/>• anchorMeaning<br/>• universalPrinciple<br/>• meaningBoundary<br/>• tension"]
            PR2["SOURCE DATA:<br/>• 9 translations<br/>• 22+ commentaries<br/>• Sanskrit text"]
            PR3["CONSTRAINTS:<br/>• Angle (emotional entry)<br/>• Tonal strategy<br/>• Hook type format<br/>• Word budgets"]
        end
        
        A2 & A3 & A4 & A5 & A6 & A7 --> PROMPT
        PROMPT --> CLAUDE["<b>Claude Opus 4.6 API</b><br/>Generate variant"]
        
        CLAUDE --> VARIANT["<b>Variant Output</b><br/>{<br/>  angle: 'Career',<br/>  hookQuestion: '6-18 words',<br/>  overallSummary: '35-55 words',<br/>  takeaway: '8-25 words',<br/>  dailyLifeExample: '25-50 words',<br/>  applyToday: '8-14 words'<br/>}"]
    end
    
    VARIANT --> CHECK["<b>Meaning Adherence Check</b><br/>• Does summary express anchorMeaning?<br/>• Does takeaway derive from principle?<br/>• Does example illustrate same teaching?<br/>• Does action enact principle?"]
    
    CHECK -->|"PASS"| COLLECT["<b>Collect All Variants</b><br/>text-variants.json"]
    CHECK -->|"FAIL"| REGEN["Regenerate variant<br/>(with stronger constraints)"]
    REGEN --> CLAUDE
    
    COLLECT --> PANEL["<b>Stage 3b: 7-Expert Panel Review</b><br/>42 parallel reviews (7 experts × 6 variants)<br/>• Vedantic Scholar (20%)<br/>• Psychologist (15%)<br/>• Social Media Expert (15%)<br/>• Modern Practitioner (15%)<br/>• First-Time Viewer (15%)<br/>• Cultural Consultant (10%)<br/>• Meaning Guardian (veto power)"]
    
    PANEL --> SELECT{{"<b>Stage 3c: User Selection</b><br/>Pick 2-4 variants<br/>(manual step)"}}
    
    SELECT --> QA["<b>Stage 4: Content QA Gate</b><br/>30+ checks:<br/>• Word budgets<br/>• No hyphens<br/>• No vague language<br/>• Cross-variant uniqueness<br/>• Reel flow coherence<br/>• Meaning adherence > 6/10"]
    
    QA -->|"PASS"| COMPRESS["<b>Stage 5: 3-Pass Compression</b><br/>Pass 1 (Surgeon): structural cleanup<br/>Pass 2 (Poet): language tightening<br/>Pass 3 (Reader): coherence check"]
    QA -->|"FAIL"| REGEN
    
    COMPRESS --> FINAL["<b>Final Output</b><br/>gita_verse_v1.json<br/>gita_verse_v2.json<br/>...<br/>(Ready for image generation)"]
    
    style INPUT fill:#e3f2fd,stroke:#1976d2,stroke-width:2px
    style CLAUDE fill:#fff3e0,stroke:#f57c00,stroke-width:2px
    style SELECT fill:#ffebee,stroke:#c62828,stroke-width:2px
    style FINAL fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
```

---

## 5. Meaning Adherence Traceability

```mermaid
flowchart LR
    LOCKED["<b>Locked Meaning</b><br/>(invariant constraint)"] --> TRACE
    
    subgraph TRACE ["Traceability Rules"]
        direction TB
        
        subgraph ANCHOR ["anchorMeaning<br/>(40-50 word core teaching)"]
            A1["Must appear in<br/>overallSummary<br/>(in angle's language)"]
        end
        
        subgraph PRINCIPLE ["universalPrinciple<br/>(10-15 word truth)"]
            P1["Must be source of<br/>takeaway"]
            P2["Must guide<br/>applyToday action"]
        end
        
        subgraph BOUNDARY ["meaningBoundary<br/>(what it's NOT)"]
            B1["Prevents<br/>decorative spirituality"]
            B2["Flags if verse is<br/>just flavor text"]
        end
        
        subgraph TENSION ["tension<br/>(paradox/surprise)"]
            T1["Becomes raw material<br/>for hookQuestion"]
            T2["Surfaces in<br/>dailyLifeExample"]
        end
    end
    
    TRACE --> VALIDATE["<b>Validation Checks</b>"]
    
    subgraph VALIDATE ["3 Integrity Tests"]
        V1["1. Krishna Voice Test<br/>(Would Krishna say this?)<br/>Score 1-10, fail if < 5"]
        V2["2. Gita-Dependent Test<br/>(Is verse foundational or decorative?)<br/>Flag if decorative"]
        V3["3. Seeker Trust Test<br/>(Would a sincere seeker trust this?)<br/>Score 1-10, fail if < 5"]
    end
    
    VALIDATE --> GUARDIAN["<b>Meaning Guardian</b><br/>(Expert panel veto)"]
    
    GUARDIAN --> SCORE["meaning_adherence score<br/>(1-10)"]
    
    SCORE -->|"< 6"| REJECT["AUTOMATIC FLAG<br/>(regardless of other scores)"]
    SCORE -->|">= 6"| APPROVE["APPROVED<br/>(proceed to QA)"]
    
    style LOCKED fill:#e3f2fd,stroke:#1976d2,stroke-width:3px
    style REJECT fill:#ffebee,stroke:#c62828,stroke-width:2px
    style APPROVE fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
```

---

## 6. Source Authority Hierarchy

```mermaid
flowchart TD
    TOP["<b>Source Authority Hierarchy</b><br/>(highest → lowest)"]
    
    TOP --> L1["<b>Level 1: Sanskrit Text</b><br/>Authoritative source<br/>(Gita Press edition via vedicscriptures repo)<br/>🔒 Immutable"]
    
    L1 --> L2["<b>Level 2: Ancient Commentaries</b><br/>Sri Shankaracharya (8th century)<br/>Sri Ramanuja (11th century)<br/>Sri Abhinavagupta (Kashmir Shaivism)<br/>📜 Primary interpretation"]
    
    L2 --> L3["<b>Level 3: Modern Translations</b><br/>9 scholars (Sivananda, Prabhupada, etc.)<br/>English rendering of Sanskrit<br/>📖 Multiple perspectives"]
    
    L3 --> L4["<b>Level 4: Locked Meaning</b><br/>4-expert panel synthesis<br/>(Scholar, Devotee, Pragmatist, Psychologist)<br/>🔐 Consensus-based constraint"]
    
    L4 --> L5["<b>Level 5: Generated Content</b><br/>Instagram text variants (6-12 per verse)<br/>Constrained by locked meaning<br/>✨ Creative expression"]
    
    subgraph FLOW ["Data Flow Direction"]
        F1["Sanskrit"] --> F2["Ancient<br/>Commentary"]
        F2 --> F3["Modern<br/>Translation"]
        F3 --> F4["Locked<br/>Meaning"]
        F4 --> F5["Instagram<br/>Content"]
    end
    
    L5 --> CHECK["<b>Validation</b><br/>Each level must be<br/>traceable to levels above"]
    
    style L1 fill:#e3f2fd,stroke:#1976d2,stroke-width:3px
    style L2 fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px
    style L4 fill:#fff3e0,stroke:#f57c00,stroke-width:2px
    style L5 fill:#e8f5e9,stroke:#388e3c,stroke-width:2px
```

---

## 7. Complete Data Flow Timeline

```mermaid
gantt
    title Text Data Flow: Sanskrit to Instagram (18-minute pipeline)
    dateFormat mm:ss
    axisFormat %M:%S
    
    section Retrieval
    Fetch verse (GitHub API)           :00:00, 00:30
    Parse translations (9 sources)     :00:30, 00:20
    Parse commentaries (22 sources)    :00:50, 00:40
    Structure verse JSON               :01:30, 00:30
    
    section Interpretation
    4-expert panel (parallel)          :02:00, 01:30
    Synthesis (lock meaning)           :03:30, 00:40
    Life area scoring                  :04:10, 00:30
    Save locked meaning                :04:40, 00:10
    
    section Strategy
    Tonal strategy (bandit)            :04:50, 00:10
    Hook type classifier               :04:50, 00:10
    Reel structure classifier          :04:50, 00:10
    
    section Generation
    Generate 6 variants (parallel)     :05:00, 03:00
    7-expert panel review (42 reviews) :08:00, 02:00
    User selection (manual)            :10:00, 01:00
    Create version JSONs               :11:00, 00:30
    Field-level review                 :11:30, 00:30
    
    section Validation
    Content QA gate (30+ checks)       :12:00, 00:30
    User review slide text (manual)    :12:30, 01:00
    3-pass compression                 :13:30, 01:00
    
    section Downstream
    Image generation                   :14:30, 05:00
    Video rendering                    :19:30, 05:00
    Final QA + present                 :24:30, 03:00
```

---

## Key Insights

### Data Sources
- **Single authoritative source**: vedicscriptures/bhagavad-gita GitHub repository
- **9 English translations** provide multiple scholarly perspectives
- **22+ commentaries** (English, Hindi, Sanskrit) offer deep context
- **701 verses** sequentially cycled with skip ranges for narrative passages

### Interpretation
- **4-expert panel** runs in parallel to lock meaning before any content is generated
- **Consensus requirement**: 3/4 or 4/4 expert agreement to proceed
- **Life area suitability scoring** prevents forced-fit content
- **Locked meaning acts as invariant constraint** for all downstream generation

### Content Generation
- **Multiple emotional entry points** to the same locked meaning (not different teachings)
- **6-12 variants** generated per verse, each traceable to locked meaning
- **42 parallel expert reviews** (7 experts × 6 variants) ensure quality
- **Meaning Guardian veto power** blocks content that drifts from locked meaning

### Quality Control
- **Traceability rules**: every field must derive from locked meaning
- **3 integrity checks**: Krishna voice, Gita-dependency, seeker trust
- **30+ QA checks**: word budgets, language quality, coherence
- **3-pass compression**: preserve meaning while improving clarity

This architecture ensures that Instagram content remains faithful to the Bhagavad Gita's teachings while being accessible and engaging to modern audiences.
