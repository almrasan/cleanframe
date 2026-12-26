# CleanFrame: project guide for Claude

CleanFrame is a **Windows desktop app** (Python 3.12 + PySide6/Qt, not a website). It restores videos
the user owns or is licensed to edit: they mark an area (an old channel logo, a burned-in timestamp,
sensor dust), and every frame is inpainted with OpenCV or the optional LaMa AI model, then re-encoded
with FFmpeg with the original audio kept. Everything runs locally; nothing is uploaded.

## Responsible use (keep this stance)

- It is a generic inpainting tool. It never detects or targets watermarks automatically.
- Every export asks the user to confirm they own the footage or have permission to change it.
- Do not add features whose purpose is removing other people's ownership or attribution marks
  (auto-detecting stock-photo or broadcaster watermarks, bulk scraping, and so on).
- Never promise perfect results. Inpainting invents pixels; the Restoration check and the docs say so.

## Commands (PowerShell, from `C:\dev\cleanframe`)

```powershell
.\.venv\Scripts\python.exe -m cleanframe              # run the app
.\.venv\Scripts\python.exe -m cleanframe "D:\clip.mp4" # open a file directly
.\.venv\Scripts\python.exe -m pytest                  # all tests (headless Qt, synthetic videos)
.\scripts\test.ps1 [-Quick | -Model | -Watch]          # test runner; JUnit reports in test-results\
.\.venv\Scripts\python.exe -m pip install -r requirements.txt     # runtime + test deps
.\.venv\Scripts\python.exe -m pip install -r requirements-ai.txt  # optional: CPU PyTorch for LaMa
powershell -ExecutionPolicy Bypass -File packaging\build.ps1      # Windows exe (add -WithAI for torch)
```

- In the Bash tool, `python` on PATH is only the Microsoft Store alias. Always use
  `.venv/Scripts/python.exe`.
- The venv already has everything installed, PyTorch 2.16 CPU included. FFmpeg comes from
  `imageio-ffmpeg`.
- The app log is `%LOCALAPPDATA%\CleanFrame\logs\cleanframe.log`. Check it after a launch or a crash.
- Test markers: `slow` (real FFmpeg encodes, torch scripting) and `model` (real `big-lama.pt`; skips when
  the model is missing or less than about 1.1 GB of RAM is free, which is common on this 8 GB PC).
  CI: `.github/workflows/tests.yml` (Windows, with and without CPU torch), active once pushed to GitHub.
- Launch the GUI with `run_in_background`. Exit code 0 with "Exiting with code 0" in the log means the
  user closed the window normally.

## Architecture

```
cleanframe/
  app.py, settings.py (JSON, validated), paths.py, logging_setup.py
  core/        no Qt: ffmpeg_tools, video_reader (streaming, corrupt-frame tolerant),
               validation, mask (undo/redo), analysis (restoration check), sysinfo, timecode
  engines/     InpaintingEngine interface (base.py); OpenCVInpaintingEngine (Telea/NS);
               LaMaInpaintingEngine (TorchScript, CPU); registry (create_engine, fallback)
  processing/  exporter (decode -> inpaint -> FFmpeg pipe, audio mux, output check), batch
  ui/          theme (tokens + QSS), icons, widgets (components), chrome (header, status bar),
               sidebar, viewer (+ toolbar), timeline (+ transport), inspector, dialogs,
               workers (FrameServer, ExportThread, BatchThread, ModelDownloadThread),
               main_window (wiring)
```

Rules that keep it working:

- `core/`, `engines/` and `processing/` must not import Qt.
- Nothing slow runs on the UI thread. Decoding, preview inpainting, analysis, export and model download
  happen in `ui/workers.py`. `engine.availability()` must stay cheap; the slow model checks go in
  `prepare()`.
- Engines take a BGR uint8 frame and a uint8 mask (255 = restore). They never modify their inputs and
  leave pixels outside the mask bit-exact.
