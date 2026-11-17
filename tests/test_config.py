"""Tests for generation/config.py."""
from generation.config import config_hash, load_config, sampling_params


def test_defaults_are_non_thinking():
    cfg = load_config()
    assert cfg["thinking"] is False
    p = sampling_params(cfg)
    assert (p["temperature"], p["top_p"], p["top_k"]) == (0.7, 0.8, 20)


def test_thinking_flag_switches_sampling():
    p = sampling_params(load_config(thinking=True))
    assert (p["temperature"], p["top_p"], p["max_new_tokens"]) == (0.6, 0.95, 8192)


def test_hash_changes_with_config():
    assert config_hash(load_config()) == config_hash(load_config())
    assert config_hash(load_config()) != config_hash(load_config(seed=7))
