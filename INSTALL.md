# Installing CleanFrame

## Option A: Download the Windows build

1. Download `CleanFrame-<version>-win64.zip` from the GitHub Releases page.
2. Optionally check the download: `Get-FileHash CleanFrame-<version>-win64.zip` should match the `.sha256` file.
3. Extract the zip anywhere (for example `C:\Apps\CleanFrame`) and run `CleanFrame.exe`.

FFmpeg is already included. No Python is needed. The release build contains the OpenCV engines.
To get LaMa AI, use Option B, or build with `-WithAI` (see below).

> Windows SmartScreen may warn about an unsigned app. Choose **More info → Run anyway** only if you
> downloaded the zip from the official release page and the checksum matches.

## Option B: Run from source

Requirements: Windows 10/11 (64-bit), Python 3.12, about 1 GB of disk space (3 GB with AI).

```powershell
# 1. Get the code into a folder that OneDrive does NOT sync (e.g. C:\dev)
git clone <repository-url> C:\dev\cleanframe
cd C:\dev\cleanframe

# 2. Create a virtual environment
py -3.12 -m venv .venv            # or: python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install dependencies (FFmpeg comes with the imageio-ffmpeg package)
python -m pip install --upgrade pip
pip install -r requirements.txt

# 4. Run
python -m cleanframe
python -m cleanframe "D:\Videos\clip.mp4"   # open a file directly
```

### Optional: LaMa AI inpainting

```powershell
pip install -r requirements-ai.txt     # CPU build of PyTorch, about 200 MB download
```

Start CleanFrame, select **LaMa AI** in *Restoration engine* and click **Download model**
(about 200 MB, checked against an MD5 checksum). If you already have `big-lama.pt`, use **Choose file...**.
Models are stored in `%LOCALAPPDATA%\CleanFrame\models`. See [docs/AI_MODEL.md](docs/AI_MODEL.md) for the
model's origin, licence, manual or offline installation, and memory settings for 8 GB systems.

### Using your own FFmpeg

CleanFrame looks for FFmpeg in this order:

1. The path in **Settings**
2. The `CLEANFRAME_FFMPEG` environment variable
3. `ffmpeg.exe` next to `CleanFrame.exe`
4. `ffmpeg` on `PATH`
5. The binary bundled with `imageio-ffmpeg`

## Running the tests

```powershell
python -m pytest
```

The tests create small synthetic videos, so no sample media is needed. Qt runs headless
(`QT_QPA_PLATFORM=offscreen`).

## Building the executable

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1            # OpenCV engines only
powershell -ExecutionPolicy Bypass -File packaging\build.ps1 -WithAI    # bundle PyTorch (large)
```

The output goes to `dist\CleanFrame\CleanFrame.exe`, plus `dist\CleanFrame-<version>-win64.zip` and its `.sha256`.

## Where files are stored

| What | Location |
|---|---|
| Settings | `%APPDATA%\CleanFrame\settings.json` |
| Logs | `%LOCALAPPDATA%\CleanFrame\logs\cleanframe.log` (Help → Open Log Folder) |
| AI models | `%LOCALAPPDATA%\CleanFrame\models` |

Set `CLEANFRAME_HOME` to keep all of these in one custom folder (portable use).

## Troubleshooting

| Problem | Fix |
|---|---|
| "FFmpeg missing" in the status bar | Run `pip install imageio-ffmpeg`, or set an FFmpeg path in Settings. |
| "Could not open video" | The codec may not be supported by OpenCV's FFmpeg build. Convert the file first: `ffmpeg -i in.ext -c:v libx264 -crf 16 out.mp4`. |
| LaMa says "PyTorch is not installed" | Run `pip install -r requirements-ai.txt` in the same virtual environment. |
| LaMa is very slow | Lower **LaMa working size** in Settings (for example to 384), or use a frame range. |
| Export fails with an FFmpeg message | Expand the details in the error dialog and check the log file. Try **Audio: Keep (AAC)** instead of **Copy**. |
