# CleanFrame: Video Watermark Restoration Studio

CleanFrame is a Windows desktop app for restoring **videos you own or are licensed to edit**.
Examples include removing your own outdated channel logo, a burned-in camera timestamp, a sensor dust
spot or a stray on-screen element. Mark the area once. CleanFrame then rebuilds it on every frame,
using OpenCV inpainting or, optionally, the LaMa AI model. It exports a new video with the original
audio kept.

> **Responsible use.** CleanFrame is a generic inpainting tool. It does not detect or target
> watermarks automatically. Every export asks you to confirm that you own the footage or have
> permission to modify it. Do not use it to remove ownership or attribution marks from other
> people's content.

## Features

| Area | What you get |
|---|---|
| Import | Drag-and-drop or Ctrl+O. MP4, MOV, M4V, MKV, AVI, WEBM, WMV, MPG, TS. Files are validated (type, size, decodable frames, resolution limit) with clear error messages. |
| Viewer | Fit, zoom at cursor, pan, 100 % view. Before/after: **Original**, **Restored**, or **Split** with a draggable divider. |
| Timeline | Timecode ruler, click and drag to scrub, frame-by-frame stepping, 1-second jumps, playback, go to frame. |
| Selection | Rectangle, brush and eraser tools. Alt-drag erases. Adjustable brush size. Undo/redo (40 steps, compressed). Clear. Save and load the mask as PNG. "Grow mask" covers soft edges. |
| Range | Restore only frames between In and Out (I / O keys), or the whole video. |
| Engines | **OpenCV Telea** (fast), **OpenCV Navier-Stokes**, both with adjustable radius; **LaMa AI** (optional PyTorch, CPU, downloaded on demand and checksum-verified, memory-aware, falls back to OpenCV). See [docs/AI_MODEL.md](docs/AI_MODEL.md). |
| Restoration check | Before you export, a heuristic check of the selection flags large areas, wide areas for OpenCV, detailed backgrounds, moving backgrounds and frame-edge contact, in plain language. |
| Export | H.264 (CRF quality presets, encoder speed). Audio: re-encode to AAC, copy the original stream, or remove. MP4/MKV/MOV. Progress with fps and ETA. Cancel at any time. |
| Batch | Apply one mask to many clips with the same framing. A failure in one file doesn't stop the rest. Per-file status. |
| Robustness | Decoding, preview inpainting, analysis and encoding run on background threads. Frames are streamed one at a time (memory stays flat for any video length). Unreadable frames are replaced by the previous frame, so timing and audio sync are kept. Output goes to a temporary file, is re-opened and checked (resolution, frame count, audio), and only then moved into place. The source file is never written to. FFmpeg errors are shown with FFmpeg's own output. Everything is logged to a rotating log file. |
| Interface | Dark workspace with a header, a media and tools sidebar, the preview, a processing panel, the timeline and a status bar. Collapsible, responsive panels. See [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md). |

## Quick start

```powershell
cd C:\dev\cleanframe
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m cleanframe
```

1. **Import** a video (Ctrl+O or drop it on the viewer).
2. Pick **Rectangle (R)** or **Brush (B)** and mark the area to restore.
3. Press **3** for the split view and check the result. Drag the divider to compare.
4. Optionally set **In/Out** (I / O) to limit the frames that are restored.
5. **Export** (Ctrl+E), tick the ownership confirmation and choose the quality.

See [INSTALL.md](INSTALL.md) for the full installation guide, the optional AI engine and troubleshooting.
Press **F1** in the app for every keyboard shortcut.

## What to expect

Inpainting **invents** the hidden pixels from their surroundings. It cannot recover what was really
behind an overlay, so CleanFrame never promises a perfect result. The **Restoration check** in the
right panel tells you which of these apply:

| Situation | What happens | What helps |
|---|---|---|
| Small or thin overlay on a smooth, static background | Usually very clean | Any engine |
| Wide area (more than about 25 px across) | OpenCV smears colours inward | LaMa AI, or a tighter mask |
| Fine texture or edges around the mask (foliage, text, patterns) | Plausible but soft or repetitive fill | LaMa AI; check Split view at 100 % |
| Background moving behind the mask | Each frame is filled on its own, so moving objects are not reconstructed and the area can flicker | Limit the frame range; accept some flicker |
| Mask covering a large part of the frame | Real detail is lost | Select only the overlay |
| Overlay that moves | A static mask does not follow it | Several passes with different masks and ranges |

