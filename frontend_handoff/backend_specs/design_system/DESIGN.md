## Brand & Style

This design system is tailored for Indian neighborhood retail merchants (kirana, provision, and general FMCG store operators). The operating environment is high-stress, noisy, and fast-paced, often involving rapid transactions, one-handed device operation, varied lighting conditions, and frequent language switching.

The UI blends **Modern Functional Minimalism** with **Tactile/High-Contrast Utility**. The aesthetic prioritizes immediate legibility, high visual clarity, and reassuring stability over decorative trends. Micro-interactions and voice states provide unmistakable audio-visual confirmation, giving shopkeepers effortless confidence during billing, stock taking, and ledger reconciliation.

### Key Brand Characteristics
- **Pragmatic & Reassuring:** Every interaction reduces cognitive load; actions are explicit and confirmation-heavy.
- **Vibrant Yet Structured:** Uses authoritative royal blue paired with energetic, localized warm accents (coral and marigold yellow) to balance enterprise precision with approachable warmth.
- **Voice-Forward:** The interface explicitly communicates listening, processing, and confirmed states through dedicated acoustic-inspired waveforms and pulsing halos.
- **Bilingual Equilibrium:** English and Devanagari scripts are rendered with balanced optical weights to prevent either language from feeling secondary.

## Layout & Spacing

The layout philosophy uses a **fluid column grid with explicit touch clearance anchors**. Because devices vary from sub-₹10,000 Android phones to mounted POS tablets, layouts adapt based on ergonomic reach zones.

### Grid & Breakpoints
- **Compact (Mobile: &lt; 600px):** 4-column fluid layout with `1rem` margins and `1rem` gutters. Primary action controls and the Voice Mic Bar are docked to the bottom thumb zone.
- **Medium (Tablet / POS: 600px - 1024px):** 8-column layout with `1.5rem` margins and `1rem` gutters. Enables split-view for billing (cart on right 4 columns, quick inventory pad on left 4 columns).
- **Expanded (Desktop / Admin: &gt; 1024px):** 12-column layout capped at a max-width container of `1280px` with `2rem` outer margins.

### Spacing Rules
- Component internal paddings strictly follow the 8pt scale (`0.5rem`, `1rem`, `1.5rem`).
- Spacing around interactive targets must guarantee a minimum footprint of **48×48px** to eliminate mis-taps during hurried retail checkout sessions.

## Elevation & Depth

To remain performant on budget hardware and instantly comprehensible under outdoor glare, the design system avoids heavy blurred drop shadows and blurred backdrops. Depth is established through **tonal surface layering, crisp 1px borders, and shallow ambient offsets**.

### Elevation Scale
- **Level 0 (Base Canvas):** `#F8FAFC` flat surface.
- **Level 1 (Cards, Tiles, Lists):** `#FFFFFF` with a crisp `1px solid #E2E8F0` border. No shadow required in rest state.
- **Level 2 (Hover / Active Cards / Persistent Mic Dock):** `#FFFFFF` background, `1px solid #CBD5E1` border, paired with an ambient shadow: `0 4px 12px -2px rgba(15, 23, 42, 0.08)`.
- **Level 3 (Voice Action Sheets, Bottom Modals, Dropdowns):** `#FFFFFF` background, `1px solid #CBD5E1`, with a high-elevation shadow: `0 12px 28px -4px rgba(15, 23, 42, 0.16)`.
- **Active Listening Wave State:** A dynamic glowing halo utilizing primary Royal Blue at 15% opacity (`0 0 0 8px rgba(65, 105, 225, 0.15)`), pulsating outward to visually signal live audio ingestion without obscuring text.

## Components

### Buttons
- **Touch Target:** Mandatory minimum height and width of `48px`.
- **Primary CTA:** Solid Royal Blue (`#4169E1`), white label, `rounded-md` (8px), active scale transition `0.98`. Focus ring: `2px #4169E1` offset by `2px`.
- **Voice Mic Trigger:** Floating or docked pill button. Features a high-contrast microphone icon, bilingual cue ("Tap to Speak / बोलें"), and an oscillating waveform border when active.
- **Secondary / Ghost:** White background, `1px solid #E2E8F0`, slate-900 text. Hover switches border to `#CBD5E1` and background to `#F8FAFC`.

### Chips & Category Filters
- Height `40px` for rapid thumb selection.
- Unselected: Surface `#FFFFFF`, border `1px solid #E2E8F0`, text slate-600.
- Selected: Surface `#4169E1`, text `#FFFFFF`, border `#4169E1`, displaying item counts in bold.

### Form Inputs
- Height `48px` to ensure effortless field selection.
- Resting border `1.5px solid #CBD5E1`, pure white background.
- Active/Focused: Border changes to `#4169E1` with an outer ring of `3px rgba(65, 105, 225, 0.12)`.
- Integrated Voice-Fill Icon: Right-aligned microphone icon allowing localized voice input per individual field.

### Checkboxes & Radio Controls
- Minimum dimensions `24×24px` centered within a `48×48px` tap container.
- Selected state uses primary Royal Blue with a clean white stroke checkmark.

### Cards & Feed Items
- Background `#FFFFFF`, border `1px solid #E2E8F0`, padding `1rem`.
- Divided internally by subtle `#F1F5F9` hairpins rather than nested boxes to maintain a clean visual hierarchy.

### Status Badges & Pills
- Compact height `24px` to `28px`, padding `0.25rem 0.75rem`, `rounded-full`.
- **Paid / In Stock:** Light green `#DCFCE7`, text `#16A34A`, dot `#22C55E`.
- **Credit (Udhar) / Due:** Light amber `#FEF3C7`, text `#B45309`, dot `#F59E0B`.
- **Critical / Out of Stock:** Light red `#FEE2E2`, text `#B91C1C`, dot `#EF4444`.

### Voice Transcription Bar
- Docked directly above mobile bottom navigation.
- Shows live transcription text in dual scripts (e.g., *"2 packet atta add karo"* $\rightarrow$ *"Atta 1kg x 2"*).
- Visualizer bars animate in Coral (`#FF7F50`) and Warm Yellow (`#FACC15`) to indicate mic sensitivity and confidence.