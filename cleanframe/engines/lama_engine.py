"""Optional AI inpainting with LaMa (Suvorov et al., WACV 2022).

Model
    ``big-lama.pt``: the TorchScript export of the official *big-lama*
    checkpoint, published by the lama-cleaner / IOPaint project at
    https://github.com/Sanster/models/releases/tag/add_big_lama.
    The download URL and MD5 below are the same constants IOPaint uses
    (``iopaint/model/lama.py``).

Calling convention (verified against IOPaint's ``LaMa.forward``)
    image: float32 tensor (1, 3, H, W), RGB, values 0..1
    mask:  tensor (1, 1, H, W), 1 = fill, 0 = keep
    H and W padded up to a multiple of 8 with ``np.pad(mode="symmetric")``
    output: (1, 3, H, W), RGB, values 0..1

Licensing
    LaMa's code and weights are released by Samsung Research under the
    Apache License 2.0 (https://github.com/advimman/lama). The TorchScript
    file is a conversion hosted by a third party without its own licence
    statement, so CleanFrame never bundles it: users download it on demand
    or point to a copy they already have. See docs/AI_MODEL.md.

PyTorch is optional. Without it the engine reports itself unavailable and
the OpenCV engines keep working.
"""

from __future__ import annotations

import gc
import hashlib
import importlib.util
import json
import logging
import threading
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from cleanframe.core.sysinfo import available_memory_bytes, default_cpu_threads
from cleanframe.engines.base import EngineUnavailableError, InpaintEngine, check_inputs, expand_box, mask_bbox
from cleanframe.paths import models_dir

log = logging.getLogger(__name__)

LAMA_URL = "https://github.com/Sanster/models/releases/download/add_big_lama/big-lama.pt"
LAMA_MD5 = "e3aa4aaa15225a33ec84f9f4bc47e500"
LAMA_FILENAME = "big-lama.pt"
LAMA_APPROX_BYTES = 205_000_000

MIN_MODEL_BYTES = 1_000_000          # anything smaller is certainly not a LaMa checkpoint
MIN_FREE_RAM_TO_LOAD = 1_200_000_000  # weights (~200 MB) + first inference at 256 px
LOW_RAM_THRESHOLD = 2_500_000_000     # below this, cap the working size
LOW_RAM_MAX_SIDE = 384
MIN_SIDE = 256
PAD_MOD = 8

_model_cache: dict[str, object] = {}
_model_lock = threading.Lock()


def torch_installed() -> bool:
    return importlib.util.find_spec("torch") is not None


def default_model_path() -> Path:
    return models_dir() / LAMA_FILENAME


def release_cached_models() -> None:
    """Free loaded models (e.g. when the user switches back to OpenCV)."""
    with _model_lock:
        if _model_cache:
            log.info("Releasing %d cached LaMa model(s)", len(_model_cache))
        _model_cache.clear()
    gc.collect()


# --------------------------------------------------------------------- model files
@dataclass(frozen=True)
class ModelFileStatus:
    ok: bool
    message: str
    official: bool | None = None  # None = checksum not computed yet


def _sidecar(path: Path) -> Path:
    return path.with_name(path.name + ".verified.json")


def file_md5(path: Path, cancelled: Callable[[], bool] | None = None) -> str:
    md5 = hashlib.md5()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            if cancelled and cancelled():
                raise DownloadCancelled()
            md5.update(chunk)
    return md5.hexdigest()


def quick_check_model_file(path: Path) -> ModelFileStatus:
    """Cheap structural checks, safe to run on the UI thread."""
    if not path.exists():
        return ModelFileStatus(False, "LaMa model not downloaded.")
    if not path.is_file():
        return ModelFileStatus(False, f"Model path is not a file: {path}")
    size = path.stat().st_size
    if size < MIN_MODEL_BYTES:
        return ModelFileStatus(False, f"{path.name} is only {size:,} bytes; the download is incomplete or wrong.")
    try:
        if not zipfile.is_zipfile(path):
            return ModelFileStatus(
                False, f"{path.name} is not a TorchScript archive. Use the big-lama.pt TorchScript file, "
                "not a .ckpt training checkpoint.")
    except OSError as exc:
        return ModelFileStatus(False, f"Cannot read {path.name}: {exc}")
    cached = _read_sidecar(path)
    return ModelFileStatus(True, "Ready", None if cached is None else cached == LAMA_MD5)


