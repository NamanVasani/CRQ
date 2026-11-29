"""The local AI (S8-T3): Ollama, free software that runs a small model on this computer.

Golden rule 3: customer data never goes to an outside AI service. So CRQ only talks to an Ollama on
THIS computer (127.0.0.1 / localhost / ::1); any other address is refused, even if set by mistake.

Settings (environment or .env):
    CRQ_AI          on (default) | off. "off" = template text only, Ollama is never contacted.
    CRQ_AI_MODEL    the Ollama model (default gemma4:12b-it-qat; any installed model works).
    CRQ_OLLAMA_URL  default http://127.0.0.1:11434 (must be this computer).
                    S9-T1: inside the CRQ Docker container (CRQ_IN_DOCKER=1, set by the Dockerfile) the
                    name host.docker.internal is also allowed: it is the computer the container runs on.
    CRQ_AI_TIMEOUT  seconds to wait for one answer (default 120).
Answers are made repeatable: temperature 0 and a fixed seed.
"""
import json
import os
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from app.auth.secretbox import env_setting

DEFAULT_MODEL = "gemma4:12b-it-qat"
DEFAULT_URL = "http://127.0.0.1:11434"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
DOCKER_HOST_NAME = "host.docker.internal"   # S9-T1: "the computer this container runs on"
SEED = 42
MAX_WORDS_OUT = 400   # tokens; 2–3 sentences need far fewer


class AIUnavailable(Exception):
    """The local AI is off, not running, too slow or not local. CRQ then uses template text."""


def enabled():
    return (env_setting("CRQ_AI") or "on").strip().lower() not in ("off", "0", "false", "no")


def model():
    return env_setting("CRQ_AI_MODEL") or DEFAULT_MODEL


def in_docker():
    """True only inside the CRQ image (its Dockerfile sets CRQ_IN_DOCKER=1)."""
    return os.getenv("CRQ_IN_DOCKER", "").strip() == "1"


def local_hosts():
    return LOCAL_HOSTS | {DOCKER_HOST_NAME} if in_docker() else LOCAL_HOSTS


def base_url():
    url = (env_setting("CRQ_OLLAMA_URL") or DEFAULT_URL).rstrip("/")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or (parts.hostname or "") not in local_hosts():
        raise AIUnavailable(f"CRQ only uses an AI on this computer; {parts.hostname or url!r} is not local")
    return url


def timeout():
    try:
        return max(5.0, float(env_setting("CRQ_AI_TIMEOUT") or 120))
    except ValueError:
        return 120.0


def _post(path, payload, wait):
    request = Request(base_url() + path, data=json.dumps(payload).encode(), method="POST",
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=wait) as answer:
        return json.loads(answer.read())


def generate(prompt, system):
    """The model's answer to one prompt. Raises AIUnavailable when it can't answer."""
    if not enabled():
        raise AIUnavailable("the local AI is switched off (CRQ_AI=off)")
    payload = {"model": model(), "prompt": prompt, "system": system, "stream": False, "think": False,
               "keep_alive": "10m", "options": {"temperature": 0, "seed": SEED, "num_predict": MAX_WORDS_OUT}}
    try:
        answer = _post("/api/generate", payload, timeout())
    except AIUnavailable:
        raise
    except Exception as exc:   # not running, model missing, too slow …
        raise AIUnavailable(f"the local AI (Ollama) did not answer: {exc}"[:300]) from None
    text = (answer.get("response") or "").strip()
    if not text:
        raise AIUnavailable("the local AI gave an empty answer")
    return text


def status():
    """For the UI: is the local AI on, reachable, and is the model installed?"""
    info = {"enabled": enabled(), "model": model(), "reachable": False, "installed": False, "problem": None}
    if not info["enabled"]:
        info["problem"] = "switched off (CRQ_AI=off): template text is used"
        return info
    try:
        with urlopen(Request(base_url() + "/api/tags"), timeout=2) as answer:
            names = {m.get("name") for m in json.loads(answer.read()).get("models", [])}
        info["reachable"], info["installed"] = True, info["model"] in names
        if not info["installed"]:
            info["problem"] = f"model {info['model']} is not installed (run: ollama pull {info['model']})"
    except AIUnavailable as exc:
        info["problem"] = str(exc)
    except Exception:
        info["problem"] = "Ollama is not running on this computer: template text is used"
    return info
