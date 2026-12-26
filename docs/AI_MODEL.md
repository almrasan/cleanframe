# LaMa AI engine

CleanFrame can use **LaMa** (*Resolution-robust Large Mask Inpainting with Fourier Convolutions*,
Suvorov et al., WACV 2022) as an optional restoration engine. It is never required. Without it,
the OpenCV engines work as before.

## Which model and why

| | |
|---|---|
| Model | `big-lama`: the official LaMa checkpoint trained on Places2 |
| File used | `big-lama.pt`, a **TorchScript** export of that checkpoint |
| Source | <https://github.com/Sanster/models/releases/tag/add_big_lama> (published by the lama-cleaner / IOPaint project) |
| Size / MD5 | about 200 MB / `e3aa4aaa15225a33ec84f9f4bc47e500` |
| Runtime | PyTorch on the CPU (`torch.jit.load`); no CUDA, no extra Python packages |

Why this export:

- **It is a single TorchScript file.** LaMa's original repository needs its full training code,
  Hydra configs and a `.ckpt` checkpoint to run. The TorchScript export runs on plain PyTorch.
- **The interface is known.** The calling convention below is the one IOPaint uses in
  `iopaint/model/lama.py` and `iopaint/helper.py`, and CleanFrame follows it exactly. CleanFrame's
  download URL and MD5 are the same constants IOPaint uses.
- **It works well on a CPU.** CleanFrame runs it only on a context window around the selection.

### Calling convention (verified against IOPaint)

| | |
|---|---|
| Image | float32 tensor `(1, 3, H, W)`, **RGB**, values 0-1 |
| Mask | tensor `(1, 1, H, W)`, 1 = fill, 0 = keep (binarised with `> 0`) |
| Padding | H and W are padded up to a multiple of 8 with `np.pad(..., mode="symmetric")`, bottom and right |
| Call | `output = model(image, mask)` |
| Output | `(1, 3, H, W)`, RGB, values 0-1; CleanFrame crops the padding, converts to BGR and pastes back only the masked pixels |

## Licensing

- **LaMa** code and models: Apache License 2.0, © 2021 Samsung Research
  (<https://github.com/advimman/lama/blob/main/LICENSE>).
- **The TorchScript file** is a conversion hosted by a third party (Sanster/models). That release
  carries no licence statement of its own, so CleanFrame treats it as a derivative of the Apache-2.0
  weights and **does not redistribute it**:
  - It is never bundled in the source tree, the zip release or the `-WithAI` build.
  - Users download it themselves from the original location (in-app button), or point CleanFrame at a
    copy they already have.
- **PyTorch**: BSD-3-Clause. A `-WithAI` build bundles PyTorch's CPU libraries, so include its licence
  notices when you distribute such a build.

If you redistribute CleanFrame with AI support, keep the Apache-2.0 notice and attribution for LaMa
(see the About dialog and README) and let users fetch the weights themselves.

## Setup

1. Install the CPU build of PyTorch into CleanFrame's virtual environment:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements-ai.txt   # uses https://download.pytorch.org/whl/cpu, about 200 MB
   ```

2. Start CleanFrame and choose **LaMa AI** under *Restoration engine*.
3. Click **Download model**. The file is saved to `%LOCALAPPDATA%\CleanFrame\models\big-lama.pt`:
   - The download goes to `big-lama.pt.part`. It is checked for the expected length and MD5, and
     only then renamed.
   - A failed or cancelled download leaves nothing behind.

### Offline or manual install

Download `big-lama.pt` from the release page above on another machine. Check it with
`Get-FileHash big-lama.pt -Algorithm MD5`, which must print `E3AA4AAA15225A33EC84F9F4BC47E500`. Then
either copy it to `%LOCALAPPDATA%\CleanFrame\models\` or choose it with **Use file...** in the panel
(or *Settings → LaMa model*).

## How model files are checked

| When | Check |
|---|---|
| Every engine status refresh (UI thread, instant) | File exists; larger than 1 MB; is a zip archive (TorchScript format). A LaMa `.ckpt` training checkpoint is rejected with an explanation. |
| First use (worker thread) | MD5 of the whole file. The result is cached in `big-lama.pt.verified.json`, keyed by size and modification time, so later starts skip the re-hash. |
| Loading | `torch.jit.load(..., map_location="cpu")`. Any failure is reported as "could not load as a TorchScript model". |

A file whose MD5 differs from the official one is reported as a **custom model**. It is still used if
it loads, and the log records the mismatch.

## Memory on 8 GB systems

- Only a **context window** around the selection is processed: the selection plus a margin as large as
  the selection itself. It is scaled so its longest side is at most the **working size** (default
  512 px; set it in the panel or in Settings).
- Before loading, CleanFrame checks free RAM. With less than about **1.2 GB** free, the engine refuses
  to load and says why.
- With less than about **2.5 GB** free, the working size is capped at **384 px**.
- If inference runs out of memory, the frame is retried at 75 % of the size, down to 256 px.
- The model is loaded once and shared between the preview and exports. It is released when you switch
  back to an OpenCV engine.
- PyTorch uses all CPU cores but one by default, so the interface stays responsive. Change this with
  *Settings → LaMa CPU threads*.

Rough speed on a 4-core laptop CPU: 0.5-3 s per frame, depending on the working size. For long clips,
restrict the **frame range**.

## Fallback to OpenCV

With *Settings → AI fallback* on (the default):

- If LaMa is **unavailable** (PyTorch missing, no model, not enough memory), the reason is shown in the
  panel and in the status bar. Export offers to continue with OpenCV Telea.
- If LaMa **fails on individual frames** during an export, those frames are restored with OpenCV
  instead of aborting the export. The result dialog lists how many.

Inference never runs on the UI thread: the preview uses the frame-server thread, and exports use
their own worker thread.

## Troubleshooting

| Message | Fix |
|---|---|
| PyTorch is not installed | `pip install -r requirements-ai.txt` in the same virtual environment |
| LaMa model not downloaded | Click **Download model**, or **Use file...** |
| ... is not a TorchScript archive | You selected a `.ckpt` checkpoint or another format. Use `big-lama.pt`. |
| ... the download is incomplete or wrong | Delete the file and download again |
| Only N GB of memory is free | Close other applications, lower the working size, or use OpenCV |
| Custom model: checksum differs | Expected if you use another LaMa export. Re-download if you meant to use the official file. |
