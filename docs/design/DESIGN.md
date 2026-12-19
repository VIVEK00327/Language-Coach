# Language Coach — Design System Specification

This specification documents the original **Liquid Glass & Cinematic Aurora** design system implemented in `app/static/css/style.css` and driven by `app/static/js/background.js`, `reveal.js`, and `theme.js`.

---

## 1. Visual Philosophy & Typography

- **Aesthetic:** Deep near-black cinematic atmosphere in dark mode (`#06050c`), soft airy pastel aurora in light mode (`#f5f3fc`), layered translucent liquid glass surfaces, and subtle voice-reactive aurora waves.
- **Zero External Fonts / CDNs:** All fonts, icons (inline SVG), styles, and canvas effects execute 100% offline.
- **Typography Tokens:**
  - `--font-sans`: `-apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, "Nirmala UI", "Noto Sans Devanagari", "Helvetica Neue", Arial, sans-serif` (ensures crisp Latin + Hindi/Sanskrit Devanagari rendering).
  - `--font-serif`: `"Iowan Old Style", "Palatino Linotype", Palatino, Georgia, serif` (italic serif `.serif-accent` used for emphasised hero and heading words).
  - `--font-mono`: `ui-monospace, "Cascadia Code", "SFMono-Regular", Menlo, Consolas, monospace` (IPA phoneme chips).
  - **Type Scale Tokens:** `--text-base: 16px`, `--text-sm: 14px`, `--text-label: 12.5px`, `--text-section: 1.15rem`, `--text-target: clamp(2.25rem, 7vh, 4.5rem)`, `--text-score: clamp(2rem, 6vh, 3.5rem)`.
  - **Layout Shell Tokens:** `--container-max: 1680px`, `--page-pad-x: clamp(12px, 2vw, 32px)`, `--nav-height: 60px` (sticky top navbar on every page).

---

## 2. Color Palette & Theme Tokens

Defined cleanly as CSS variables on `:root` (Light) and `[data-theme="dark"]` (Dark):

| CSS Variable | Light Theme (`:root`) | Dark Theme (`[data-theme="dark"]`) | Purpose |
|---|---|---|---|
| `--bg-body` | `#f5f3fc` | `#06050c` | Base canvas background |
| `--accent-violet` | `#7c3aed` | `#7c3aed` | Primary violet glow |
| `--accent-pink` | `#ec4899` | `#ec4899` | Secondary pink aurora ribbon |
| `--accent-cyan` | `#06b6d4` | `#06b6d4` | Cyan acoustic highlight |
| `--glass-bg` | `rgba(255, 255, 255, 0.68)` | `rgba(17, 14, 30, 0.56)` | Liquid glass fill |
| `--glass-border` | `rgba(124, 58, 237, 0.14)` | `rgba(255, 255, 255, 0.10)` | Outer frosted edge |
| `--glass-highlight` | `rgba(255, 255, 255, 0.92)` | `rgba(255, 255, 255, 0.14)` | 1px inner top highlight |
| `--nav-bg` | `rgba(248, 247, 254, 0.55)` | `rgba(8, 6, 16, 0.42)` | Sticky navbar before scroll |
| `--nav-bg-scrolled` | `rgba(248, 247, 254, 0.88)` | `rgba(8, 6, 16, 0.84)` | Sticky navbar after scroll |
| `--text-primary` | `#141124` | `#f6f4ff` | AA high-contrast primary text |
| `--text-secondary` | `#3b3556` | `#d1cbe8` | Body copy & subheadings |
| `--text-muted` | `#5d567d` | `#9c94be` | Metadata & labels |

Pre-paint inline script in `base.html` reads `localStorage.getItem('lc-theme')` (defaulting to dark or OS preference) before first paint to prevent theme flashing.

---

## 3. Motion, Canvas & Performance Engineering

- **Shared Signature Easing:** `--ease: cubic-bezier(.22, 1, .36, 1)`.
- **Composited Properties Only:** Reveals and interactive lifts animate `transform` and `opacity` (plus initial headline blur fade), avoiding layout-thrashing properties.
- **Headline Stagger (`reveal.js`):** `[data-reveal-words]` headlines reveal word-by-word with a `60 ms` stagger while preserving full `aria-label` text for screen readers.
- **Scroll Choreography:** `IntersectionObserver` fades up `[data-reveal]` blocks; top `#scroll-progress` scales smoothly with `scaleX(...)`.
- **Aurora + Sound-Wave Canvas (`background.js`):**
  - Renders layered moving radial aurora blobs and 3 flowing sine ribbons (`backdrop` video layer supported optionally via `static/video/hero.mp4`).
  - **Voice-Reactive API:** `window.LanguageCoachBg.setEnergy(level)` boosts ribbon amplitude and aurora glow dynamically when using either the Home *"Try voice wave"* orb or the Practice Studio microphone.
  - **Laptop & Mobile Efficiency:** Caps `devicePixelRatio` at `1.5`, lowers blob/ribbon complexity below `768px`, and pauses `requestAnimationFrame` whenever `document.hidden` or scrolled off-screen.
- **Reduced Motion:** `@media (prefers-reduced-motion: reduce)` immediately shows all reveal elements statically and renders a non-animated static frame.

---

## 4. Key Components

- **Liquid Glass Cards (`.glass-card`):** `backdrop-filter: blur(20px) saturate(165%)`, inner 1px highlight (`inset 0 1px 0 var(--glass-highlight)`), soft layered shadows.
- **Pill Buttons with Shine Sweep (`.btn`):** Translucent or gradient pill shapes featuring a diagonal CSS `::after` light sweep (`transform: translateX`) and subtle hover lift.
- **Practice Mic Orb & Radial Ring (`practice.html` / `waveform.js`):** One-screen `100dvh` 3-column desktop cockpit (`280px minmax(0, 1fr) 380px`): left word-list rail with level tabs and arrow-key navigation, centre stage with glowing radial mic orb, timer ring, and fixed primary action button (`Record` -> `Stop` -> `Checking...` -> `Try again` + `Next word`), and right result rail with count-up score ring, decisive green/red sound chips, and last 5 attempts. On `< 1024px`, collapses to a single-column stage with a sticky bottom action bar, slide-up result bottom sheet, and word/mic drawers. Keyboard shortcuts: `Space` (record/stop), `R` (try again), `N` (next), `P` (previous), `L` (listen), `T` (theme).
- **Progress Split Layout (`progress.html`):** Full-width fluid shell with 3 stat cards in one row and a side-by-side split (`5fr` SVG trend chart + `7fr` scrollable history table).
- **Phonetic Sound Chips (`.phone-chip`):** `.chip-correct` (green) and `.chip-wrong` (red substitution `/expected/ -> /spoken/`).
