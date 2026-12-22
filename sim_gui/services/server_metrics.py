"""Live state of a Strata server from its /metrics endpoint, trimmed to what the app shows.

Strata reports what the model is doing right now (reading the prompt, thinking, answering),
its speeds, the last request and the machine's load. Other servers have no such endpoint;
fetch() then returns None and the app hides the panel.
"""
from __future__ import annotations

HISTORY_POINTS = 40


def root_of(host):
    base = str(host or "").rstrip("/")
    return base[:-3] if base.endswith("/v1") else base


def fetch(host, api_key="", timeout=1.5):
    import httpx
    from agent_sim.core.hosts import tls

    root = root_of(host)
    if not root:
        return None
    headers = {"Authorization": "Bearer " + api_key} if api_key else {}
    try:
        # Asked every second or two while a chat works: reading the certificates anew took longer than all the rest.
        response = httpx.get(root + "/metrics", headers=headers, timeout=timeout, follow_redirects=False, verify=tls())
        data = response.json() if response.status_code == 200 else None
    except Exception:
        return None
    return summarize(data) if isinstance(data, dict) and isinstance(data.get("live"), dict) else None


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def tail(values):
    return [number(value) or 0 for value in (values or [])[-HISTORY_POINTS:]] if isinstance(values, list) else []


def summarize(data):
    engine = data.get("engine") or {}
    live = data.get("live") or {}
    hardware = data.get("hardware") or {}
    static = data.get("hardware_static") or {}
    totals = data.get("totals") or {}
    history = data.get("history") or {}
    requests = [row for row in data.get("requests") or [] if isinstance(row, dict)]
    last = max(requests, key=lambda row: number(row.get("time")) or 0) if requests else {}
    offered, accepted = number(totals.get("drafts_offered")) or 0, number(totals.get("drafts_accepted")) or 0
    return {
        "engine": {"model": engine.get("model"), "version": engine.get("version") or engine.get("engine"),
                   "context": number(engine.get("context")) or number(engine.get("max_context")),
                   "kv": engine.get("kv"), "drafting": engine.get("drafting"), "images": bool(engine.get("images"))},
        "live": {"state": live.get("state"), "phase": live.get("phase"), "queued": number(live.get("queued")) or 0,
                 "prompt_read": number(live.get("prompt_read")), "prompt_total": number(live.get("prompt_total")),
                 "prompt_tokens": number(live.get("prompt_tokens")), "generated": number(live.get("generated")),
                 "elapsed": number(live.get("elapsed_s")), "tok_s": number(live.get("tok_s")),
                 "tok_s_mean": number(live.get("tok_s_mean")), "prefill_tok_s": number(live.get("prefill_tok_s_mean"))},
        "last": {"decode_tok_s": number(last.get("decode_tok_s")), "prompt_ms": number(last.get("prompt_ms")),
                 "prompt_tokens": number(last.get("prompt_tokens")), "reused": number(last.get("reused")),
                 "output_tokens": number(last.get("output_tokens")), "hit_rate": number(last.get("hit_rate")),
                 "finish": last.get("finish")} if last else None,
        "totals": {"requests": number(totals.get("requests")) or 0, "output_tokens": number(totals.get("output_tokens")) or 0,
                   "prompt_tokens": number(totals.get("prompt_tokens")) or 0,
                   "draft_acceptance": round(accepted / offered, 3) if offered else None},
        "gpu": {"name": static.get("gpu_name"), "util": number(hardware.get("gpu_util")), "temp": number(hardware.get("gpu_temp")),
                "power": number(hardware.get("gpu_power")), "power_limit": number(hardware.get("gpu_power_limit")),
                "mem_used": number(hardware.get("gpu_mem_used")), "mem_total": number(hardware.get("gpu_mem_total"))},
        "cpu": {"name": static.get("cpu_name"), "util": number(hardware.get("cpu"))},
        "ram": {"used": number(hardware.get("ram_used")), "total": number(hardware.get("ram_total"))},
        "history": {"tok_s": tail(history.get("tok_s")), "gpu_util": tail(history.get("gpu_util"))},
    }
