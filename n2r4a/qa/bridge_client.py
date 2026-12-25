"""HTTP client for N2R4A.QABridge (supports both IL2CPP and Mono Unity QA copies)."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from n2r4a.config import QABridgeConfig


class UnityQABridgeClient:
    def __init__(self, cfg: QABridgeConfig, timeout: float = 12.0) -> None:
        self.base_url = cfg.base_url.rstrip("/")
        self.timeout = timeout

    def _get_json(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        with urllib.request.urlopen(url, timeout=self.timeout) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        if isinstance(result, dict) and result.get("ok") is False:
            raise RuntimeError(result.get("error", path))
        return result

    def health(self) -> dict[str, Any]:
        return self._get_json("/health")

    def state(self) -> dict[str, Any]:
        return self._get_json("/state")

    def uis(self) -> dict[str, Any]:
        return self._get_json("/uis")

    def vars(self) -> dict[str, Any]:
        return self._get_json("/vars")

    def goto(self, script: str, line: int = 0) -> dict[str, Any]:
        return self._get_json("/goto", {"script": script, "line": int(line)})

    def ctrl(self, action: str) -> dict[str, Any]:
        return self._get_json("/ctrl", {"action": action})

    def run_script_text(self, code: str) -> dict[str, Any]:
        return self._get_json("/run", {"code": code})

    def screenshot(self, out_path: str | Path) -> Path:
        url = f"{self.base_url}/shot"
        with urllib.request.urlopen(url, timeout=self.timeout) as resp:
            data = resp.read()
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Invalid bridge screenshot")
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def advance_to_line(self, script: str, target_line: int, from_line: int = 0, max_sec: float = 45.0) -> dict[str, Any]:
        """Jump to `from_line` in `script` and fast-forward until `target_line` is reached."""
        self.goto(script, from_line)
        self.ctrl("fast_on")
        t0 = time.time()
        last_state: dict[str, Any] = {}
        try:
            while time.time() - t0 < max_sec:
                last_state = self.state()
                pl = last_state.get("player") or {}
                cur_script = str(pl.get("script") or "")
                cur_line = int(pl.get("lineIndex") or 0)
                if cur_script.lower() == script.lower() and cur_line >= target_line:
                    break
                if pl.get("waitingForInput"):
                    self.ctrl("continue")
                time.sleep(0.08)
        finally:
            self.ctrl("fast_off")
        time.sleep(0.25)
        final = self.state()
        player = final.get("player") or {}
        if str(player.get("script")).casefold() != script.casefold() or player.get("lineIndex") != target_line:
            raise RuntimeError(f"Expected {script}:{target_line}, got {player}")
        return final
