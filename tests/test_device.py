"""Choices made for graphics cards that are not in the test machine."""

import types

import pytest

torch = pytest.importorskip("torch")
ctranslate2 = pytest.importorskip("ctranslate2")

from varikal.ml import device


def card(monkeypatch, name, gb, bf16=False):
    monkeypatch.setattr(torch.cuda, "get_device_name", lambda *_: name)
    monkeypatch.setattr(torch.cuda, "get_device_properties", lambda *_: types.SimpleNamespace(total_memory=gb * 2**30))
    monkeypatch.setattr(torch.cuda, "is_bf16_supported", lambda including_emulation=True: bf16 or including_emulation)
    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 1)
    monkeypatch.setattr(ctranslate2, "get_supported_compute_types", lambda *_: {"float16", "int8_float32", "float32"})


@pytest.mark.parametrize("name", ["NVIDIA GeForce GTX 1660 Ti", "NVIDIA GeForce GTX 1660 Ti with Max-Q Design",
                                  "NVIDIA GeForce GTX 1650", "NVIDIA GeForce MX450", "NVIDIA T600 Laptop GPU"])
def test_sixteen_series_avoids_half_precision(monkeypatch, name):
    card(monkeypatch, name, 6)
    assert device.whisper_device() == ("cuda", "int8_float32")
    assert device.training_plan("cuda") == (8, 2, "float32")


def test_other_cards_keep_the_fast_format(monkeypatch):
    card(monkeypatch, "NVIDIA GeForce RTX 3060", 12, bf16=True)
    assert device.whisper_device() == ("cuda", "float16")
    assert device.training_plan("cuda") == (8, 8, "bfloat16")
    card(monkeypatch, "NVIDIA GeForce RTX 2060", 6)
    assert device.training_plan("cuda") == (8, 2, "float16")
    assert device.training_plan("cpu") == (2, 2, "float32")
