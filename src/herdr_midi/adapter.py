import json
import logging
import subprocess

from .config import HerdrSourceConfig
from .models import AgentInfo, AgentState
from .ssh import reset_mux, run_local, run_remote

log = logging.getLogger(__name__)


class HerdrAdapter:
    def __init__(self, config: HerdrSourceConfig):
        self.config = config
        self._consecutive_failures = 0

    def _run(self, *args: str, timeout: float) -> subprocess.CompletedProcess:
        cmd = [self.config.command, *args]
        if self.config.adapter == "local":
            return run_local(cmd, timeout)
        return run_remote(self.config.ssh_target, cmd, timeout)

    def list_agents(self) -> list[AgentInfo]:
        try:
            completed = self._run("agent", "list", timeout=self.config.poll_timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            self._register_failure()
            raise RuntimeError(f"Timeout durante 'herdr agent list': {exc}") from exc
        if completed.returncode:
            self._register_failure()
            raise RuntimeError(f"'herdr agent list' terminato con codice {completed.returncode}: {completed.stderr.strip()}")
        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            self._register_failure()
            raise RuntimeError(f"Risposta herdr non valida: {completed.stdout.strip() or completed.stderr.strip()}") from exc
        try:
            agents_raw = payload.get("result", {}).get("agents", [])
            agents = [self._parse_agent(entry) for entry in agents_raw if isinstance(entry, dict) and entry.get("agent")]
        except (ValueError, KeyError) as exc:
            # A parsed-but-malformed payload (unrecognized agent_status, or a
            # missing pane_id/agent key) is a protocol/data problem, not a
            # transport problem: it must not count toward _register_failure()'s
            # mux-reset threshold, or one persistently-malformed agent would
            # force a full SSH mux reset every few poll cycles indefinitely.
            raise RuntimeError(f"Stato agente non riconosciuto: {exc}") from exc
        self._consecutive_failures = 0
        return agents

    @staticmethod
    def _parse_agent(entry: dict) -> AgentInfo:
        return AgentInfo(
            str(entry["pane_id"]),
            str(entry["agent"]),
            AgentState(str(entry.get("agent_status", "unknown"))),
            entry.get("cwd") or None,
            entry.get("terminal_title_stripped") or entry.get("terminal_title"),
            bool(entry.get("focused", False)),
        )

    def focus_agent(self, pane_id: str) -> None:
        try:
            completed = self._run("agent", "focus", pane_id, timeout=self.config.focus_timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"Timeout durante 'herdr agent focus {pane_id}': {exc}") from exc
        if completed.returncode:
            raise RuntimeError(f"'herdr agent focus {pane_id}' terminato con codice {completed.returncode}: {completed.stderr.strip()}")

    def _register_failure(self) -> None:
        self._consecutive_failures += 1
        if self._consecutive_failures >= self.config.failures_before_reconnect:
            if self.config.adapter == "ssh":
                reset_mux()
            self._consecutive_failures = 0


class MockAdapter:
    def __init__(self):
        self._agents = [
            AgentInfo("w1:p1", "claude", AgentState.WORKING, "/repo/api", "API"),
            AgentInfo("w2:p1", "claude", AgentState.IDLE, "/repo/web", "Web"),
            AgentInfo("w3:p1", "codex", AgentState.BLOCKED, "/repo/infra", "Infra"),
            AgentInfo("w4:p1", "claude", AgentState.DONE, "/repo/docs", "Docs"),
        ]

    def list_agents(self) -> list[AgentInfo]:
        return list(self._agents)

    def focus_agent(self, pane_id: str) -> None:
        log.info("Mock: focus su %s", pane_id)