def _read_sidecar(path: Path) -> str | None:
    """MD5 recorded for this exact file (same size and mtime), if any."""
    try:
        data = json.loads(_sidecar(path).read_text(encoding="utf-8"))
        st = path.stat()
        if data.get("size") == st.st_size and data.get("mtime_ns") == st.st_mtime_ns:
            return str(data.get("md5"))
    except (OSError, ValueError, AttributeError):
        pass
    return None


def _write_sidecar(path: Path, md5: str) -> None:
    try:
        st = path.stat()
        _sidecar(path).write_text(
            json.dumps({"size": st.st_size, "mtime_ns": st.st_mtime_ns, "md5": md5}), encoding="utf-8")
    except OSError as exc:  # read-only location: verification simply repeats next time
        log.debug("Could not record model checksum: %s", exc)


def verify_model_file(path: Path) -> ModelFileStatus:
    """Full check including the checksum. Slow (~1 s); call from a worker thread."""
    status = quick_check_model_file(path)
    if not status.ok:
        return status
    md5 = _read_sidecar(path)
    if md5 is None:
        md5 = file_md5(path)
        _write_sidecar(path, md5)
    if md5 == LAMA_MD5:
        return ModelFileStatus(True, "Verified official big-lama.pt", True)
    return ModelFileStatus(
        True, "Custom model: checksum differs from the official big-lama.pt. It will be used if it loads.",
        False)


# --------------------------------------------------------------------- download
class DownloadCancelled(Exception):
    pass


def download_model(
    dest: Path | None = None,
    progress: Callable[[int, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
    url: str = LAMA_URL,
    expected_md5: str | None = LAMA_MD5,
) -> Path:
    """Download the LaMa model to ``dest`` with checksum verification.

    Data goes to ``<dest>.part`` and is only renamed into place after the
    checksum matches, so an interrupted download never looks like a model.
    """
    dest = dest or default_model_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_suffix(dest.suffix + ".part")
    md5 = hashlib.md5()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "CleanFrame model downloader"})
        with urllib.request.urlopen(req, timeout=30) as resp, open(partial, "wb") as fh:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                if cancelled and cancelled():
                    raise DownloadCancelled()
                chunk = resp.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
                md5.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if total and done != total:
            raise OSError(f"Download incomplete ({done:,} of {total:,} bytes). Try again.")
        digest = md5.hexdigest()
        if expected_md5 and digest != expected_md5:
            raise OSError("Downloaded model failed checksum verification. Try again later.")
        partial.replace(dest)
        _write_sidecar(dest, digest)
        return dest
    finally:
        if partial.exists():
            partial.unlink(missing_ok=True)


# --------------------------------------------------------------------- engine
def _torchscript_load(torch, path: Path):
    """Load a TorchScript archive on the CPU.

    PyTorch 2.16 deprecated TorchScript and stopped re-exporting ``torch.jit.load``; the same
    function still lives in ``torch.jit._serialization``. Prefer the public name when present.
    """
    import warnings

    load = getattr(torch.jit, "load", None)
    if load is None:
        from torch.jit import _serialization

        load = _serialization.load
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*torch.jit.* is deprecated.*")
        return load(str(path), map_location="cpu")


def _is_oom(exc: BaseException) -> bool:
    if isinstance(exc, MemoryError):
        return True
    text = str(exc).lower()
    return isinstance(exc, RuntimeError) and ("out of memory" in text or "can't allocate" in text
                                               or "not enough memory" in text)


