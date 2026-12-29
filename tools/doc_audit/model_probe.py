#!/usr/bin/env python3
"""model_probe.py — 模型配置体检。

`~/.workbuddy/models.json` 里的 id 是否真在站方清单里、
是否能跑通四项探针。
**只打印 id 与结果，不打印 apiKey。**

用法：
    python -X utf8 WorkingTools/tools/doc_audit/model_probe.py --list          # 只查站方 /v1/models
    python -X utf8 WorkingTools/tools/doc_audit/model_probe.py gpt-6.1-sol # 四项探针
    python -X utf8 WorkingTools/tools/doc_audit/model_probe.py --all            # 全部条目跑探针

判读：HTTP 400「模型已停用」或 id 不在站方清单 = 配置死条目；403
额度/风控 = 暂时不可用。
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_IMG_CANDIDATES = sorted(
    (_ROOT / "Learning/LaTeXNotes").glob("*/*/C01/S01/N01/images/*.png")
)


def load() -> list[dict]:
    path = Path(os.path.expanduser("~/.workbuddy/models.json"))
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["models"] if isinstance(data, dict) else data


def _call(
    model: dict, payload: dict, timeout: int = 180
) -> tuple[int, dict | str, float]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        model["url"],
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {model['apiKey']}",
        },
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            dt = time.perf_counter() - t0
            try:
                return resp.status, json.loads(raw), dt
            except json.JSONDecodeError:
                return resp.status, raw[:400], dt
    except urllib.error.HTTPError as exc:
        return (
            exc.code,
            exc.read().decode("utf-8", "replace")[:400],
            time.perf_counter() - t0,
        )
    except Exception as exc:  # noqa: BLE001
        return -1, f"{type(exc).__name__}: {exc}"[:300], time.perf_counter() - t0


def _ids_at(model: dict) -> list[str] | None:
    base = model["url"].split("/v1/")[0] + "/v1/models"
    req = urllib.request.Request(
        base, headers={"Authorization": f"Bearer {model['apiKey']}"}
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as handle:
            data = json.loads(handle.read().decode("utf-8", "replace"))
        return [record.get("id") for record in data.get("data", [])]
    except Exception:  # noqa: BLE001
        return None


def _msg(res: dict | str) -> tuple[str, str]:
    if not isinstance(res, dict):
        return "", str(res)
    ch = (res.get("choices") or [{}])[0]
    return (ch.get("message") or {}).get("content") or "", ch.get("finish_reason") or ""


def _probe(record: dict) -> dict:
    mid = record["id"]
    out = {"model": mid, "tests": {}}
    st, res, dt = _call(
        record,
        {
            "model": mid,
            "max_tokens": 64,
            "temperature": 0,
            "messages": [{"role": "user", "content": "计算 1/2+1/3，只输出分数"}],
        },
    )
    text, fr = _msg(res)
    out["tests"]["text"] = {
        "http": st,
        "sec": round(dt, 1),
        "ok": st == 200 and "5/6" in text.replace(" ", ""),
        "sample": text.strip()[:60],
    }
    st, res, dt = _call(
        record,
        {
            "model": mid,
            "max_tokens": 300,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": "用一句中文给出拓扑空间紧致性的定义，数学式用 $...$ 包裹。",
                }
            ],
        },
    )
    text, fr = _msg(res)
    out["tests"]["latex"] = {
        "http": st,
        "sec": round(dt, 1),
        "ok": st == 200 and "$" in text,
        "sample": text.strip()[:100],
    }
    tools = [
        {
            "type": "function",
            "function": {
                "name": "lookup_term",
                "description": "查术语表中文译名",
                "parameters": {
                    "type": "object",
                    "properties": {"en": {"type": "string"}},
                    "required": ["en"],
                },
            },
        }
    ]
    st, res, dt = _call(
        record,
        {
            "model": mid,
            "max_tokens": 200,
            "temperature": 0,
            "tools": tools,
            "messages": [{"role": "user", "content": "用工具查 compact 的中文术语"}],
        },
    )
    tc = (
        ((res.get("choices") or [{}])[0].get("message") or {}).get("tool_calls")
        if isinstance(res, dict)
        else None
    )
    out["tests"]["tools"] = {"http": st, "sec": round(dt, 1), "ok": bool(tc)}
    if _IMG_CANDIDATES:
        b64 = base64.b64encode(_IMG_CANDIDATES[0].read_bytes()).decode()
        st, res, dt = _call(
            record,
            {
                "model": mid,
                "max_tokens": 400,
                "temperature": 0,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "把图中主要公式转写成 LaTeX，只输出公式。",
                            },
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:image/png;base64,{b64}"},
                            },
                        ],
                    }
                ],
            },
        )
        text, fr = _msg(res)
        out["tests"]["vision"] = {
            "http": st,
            "sec": round(dt, 1),
            "ok": st == 200 and len(text.strip()) > 3,
            "sample": text.strip()[:80],
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="模型配置体检")
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    models = load()
    index = {model["id"]: model for model in models}

    if args.list or not (args.ids or args.all):
        seen = set()
        for model in models:
            host = urllib.parse.urlsplit(model["url"]).netloc
            if (host, model["apiKey"][:6]) in seen:
                continue
            seen.add((host, model["apiKey"][:6]))
            ids = _ids_at(model)
            print(
                f"{host}: "
                + ("查询失败" if ids is None else f"{len(ids)} 条 -> {ids[:8]}")
            )
        if not (args.ids or args.all):
            return 0

    targets = [model["id"] for model in models] if args.all else args.ids
    bad = 0
    for mid in targets:
        if mid not in index:
            print(f"{mid}: 配置里没有这个 id")
            bad += 1
            continue
        record = _probe(index[mid])
        flags = " ".join(
            f"{k}={'OK' if value['ok'] else 'FAIL'}"
            for k, value in record["tests"].items()
        )
        print(f"{mid}: {flags}")
        for k, value in record["tests"].items():
            if not value["ok"]:
                print(f"   {k} http={value['http']} {str(value.get('sample'))[:100]}")
        bad += sum(1 for value in record["tests"].values() if not value["ok"])
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
