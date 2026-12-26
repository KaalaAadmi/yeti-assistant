"""The example gateway config: a local role never goes anywhere but to a model of your own (Q85).
Core only sees role names, so this file and a home step are where it is checked."""

import copy
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import yaml

LOCAL = {"yeti-private", "yeti-stt", "yeti-tts", "yeti-vision", "yeti-embed"}
CONFIG = yaml.safe_load((Path(__file__).parents[2] / "deploy/litellm.yaml").read_text())


def own_host(url: str) -> bool:
    """A name with no dot (a machine or container of the house) or a private address."""
    host = urlsplit(url).hostname or ""
    try:
        return not ip_address(host).is_global
    except ValueError:
        return bool(host) and "." not in host


def fallback_settings(node):
    """Every setting anywhere in the file whose name speaks of a fallback or an alias."""
    if isinstance(node, dict):
        for key, value in node.items():
            if "fallback" in str(key) or key == "model_group_alias":
                yield key, value
            yield from fallback_settings(value)
    elif isinstance(node, list):
        for value in node:
            yield from fallback_settings(value)


def names(node) -> set[str]:
    """Every string in a setting, keys too."""
    if isinstance(node, dict):
        return set(map(str, node)) | {n for v in node.values() for n in names(v)}
    if isinstance(node, list):
        return {n for v in node for n in names(v)}
    return {str(node)}


def problems(config) -> list[str]:
    found = []
    served = {m["model_name"] for m in config["model_list"]}
    found += [f"{role} is not served" for role in LOCAL - served]
    for model in config["model_list"]:
        name, params = model["model_name"], model["litellm_params"]
        if name in LOCAL or name == "*":
            if not own_host(params.get("api_base", "")):
                found.append(f"{name} is served from outside")
    for key, value in fallback_settings(config):
        if not value:
            continue
        if key in ("default_fallbacks", "model_group_alias"):
            found.append(f"{key} can reach a local role")
        elif hit := names(value) & (LOCAL | {"*"}):
            found.append(f"{key} names {sorted(hit)}")
    return found


def test_the_example_config_gives_no_local_role_a_way_out():
    assert problems(CONFIG) == []


def cloud(config, name):
    config["model_list"].append(
        {"model_name": name, "litellm_params": {"model": "groq/x", "api_key": "k"}}
    )


def setting(section, key, value):
    def change(config):
        config.setdefault(section, {})[key] = value

    return change


@pytest.mark.parametrize(
    "change",
    [
        setting("router_settings", "fallbacks", [{"yeti-private": ["cloud"]}]),
        setting("litellm_settings", "fallbacks", [{"*": ["cloud"]}]),
        setting("litellm_settings", "default_fallbacks", ["cloud"]),
        setting("router_settings", "context_window_fallbacks", [{"yeti-vision": ["cloud"]}]),
        setting("router_settings", "content_policy_fallbacks", [{"yeti-tts": ["cloud"]}]),
        setting("router_settings", "model_group_alias", {"yeti-private": "cloud"}),
        lambda c: cloud(c, "yeti-private"),  # a second deployment is load shared to the cloud
        lambda c: cloud(c, "*"),
        lambda c: c["model_list"][2]["litellm_params"].update(api_base="https://api.example.com"),
        lambda c: c["model_list"][2]["litellm_params"].update(fallbacks=["yeti-private"]),
    ],
)
def test_each_way_of_giving_one_is_caught(change):
    config = copy.deepcopy(CONFIG)
    change(config)
    assert problems(config)
