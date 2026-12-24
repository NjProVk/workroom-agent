"""What other models cost (Settings -> Other models, the help of a stronger model): every advice and every
call_model of a paid model, a line each, and the ceilings per chat, day and month. A model whose price
nobody told is held to a number of calls a day instead."""
from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path

KEPT_DAYS = 400


class Spending:
    def __init__(self, folder):
        self.path = Path(folder) / "model-spending.jsonl"
        self.rows = []
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return
        oldest = (datetime.now().astimezone() - timedelta(days=KEPT_DAYS)).isoformat()
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and str(row.get("at") or "") >= oldest:
                self.rows.append(row)
        if len(self.rows) < len(lines) * 0.8:
            self.write("w", self.rows)

    def write(self, mode, rows):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open(mode, encoding="utf-8") as file:
                file.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
        except OSError as exc:
            print(f"The spending on other models was not saved: {exc}")

    def add(self, kind, chat, model, cost, read, written, at=None, run="", counted=False):
        """kind: "help" (an advice) or "call_model". cost: dollars, None when nobody knows. run: the calls
        of one task given to a model count as one. counted: the price is in the chat's answers already."""
        row = {"at": (at or datetime.now()).astimezone().isoformat(timespec="seconds"), "kind": kind, "chat": chat, "model": str(model)[:200],
               "cost": None if cost is None else round(float(cost), 8), "read": int(read or 0), "written": int(written or 0),
               **({"run": str(run)[:80]} if run else {}), **({"counted": True} if counted else {})}
        self.rows.append(row)
        self.write("a", [row])
        return row

    def spent(self, chat, now=None) -> dict:
        now = (now or datetime.now()).astimezone()
        day, month = now.date().isoformat(), now.strftime("%Y-%m")
        found = {"chat": 0.0, "day": 0.0, "month": 0.0}
        calls = set()
        for index, row in enumerate(self.rows):
            cost, today = row.get("cost"), str(row["at"]).startswith(day)
            if cost is None:
                if today:
                    calls.add(row.get("run") or index)
                continue
            for name, counts in (("chat", row.get("chat") == chat), ("day", today), ("month", str(row["at"]).startswith(month))):
                found[name] += cost if counts else 0
        return {**{name: round(value, 8) for name, value in found.items()}, "calls": len(calls)}

    def over(self, limits, chat, cost, now=None) -> str:
        """The ceiling that this much more would break ("chat", "day", "month"), "calls" when its price is not
        known and today's calls are used up, or "". A ceiling of 0 is none."""
        spent = self.spent(chat, now)
        if cost is None:
            return "calls" if limits.get("calls") and spent["calls"] >= limits["calls"] else ""
        return next((name for name in ("chat", "day", "month") if limits.get(name) and spent[name] + cost > limits[name] + 1e-9), "")
