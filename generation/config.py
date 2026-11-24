"""Load the generation config and derive the active settings and its hash."""
import hashlib
import json
from pathlib import Path

import yaml

DEFAULT_CONFIG = Path(__file__).with_name("config.yaml")


def load_config(path=DEFAULT_CONFIG, **overrides):
    """Read the YAML config and apply keyword overrides (e.g. thinking=True)."""
    cfg = yaml.safe_load(Path(path).read_text())
    for k, v in overrides.items():
        if v is not None:
            cfg[k] = v
    if cfg["library"] != "xgrammar":
        raise ValueError(f"library {cfg['library']!r} is not implemented; use xgrammar")
    if cfg["dtype"] not in ("bfloat16", "float16", "float32"):
        raise ValueError(f"dtype {cfg['dtype']!r} must be bfloat16, float16 or float32")
    return cfg


def mode(cfg):
    """Name of the active mode: 'thinking' or 'non_thinking'."""
    return "thinking" if cfg["thinking"] else "non_thinking"


def sampling_params(cfg):
    """Sampling settings for the active mode, as kwargs for model.generate()."""
    p = dict(cfg["sampling"][mode(cfg)])
    p["max_new_tokens"] = cfg["max_new_tokens"][mode(cfg)]
    p["do_sample"] = True
    return p


def config_hash(cfg):
    """Short stable hash of the whole config (key order does not matter)."""
    blob = json.dumps(cfg, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:12]