## Architecture

```
cleanframe/
├── app.py                 entry point: logging, theme, crash handler
├── settings.py            persistent JSON settings (validated on load)
├── paths.py, logging_setup.py
├── core/                  no Qt dependencies
│   ├── ffmpeg_tools.py    FFmpeg discovery and stream probing
│   ├── video_reader.py    streaming and random-access frame decoding (OpenCV)
│   ├── validation.py      import validation -> VideoInfo
│   ├── mask.py            editable mask, undo/redo, PNG I/O
│   ├── analysis.py        restoration check (coverage, width, texture, motion)
│   ├── sysinfo.py         free memory / CPU threads (no extra dependencies)
│   └── timecode.py
├── engines/               inpainting back ends behind one interface
│   ├── base.py            InpaintingEngine interface, ROI helpers, input checks
│   ├── opencv_engine.py   OpenCVInpaintingEngine: Telea / Navier-Stokes, ROI-cropped
│   ├── lama_engine.py     LaMaInpaintingEngine: TorchScript on CPU, model checks, OOM retry
│   └── registry.py        engine list, create_engine, OpenCV fallback
├── processing/            no Qt dependencies
│   ├── exporter.py        decode -> inpaint -> FFmpeg, audio mux, corrupt frames, output check
│   └── batch.py
└── ui/                    PySide6
    ├── theme.py           design tokens (colour, spacing, type) + stylesheet
    ├── icons.py           inline SVG icon set and logo
    ├── widgets.py         Button, IconButton, ToolTile, Segmented, ChoiceCard, Pill, Notice...
    ├── chrome.py          header (brand, menus, actions) and status bar
    ├── sidebar.py         media, selection tools, mask settings
    ├── viewer.py          canvas (zoom/pan, tools, overlay, split compare) + toolbar
    ├── timeline.py        transport row, ruler, playhead, range band, scrubbing
    ├── inspector.py       clip, engine, restoration check, range, output
    ├── dialogs.py         export, progress, batch, settings, shortcuts
    ├── workers.py         FrameServer (+ analysis), ExportThread, BatchThread, ModelDownloadThread
    └── main_window.py     wiring
```

The core and processing packages don't import Qt. They can be used from scripts:

```python
from cleanframe.engines import create_engine
from cleanframe.processing.exporter import ExportJob, VideoExporter
import cv2

mask = cv2.imread("mask.png", cv2.IMREAD_GRAYSCALE)
VideoExporter(create_engine("opencv_telea")).export(ExportJob("in.mp4", "out.mp4", mask))
```

## Performance notes (8 GB RAM, integrated graphics)

- Only the current frame is in memory during preview and export. Undo history is PNG-compressed.
- OpenCV inpainting works on a padded crop around the mask, not the full frame. A small logo on
  1080p footage is restored in a few milliseconds per frame. Encoding is usually the bottleneck.
- LaMa processes only a context window around the mask, scaled to at most 512 px (configurable).
  On a 4-core laptop CPU, expect roughly 0.5–3 s per frame. Use a frame range for long clips.

## Known limitations

- Preview playback has no audio, and it plays as fast as frames can be decoded (and restored, if a
  restored view is active). Exported files always contain the audio.
- One static mask per video. It isn't tracked over moving objects. Use the frame range for overlays
  that appear only part of the time, or export several passes.
- Variable-frame-rate sources are exported at their average frame rate.
- Videos whose resolution changes mid-stream are rejected during export.
- OpenCV inpainting suits small or thin overlays on smooth or simple backgrounds. Large areas over
  detailed texture look smeared. Use LaMa for those.
- The packaged executable bundles only the OpenCV engines unless it is built with `-WithAI`. The LaMa
  weights are never bundled. Users download them on first use (see [docs/AI_MODEL.md](docs/AI_MODEL.md)).

## Development

```powershell
pip install -r requirements.txt
python -m pytest                     # unit, integration and headless UI tests
powershell -File packaging\build.ps1 # Windows executable (see docs/RELEASING.md)
```

## License and credits

CleanFrame source: MIT (see LICENSE). Uses PySide6 (LGPLv3), OpenCV (Apache-2.0), FFmpeg via
imageio-ffmpeg (LGPL/GPL build, see the imageio-ffmpeg licence), and optionally LaMa by
Suvorov et al. (Apache-2.0) with the TorchScript export published by the lama-cleaner/IOPaint project.
