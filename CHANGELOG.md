# Changelog

## 0.1.0 (unreleased)

First working version.

- Video import with validation; streaming frame reader
- Viewer with zoom/pan and Original / Restored / Split comparison
- Timeline scrubbing, playback, frame stepping, In/Out range
- Rectangle, brush and eraser mask tools; undo/redo; mask PNG save/load
- OpenCV Telea and Navier-Stokes engines; optional LaMa AI engine (CPU)
- H.264 export through FFmpeg with AAC, copied or no audio; cancellable, atomic output
- Batch processing
- Settings, logging, keyboard shortcuts, PyInstaller build

### Workspace redesign
- New dark workspace with a #5D5FEF accent: header with menus and primary actions, media and tools
  sidebar, viewer toolbar, processing panel, timeline panel with transport, and a status bar with
  progress
- Design system: colour, spacing, type and radius tokens; reusable components with hover, pressed,
  focus, disabled and loading states
- Responsive layout (compact icon rail below 1320 px) and collapsible panels

### Restoration engine
- `OpenCVInpaintingEngine` / `LaMaInpaintingEngine` behind the common `InpaintingEngine` interface
  (old class names kept as aliases); input validation; radius clamped to 1-50
- Restoration check: plain-language warnings for large or wide areas, textured or moving backgrounds
  and frame-edge contact
- Export: unreadable frames are replaced by the previous frame; output is re-opened and checked
  before it replaces anything; stricter same-file protection for the source video
- LaMa: model file checks (size, TorchScript archive, cached MD5), free-memory check, working size
  capped on low memory, out-of-memory retry at smaller sizes, configurable CPU threads, model
  released when not in use, OpenCV fallback when unavailable or per failing frame
