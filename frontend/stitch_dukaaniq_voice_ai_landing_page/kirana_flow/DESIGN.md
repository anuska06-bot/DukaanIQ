---
name: Kirana Flow
colors:
  surface: '#faf8ff'
  surface-dim: '#d2d9f4'
  surface-bright: '#faf8ff'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#f2f3ff'
  surface-container: '#eaedff'
  surface-container-high: '#e2e7ff'
  surface-container-highest: '#dae2fd'
  on-surface: '#131b2e'
  on-surface-variant: '#434654'
  inverse-surface: '#283044'
  inverse-on-surface: '#eef0ff'
  outline: '#747685'
  outline-variant: '#c4c5d6'
  surface-tint: '#2854cc'
  primary: '#214fc7'
  on-primary: '#ffffff'
  primary-container: '#4169e1'
  on-primary-container: '#f8f7ff'
  inverse-primary: '#b6c4ff'
  secondary: '#a43c12'
  on-secondary: '#ffffff'
  secondary-container: '#fe7e4f'
  on-secondary-container: '#6b1f00'
  tertiary: '#735c00'
  on-tertiary: '#ffffff'
  tertiary-container: '#cea700'
  on-tertiary-container: '#4e3e00'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#dce1ff'
  primary-fixed-dim: '#b6c4ff'
  on-primary-fixed: '#00164e'
  on-primary-fixed-variant: '#003baf'
  secondary-fixed: '#ffdbcf'
  secondary-fixed-dim: '#ffb59c'
  on-secondary-fixed: '#380c00'
  on-secondary-fixed-variant: '#822800'
  tertiary-fixed: '#ffe083'
  tertiary-fixed-dim: '#eec200'
  on-tertiary-fixed: '#231b00'
  on-tertiary-fixed-variant: '#574500'
  background: '#faf8ff'
  on-background: '#131b2e'
  surface-variant: '#dae2fd'
typography:
  display-lg:
    fontFamily: Plus Jakarta Sans
    fontSize: 40px
    fontWeight: '800'
    lineHeight: 48px
    letterSpacing: -0.02em
  headline-lg:
    fontFamily: Plus Jakarta Sans
    fontSize: 32px
    fontWeight: '700'
    lineHeight: 40px
    letterSpacing: -0.01em
  headline-lg-mobile:
    fontFamily: Plus Jakarta Sans
    fontSize: 26px
    fontWeight: '700'
    lineHeight: 34px
    letterSpacing: -0.01em
  headline-md:
    fontFamily: Plus Jakarta Sans
    fontSize: 24px
    fontWeight: '600'
    lineHeight: 32px
  headline-sm:
    fontFamily: Plus Jakarta Sans
    fontSize: 20px
    fontWeight: '600'
    lineHeight: 28px
  title-lg:
    fontFamily: Plus Jakarta Sans
    fontSize: 18px
    fontWeight: '600'
    lineHeight: 26px
  body-lg:
    fontFamily: Plus Jakarta Sans
    fontSize: 16px
    fontWeight: '500'
    lineHeight: 24px
  body-md:
    fontFamily: Plus Jakarta Sans
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
  label-lg:
    fontFamily: Plus Jakarta Sans
    fontSize: 14px
    fontWeight: '700'
    lineHeight: 20px
    letterSpacing: 0.02em
  label-md:
    fontFamily: Plus Jakarta Sans
    fontSize: 12px
    fontWeight: '600'
    lineHeight: 16px
    letterSpacing: 0.02em
  label-sm:
    fontFamily: Plus Jakarta Sans
    fontSize: 11px
    fontWeight: '500'
    lineHeight: 14px
    letterSpacing: 0.03em
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  gutter: 1rem
  gutter-desktop: 1.5rem
  margin: 1rem
  margin-desktop: 2rem
  space-xs: 0.25rem
  space-sm: 0.5rem
  space-md: 1rem
  space-lg: 1.5rem
  space-xl: 2rem
---

## Brand & Style

