"""Load the real ML adapter; no runtime prediction stub."""
import importlib


def load_inference():
    return importlib.import_module("app.inference")
