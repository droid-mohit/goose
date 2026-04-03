# SpeakEasy Extension — Visual Revamp (Phase 1)

**Date:** 2026-03-17
**Status:** Approved
**Scope:** CSS rewrite, HTML rebrand, minor JS label changes. No functional/logic changes.

## Context

The extension (previously "Sauron") is a Chrome MV3 popup that captures dual-stream audio (mic + tab), sends it to a Python backend for transcription, and displays a live transcript with streaming coaching suggestions. The current design uses a green-on-black terminal aesthetic. This revamp modernizes the visual identity to a warm, muted "speakeasy" theme.

## Design Decisions

### Rebrand: Sauron → SpeakEasy

| File | Change |
|------|--------|
| `manifest.json` | `name` → "SpeakEasy", update `description` |
| `popup.html` | Title → "SpeakEasy", remove eye emoji, wordmark → `speakeasy` |
| `popup.js` | `OTHER` display text → `PROSPECT`, CSS class `other` → `prospect` (both in `handleTranscript`, 4 locations), remove `eyeEl` reference and usage in `setActiveUI()`/`setIdleUI()` |
| `popup.html` | INITIALIZE → START, TERMINATE → STOP |
| `popup.html` | Placeholder → "Ready when you are" |
| `offscreen.html` | Title → "SpeakEasy Offscreen" |
| `background.js` | Action title → "SpeakEasy" |

### Window Dimensions

- **Width:** 480px (was 380)
- **Height:** 300px (was 480)
- Wider, shorter layout — optimized for reading transcript lines and suggestion text horizontally
- **`background.js`** must update `chrome.windows.create()` call: `width: 480, height: 300`

### Color Palette: Muted Earth Tones

| Role | Value | Description |
|------|-------|-------------|
| Background | `linear-gradient(170deg, #1a1410, #1e1814, #1a1510)` | Deep warm brown |
| Primary text | `rgba(245, 235, 220, 0.7)` | Warm cream |
| YOU label | `rgba(205, 175, 130, 0.8)` | Copper/gold |
| PROSPECT label | `rgba(190, 165, 145, 0.6)` | Muted tan |
| Timestamps | `rgba(245, 235, 220, 0.2)` | Faint cream |
| Errors | `rgba(210, 120, 100, 0.7)` | Muted terracotta |
| Borders/accents | `rgba(205, 175, 130, 0.12)` | Faint copper |
| Live indicator | `rgba(205, 175, 130, 0.5)` | Warm amber glow |
| Suggestion text | `rgba(235, 200, 150, 0.8)` | Warm amber |

### Typography

- System font stack (unchanged)
- Header wordmark `.title`: `font-size: 14px` (was 15px), `font-weight: 200` (was 300), `letter-spacing: 5px` (was 3px), remove `text-transform: uppercase` (text is lowercase `speakeasy` in HTML)
- Transcript body: `font-weight: 300`, 12px
- Labels: `font-weight: 400` for slight emphasis
- Status text: 10px, `letter-spacing: 1px`

### Card & Glass Effects

**Transcript area:**
- `background: rgba(15, 12, 9, 0.4)` — subtle inset
- `border: 1px solid rgba(205, 175, 130, 0.06)`
- `border-radius: 10px`
- `padding: 12px 14px`
- Entry dividers: `rgba(205, 175, 130, 0.04)`

**Suggestion toast:**
- `background: rgba(30, 24, 20, 0.92)`
- `backdrop-filter: blur(12px)` — full frosted glass
- `box-shadow: 0 4px 20px rgba(0, 0, 0, 0.3)`
- `border: 1px solid rgba(205, 175, 130, 0.15)`
- `border-radius: 12px`
- `padding: 14px 16px`
- Pinned state: copper border brightens to `0.3` opacity

**Buttons:**
- `border-radius: 10px`, copper-tinted border
- Hover: border brightens, subtle `box-shadow` glow
- STOP: muted terracotta tint (`rgba(210, 120, 100, ...)`)
- Transition: `all 0.2s ease`

**Scrollbar:**
- Thumb: `rgba(205, 175, 130, 0.1)`
- Track: transparent

**Typing dots:**
- Recolored to `rgba(205, 175, 130, 0.25)`

### Animations

- Live status dot: amber pulse (`glow` keyframe, 2s cycle)
- Typing dots: existing `dot` keyframe, recolored
- Toast slide-up: existing transition, unchanged
- Toast fade-out: existing `fadeOut` keyframe, unchanged

## Files Changed

| File | Type of change |
|------|---------------|
| `popup.css` | Full rewrite — new palette, card styling, glass effects, `.other` class → `.prospect` |
| `popup.html` | Rebrand text, remove eye emoji div, wordmark to lowercase `speakeasy`, button labels START/STOP |
| `popup.js` | (1) CSS class `"other"` → `"prospect"` in 4 places, (2) display text `"OTHER"` → `"PROSPECT"` in 2 places, (3) remove `eyeEl` declaration (line 17) and usage in `setActiveUI()`/`setIdleUI()` (lines 224, 232) |
| `manifest.json` | `name` → "SpeakEasy", `description` updated |
| `offscreen.html` | Title → "SpeakEasy Offscreen" |
| `background.js` | Window dimensions `width: 480, height: 300`, action title → "SpeakEasy" |

## What's NOT Changing (Phase 1)

- WebSocket logic, reconnection, error handling
- Audio capture pipeline (mic + tab)
- PCM processor
- BroadcastChannel communication
- Suggestion toast streaming protocol
- `offscreen.js` / `pcm-processor.js` — untouched

## Reference

- Design mockup: `extension/mockup.html`
- Reference screenshot: warm card-based UI with frosted glass and amber tones