This design system is tailored for Indian neighborhood retail merchants (kirana, provision, and general FMCG store operators). The operating environment is high-stress, noisy, and fast-paced, often involving rapid transactions, one-handed device operation, varied lighting conditions, and frequent language switching.

The UI blends **Modern Functional Minimalism** with **Tactile/High-Contrast Utility**. The aesthetic prioritizes immediate legibility, high visual clarity, and reassuring stability over decorative trends. Micro-interactions and voice states provide unmistakable audio-visual confirmation, giving shopkeepers effortless confidence during billing, stock taking, and ledger reconciliation.

### Key Brand Characteristics
- **Pragmatic & Reassuring:** Every interaction reduces cognitive load; actions are explicit and confirmation-heavy.
- **Vibrant Yet Structured:** Uses authoritative royal blue paired with energetic, localized warm accents (coral and marigold yellow) to balance enterprise precision with approachable warmth.
- **Voice-Forward:** The interface explicitly communicates listening, processing, and confirmed states through dedicated acoustic-inspired waveforms and pulsing halos.
- **Bilingual Equilibrium:** English and Devanagari scripts are rendered with balanced optical weights to prevent either language from feeling secondary.

## Colors

The palette is engineered for maximum outdoor daylight readability and harsh retail strip lighting, adhering strictly to WCAG AAA contrast ratios for vital figures and WCAG AA across all secondary content.

### Palette Architecture
- **Primary (`#4169E1` - Royal Blue):** Anchors primary calls-to-action, active voice session rings, and navigational anchors. Represents institutional trust and digital precision. Hover/pressed state shifts to Deep Royal (`#2B4EC4`).
- **Secondary (`#FF7F50` - Coral Accent):** Directs attention to high-priority promotional triggers, urgent quick-actions, and stock reorder prompts.
- **Tertiary (`#FACC15` - Warm Yellow / Marigold):** Emphasizes pending states, non-critical warnings, loyalty markers, and auditory transcription cues.
- **Success (`#16A34A` / `#22C55E` - Retail Green):** Reserved exclusively for positive fiscal transactions (Udhar clear, UPI received, profit delta, inventory added).
- **Destructive / Error (`#EF4444` / Amber Alert `#F59E0B`):** Flags critical credit limits exceeded, low stock alerts, and offline network state warnings.
- **Surfaces & Neutrals:** Crisp pure white canvas (`#FFFFFF`) layered with soft slate grey backgrounds (`#F8FAFC`) and refined slate structural boundaries (`#E2E8F0`). Text tokens leverage slate-900 (`#0F172A`) for primary hierarchy and slate-600 (`#475569`) for metadata.

## Typography

Typography prioritizes bilingual scan-speed and numerical legibility. Plus Jakarta Sans handles Latin scripts and tabular currency units, while Devanagari script is set to render via Noto Sans Devanagari as the primary fallback, matching optical x-height and stroke weight.

### Typography Guidelines
- **Dual-Script Stacking:** When pairing bilingual strings (e.g., "Add Item / सामान जोड़ें"), set the primary operational language at standard body or label scale (`14px / 600 weight`), followed by the counterpart in a slightly desaturated slate tint at identical or -1px scale to preserve balance.
- **Tabular Numerals (`font-variant-numeric: tabular-nums`):** Mandatory for all ledger balances, invoice items, and price points to prevent visual jitter during live updates.
- **Currency Legibility:** The Indian Rupee symbol (`₹`) is rendered alongside figures with an explicit `font-weight: 700` to prevent confusion with numeric glyphs.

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

## Shapes

The system uses balanced, modern curves that soften interface density while maintaining structured alignment.

### Geometry Rules
- **Base Components (Inputs, Cards, Buttons, List Items):** `0.5rem` (8px) radius. Provides clear visual separation without wasting usable screen real estate.
- **Containers & Bottom Sheets (`rounded-lg`):** `1rem` (16px) radius for top corners of voice drawer dialogs, invoice summaries, and scanner cards.
- **Voice Mic & Status Badges:** Pill-shaped (`rounded-full` / 9999px) for pill buttons, bilingual category filters, transaction badges, and the voice trigger CTA to signal an interactive, tactile affordance.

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