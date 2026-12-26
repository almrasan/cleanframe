"""Engine selection by id."""

from __future__ import annotations

from dataclasses import dataclass

from cleanframe.engines.base import InpaintEngine
from cleanframe.engines.lama_engine import LaMaInpaintingEngine
from cleanframe.engines.opencv_engine import OpenCVInpaintingEngine

FALLBACK_ENGINE = "opencv_telea"


@dataclass(frozen=True)
class EngineInfo:
    id: str
    label: str
    short: str
    description: str
    ai: bool = False


ENGINES: list[EngineInfo] = [
    EngineInfo("opencv_telea", "OpenCV - Telea (fast)", "Telea",
               "Fast marching fill. Best for thin overlays, text and small logos on smooth backgrounds."),
    EngineInfo("opencv_ns", "OpenCV - Navier-Stokes", "Navier-Stokes",
               "Fluid-dynamics fill that follows edges into the area. Similar speed to Telea."),
    EngineInfo("lama", "LaMa AI (best quality, slow on CPU)", "LaMa AI",
               "Neural inpainting that synthesises texture. Handles larger areas; 0.5-3 s per frame on CPU.",
               ai=True),
]
ENGINE_CHOICES: list[tuple[str, str]] = [(e.id, e.label) for e in ENGINES]


def engine_info(engine_id: str) -> EngineInfo:
    for e in ENGINES:
        if e.id == engine_id:
            return e
    raise ValueError(f"Unknown engine: {engine_id}")


def create_engine(
    engine_id: str,
    opencv_radius: int = 5,
    lama_model_path: str = "",
    lama_max_side: int = 512,
    lama_threads: int = 0,
) -> InpaintEngine:
    if engine_id == "opencv_telea":
        return OpenCVInpaintingEngine("telea", opencv_radius)
    if engine_id == "opencv_ns":
        return OpenCVInpaintingEngine("ns", opencv_radius)
    if engine_id == "lama":
        return LaMaInpaintingEngine(lama_model_path or None, lama_max_side, lama_threads)
    raise ValueError(f"Unknown engine: {engine_id}")


def create_with_fallback(engine_id: str, opencv_radius: int = 5, **kwargs) -> tuple[InpaintEngine, str]:
    """Create ``engine_id``; if it is unavailable return the OpenCV fallback.

    Returns ``(engine, reason)`` where ``reason`` is empty when the requested
    engine was used, else the reason it was not.
    """
    engine = create_engine(engine_id, opencv_radius, **kwargs)
    ok, reason = engine.availability()
    if ok:
        return engine, ""
    return create_engine(FALLBACK_ENGINE, opencv_radius), reason
