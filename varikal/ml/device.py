"""Pick the best available processor: NVIDIA GPU, Apple GPU, or CPU."""

from __future__ import annotations

import ctypes
import importlib.util
import os
import re
import sys
from pathlib import Path


def _expose_cuda_libraries() -> None:
    """Point CTranslate2 at CUDA 12's cuBLAS, wherever pip put it.

    Recent PyTorch brings CUDA 13, but CTranslate2 still asks for version 12,
    which the installer adds as the separate nvidia-cublas-cu12 package.
    """
    site = [Path(p) for p in (importlib.util.find_spec("nvidia") or _NONE).submodule_search_locations or []]
    if sys.platform == "win32":
        folders = [p / "cublas" / "bin" for p in site]
        torch = importlib.util.find_spec("torch")
        if torch and torch.origin:
            folders.append(Path(torch.origin).parent / "lib")
        for folder in filter(Path.is_dir, folders):
            os.add_dll_directory(str(folder))
            os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ.get('PATH', '')}"
    elif sys.platform == "linux":
        for name in ("libcublasLt.so.12", "libcublas.so.12"):
            for p in site:
                try:
                    ctypes.CDLL(str(p / "cublas" / "lib" / name), mode=ctypes.RTLD_GLOBAL)
                except OSError:
                    pass        # not installed: the system may still have it


class _NONE:
    submodule_search_locations = None


def torch_device(use_gpu: bool = True) -> str:
    try:
        import torch
    except ImportError:
        return "cpu"
    if use_gpu and torch.cuda.is_available():
        return "cuda"
    if use_gpu and getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def half_precision_works() -> bool:
    """False for GTX 16-series cards and their laptop relatives.

    They report 16-bit support, but speech models then return blanks or nonsense.
    An unknown card counts as unsafe, because 32-bit works on all of them.
    """
    try:
        import torch
        name = torch.cuda.get_device_name(0)
    except (ImportError, RuntimeError, AssertionError):
        return False
    return not re.search(r"GTX 16\d\d|\bMX(450|550)\b|\bT(400|500|550|600|1000|1200)\b", name)


def training_plan(device: str) -> tuple[int, int, str]:
    """(clips per step, clips on the card at once, number format)."""
    if device != "cuda":
        return 2, 2, "float32"
    import torch

    gb = torch.cuda.get_device_properties(0).total_memory / 2**30
    at_once = 8 if gb > 11 else 4 if gb > 7 else 2
    if torch.cuda.is_bf16_supported(including_emulation=False):
        return 8, at_once, "bfloat16"
    return 8, at_once, "float16" if half_precision_works() else "float32"


def whisper_device(use_gpu: bool = True) -> tuple[str, str]:
    """(device, number format) for faster-whisper, which has no Apple GPU support."""
    _expose_cuda_libraries()
    import ctranslate2

    if use_gpu and ctranslate2.get_cuda_device_count() > 0:
        kinds = ctranslate2.get_supported_compute_types("cuda")
        if "float16" in kinds and half_precision_works():
            return "cuda", "float16"
        return "cuda", "int8_float32"
    return "cpu", "int8"


def release() -> None:
    """Drop the aligner and separator, freeing GPU memory for a larger model."""
    import gc

    from . import align, separate

    align._model.cache_clear()
    separate._model.cache_clear()
    gc.collect()
    if torch_device() == "cuda":
        import torch
        torch.cuda.empty_cache()


def describe() -> dict:
    """What the interface shows about this computer's hardware."""
    info = {"gpu": "", "memory_gb": 0.0, "kind": "cpu"}
    try:
        import torch
    except ImportError:
        return info
    kind = torch_device()
    info["kind"] = kind
    if kind == "cuda":
        p = torch.cuda.get_device_properties(0)
        info.update(gpu=p.name, memory_gb=round(p.total_memory / 2**30, 1))
    elif kind == "mps":
        info["gpu"] = "Apple GPU"
    return info


def report() -> str:
    """One line for the installer about what will do the work."""
    info = describe()
    if info["kind"] == "cuda":
        return f"Graphics card ready: {info['gpu']}, {info['memory_gb']:.0f} GB, listening in {whisper_device()[1]}."
    if info["kind"] == "mps":
        return "Apple GPU ready. Writing down lyrics runs on the processor."
    import shutil

    if shutil.which("nvidia-smi"):
        return ("An NVIDIA card is present but cannot be used yet. Update its driver from nvidia.com/drivers, "
                "restart, and run the installer again. Until then the processor is used.")
    return "No supported graphics card found. The processor will be used."


if __name__ == "__main__":
    print(report())