class LaMaInpaintingEngine(InpaintEngine):
    id = "lama"
    display_name = "LaMa AI (CPU)"
    slow = True

    def __init__(self, model_path: str | Path | None = None, max_side: int = 512, threads: int = 0) -> None:
        self.model_path = Path(model_path) if model_path else default_model_path()
        self.max_side = max(MIN_SIDE, int(max_side))
        self.threads = int(threads) if threads and threads > 0 else default_cpu_threads()
        self._model = None
        self.model_status: ModelFileStatus | None = None
        self.effective_side = self.max_side
        self.oom_retries = 0

    def availability(self) -> tuple[bool, str]:
        if not torch_installed():
            return False, "PyTorch is not installed. Run: pip install -r requirements-ai.txt"
        status = quick_check_model_file(self.model_path)
        if not status.ok:
            return False, status.message
        return True, "Ready"

    def prepare(self) -> None:
        ok, reason = self.availability()
        if not ok:
            raise EngineUnavailableError(reason)
        key = str(self.model_path.resolve())
        with _model_lock:
            model = _model_cache.get(key)
            if model is None:
                self.model_status = verify_model_file(self.model_path)
                if not self.model_status.ok:
                    raise EngineUnavailableError(self.model_status.message)
                if self.model_status.official is False:
                    log.warning("%s: %s", self.model_path, self.model_status.message)
                free = available_memory_bytes()
                if free is not None and free < MIN_FREE_RAM_TO_LOAD:
                    raise EngineUnavailableError(
                        f"Only {free / 2**30:.1f} GB of memory is free; LaMa needs about "
                        f"{MIN_FREE_RAM_TO_LOAD / 2**30:.1f} GB. Close other applications or use OpenCV.")
                import torch

                torch.set_num_threads(self.threads)
                log.info("Loading LaMa model from %s (%d threads)", self.model_path, self.threads)
                try:
                    model = _torchscript_load(torch, self.model_path)
                except Exception as exc:
                    raise EngineUnavailableError(
                        f"Could not load {self.model_path.name} as a TorchScript model: {exc}") from exc
                model.eval()
                _model_cache[key] = model
        self._model = model
        free = available_memory_bytes()
        self.effective_side = self.max_side
        if free is not None and free < LOW_RAM_THRESHOLD:
            self.effective_side = min(self.max_side, LOW_RAM_MAX_SIDE)
            log.info("Low free memory (%.1f GB): LaMa working size capped at %d px",
                     free / 2**30, self.effective_side)

    def inpaint(self, frame: np.ndarray, mask: np.ndarray) -> np.ndarray:
        check_inputs(frame, mask)
        box = mask_bbox(mask)
        if box is None:
            return frame.copy()
        if self._model is None:
            self.prepare()
        side = self.effective_side
        while True:
            try:
                return self._inpaint_at(frame, mask, box, side)
            except Exception as exc:
                if not _is_oom(exc) or side <= MIN_SIDE:
                    raise
                gc.collect()
                side = max(MIN_SIDE, int(side * 0.75) // PAD_MOD * PAD_MOD)
                self.effective_side = side
                self.oom_retries += 1
                log.warning("LaMa ran out of memory; retrying at %d px working size", side)

    def _inpaint_at(self, frame: np.ndarray, mask: np.ndarray, box, max_side: int) -> np.ndarray:
        import torch

        h, w = frame.shape[:2]
        bw, bh = box[2] - box[0], box[3] - box[1]
        # Context window: the selection plus as much surrounding as it is large.
        x0, y0, x1, y1 = expand_box(box, max(bw, bh, 48), w, h)
        crop = frame[y0:y1, x0:x1]
        cmask = mask[y0:y1, x0:x1]
        ch, cw = crop.shape[:2]

        scale = min(1.0, max_side / max(ch, cw))
        if scale < 1.0:
            size = (max(PAD_MOD, round(cw * scale)), max(PAD_MOD, round(ch * scale)))
            img_in = cv2.resize(crop, size, interpolation=cv2.INTER_AREA)
            mask_in = cv2.resize(cmask, size, interpolation=cv2.INTER_NEAREST)
            mask_in = cv2.dilate(mask_in, np.ones((3, 3), np.uint8))  # cover resampling fringe
        else:
            img_in, mask_in = crop, cmask

        ih, iw = img_in.shape[:2]
        ph, pw = (-ih) % PAD_MOD, (-iw) % PAD_MOD
        img_p = np.pad(img_in, ((0, ph), (0, pw), (0, 0)), mode="symmetric")
        mask_p = np.pad(mask_in, ((0, ph), (0, pw)), mode="symmetric")

        rgb = cv2.cvtColor(img_p, cv2.COLOR_BGR2RGB)
        t_img = torch.from_numpy(np.ascontiguousarray(rgb)).permute(2, 0, 1).unsqueeze(0).float().div_(255.0)
        t_mask = torch.from_numpy((mask_p > 0).astype(np.float32)).unsqueeze(0).unsqueeze(0)
        with _model_lock, torch.inference_mode():
            result = self._model(t_img, t_mask)
        res = result[0].permute(1, 2, 0).clamp(0, 1).mul(255).round().byte().cpu().numpy()
        del result, t_img, t_mask
        res = cv2.cvtColor(res[:ih, :iw], cv2.COLOR_RGB2BGR)
        if scale < 1.0:
            res = cv2.resize(res, (cw, ch), interpolation=cv2.INTER_CUBIC)

        out = frame.copy()
        sel = cmask > 0
        out[y0:y1, x0:x1][sel] = res[sel]
        return out

    def close(self) -> None:
        self._model = None  # the shared cache keeps the weights for reuse


LamaEngine = LaMaInpaintingEngine  # backwards-compatible name
