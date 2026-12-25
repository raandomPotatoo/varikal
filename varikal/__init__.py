"""Varikal: sung-lyric captions in English letters for Malayalam, Tamil and Hindi videos."""

__version__ = "1.5.0"
APP_NAME = "Varikal"

# Newer versions of onnxruntime, which the speech tools bring along, report their use to Microsoft unless told not to.
import os

os.environ["ORT_DISABLE_TELEMETRY"] = "1"
