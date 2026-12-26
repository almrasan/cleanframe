# CleanFrame design system

All visual decisions live in `cleanframe/ui/theme.py` (tokens and stylesheet) and
`cleanframe/ui/widgets.py` (components). Widgets never hard-code colours. They choose a variant
through an object name or a dynamic property, and the stylesheet supplies every state.

## Principles

- **The footage is the hero.** The darkest surface (`VIEWER`) sits behind the video. Panels are a
  step lighter, so the image reads true.
- **One accent.** `#5D5FEF` marks primary actions, the current selection, focus and the mask overlay.
  Everything else is neutral.
- **No gradients, no decorative motion.** The only animation is the activity spinner, shown while
  work is actually running.
- **Every control has every state:** normal, hover, pressed, checked, focus, disabled, and loading
  for long actions.

## Tokens

| Colour | Value | Use |
|---|---|---|
| `VIEWER` | `#0B0B0D` | behind the video |
| `BG` | `#111214` | window, viewer toolbar |
| `SURFACE` | `#18191C` | header, sidebars, timeline, status bar |
| `SURFACE_2` / `_3` | `#1F2024` / `#27292E` | inputs and cards / hover |
| `BORDER` / `BORDER_STRONG` | `#26282D` / `#363940` | hairlines / input outlines |
| `TEXT` / `TEXT_MUTED` / `TEXT_FAINT` | `#ECEDF0` / `#A0A3AB` / `#868993` | hierarchy |
| `ACCENT` (+ `_HOVER`, `_PRESSED`, `_SOFT`) | `#5D5FEF` | primary, selected, focus |
| `SUCCESS` / `WARNING` / `DANGER` / `INFO` | `#3CC48E` / `#E9B949` / `#EF5D5D` / `#6FA8FF` | status only |

- **Spacing** (`S`): 2, 4, 8, 12, 16, 24, 32 px.
- **Radii:** 4, 6 and 8 px.
- **Control heights:** 30 px, or 26 px for small controls.
- **Layout:** header 48, status bar 28, sidebar 248 (56 compact), inspector 304.
- **Type** (`T`, px): caption 11, small 12, body 13, title 15, display 18.
- **Fonts:** Segoe UI Variable / Segoe UI for text; Cascadia Mono / Consolas for timecode and numbers.

## Components (`widgets.py`)

| Component | Notes |
|---|---|
| `Button(text, icon, variant, size)` | `primary`, `secondary`, `ghost` or `danger`; `md` or `sm`. `set_loading(True, "Exporting...")` disables it and shows a spinner. Enable/disable calls made while loading are applied when loading ends. |
| `IconButton` | Square icon button. The glyph changes colour on hover and when checked. `variant="transport"` and `variant="play"` are used on the timeline. |
| `ToolTile` | Checkable icon-and-caption tile. Has a compact icon-only mode. |
| `Segmented` | Exclusive options in a pill track (Original / Restored / Split). |
| `ChoiceCard` | Selectable card with icon, title, badge and description (engine picker). |
| `Pill` | Status label; tone `neutral`, `accent`, `success`, `warning` or `danger`. |
| `StatusDot`, `Spinner` | Health indicator; activity indicator that runs only while started. |
| `Section`, `KeyValueGrid`, `Notice` | Panel section with a trailing slot; aligned facts; icon + title + detail message. |
| `LabeledSlider` | Caption, monospace value and slider. |

## Layout regions

| Region | Module | Content |
|---|---|---|
| Header | `chrome.AppHeader` | Logo, menus, document title, panel toggles, Import, Export (primary) |
| Left sidebar | `sidebar.MediaSidebar` | Media (drop zone or thumbnail card, recent files), selection tools, mask settings |
| Centre | `viewer.ViewerToolbar` + `viewer.ViewerCanvas` | Compare mode, tool hint, overlay and zoom; the preview |
| Right sidebar | `inspector.Inspector` | Clip facts, engine cards and settings, restoration check, frame range, output |
| Bottom | `timeline.TimelinePanel` | Timecode, go to frame, transport, In/Out; ruler, range band, playhead |
| Status | `chrome.AppStatusBar` | State or progress, cursor position, engine, FFmpeg health |

**Responsive behaviour:**

- Below 1320 px of window width, the left sidebar collapses to an icon rail.
- Below 1180 px, the header hides the tagline and document title, and the viewer toolbar hides the
  tool hint.
- Both sidebars can be hidden: View menu, header toggles, or Ctrl+Shift+L / Ctrl+Shift+R. Their state
  is remembered.