- Memory stays flat: one frame at a time. Never buffer a whole video.
- The original file is never written to. Output goes to `.<name>.partial.<ext>`, is re-opened and
  checked (`verify_output`), and only then renamed into place. `same_file()` guards against the output
  pointing at the source.
- Unreadable source frames are replaced by the previous frame, which keeps timing and audio sync.
- Tests use the attribute names in `MainWindow`, `Inspector` and `MediaSidebar`, such as
  `inspector.export_btn`, `in_spin`, `clip_name`, `sidebar.brush` and `a_export`. Keep them stable or
  update the tests.

## UI design system (see docs/DESIGN_SYSTEM.md)

- Dark charcoal workspace with **one accent, #5D5FEF**, used for primary actions, selection, focus and
  the mask overlay. No gradients; the only motion is a spinner while work is running.
- Five regions: header (brand, menus, Import / Export), left sidebar (media, tools, mask), centre
  (viewer toolbar + canvas), right inspector (clip, engine, restoration check, range, output), bottom
  timeline panel and status bar.
- Colours, spacing and type come only from the tokens in `ui/theme.py` (`C`, `S`, `T`). Pick variants
  through object names or properties (`variant="primary"`); no inline hex colours in widgets.
- Build with the components in `ui/widgets.py` (`Button` with `set_loading`, `IconButton`, `ToolTile`,
  `Segmented`, `ChoiceCard`, `Pill`, `Notice`, `Section`, ...). Every control needs hover, pressed,
  focus and disabled states.
- Small text must reach 4.5:1 contrast. `TEXT_FAINT` was raised to `#868993` for this.
- Responsive: below 1320 px the left sidebar becomes an icon rail; below 1180 px the header is
  compacted.

## LaMa (see docs/AI_MODEL.md)

- Model: `big-lama.pt`, the TorchScript export from github.com/Sanster/models (`add_big_lama`),
  MD5 `e3aa4aaa15225a33ec84f9f4bc47e500`. Its calling convention was checked against IOPaint's
  `lama.py`: RGB 0-1 `(1,3,H,W)`, mask `(1,1,H,W)`, padded to a multiple of 8, symmetric.
- LaMa is Apache-2.0 (Samsung Research). The TorchScript file is never bundled or committed; users
  download it in the app, to `%LOCALAPPDATA%\CleanFrame\models`.
- It is memory-aware for 8 GB machines (free-RAM check, working size capped, retry after
  out-of-memory). It falls back to OpenCV when unavailable or when a frame fails, if
  `ai_fallback_to_opencv` is on.
- PyTorch 2.16 deprecated TorchScript and dropped the `torch.jit.load` alias. `_torchscript_load` in
  `lama_engine.py` falls back to `torch.jit._serialization.load`. If a later torch removes that too,
  pin `torch<2.16` in requirements-ai.txt.
- Do not invent model APIs or assume weights exist. Verify against source before changing the call.

## Working with this user

- Ask before installing packages or downloading large files. When they asked, the user approved the
  runtime deps and CPU PyTorch.
- They prefer short replies, and they ask to see results: running the app, or a browser preview.
- Fix test failures at the root cause. Run `pytest` before saying something works.
- The browser preview of the UI is a mock-up only:
  https://claude.ai/artifact/CUXaB1ypo6H8eohJjMtcwM

## Status (2026-12-18)

- Redesign, OpenCV robustness work and LaMa integration are done. All 92 tests pass (plus 2 real-model LaMa tests that need free RAM), and the app has
  been launched and used on a real video. The LaMa model is downloaded and verified on this PC
  (about 0.7 s per frame at working size 384; the PC often has only about 1.5 GB of RAM free).
- Next for the user: restore a real clip with LaMa and check the exported file.
- Not done yet: a real-screen visual pass of the new UI (spacing and clipping at different DPI
  scales), and a packaged-exe smoke test.
