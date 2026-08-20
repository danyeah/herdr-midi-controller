from dataclasses import dataclass
from enum import StrEnum


class AgentState(StrEnum):
    EMPTY = "empty"
    IDLE = "idle"
    WORKING = "working"
    BLOCKED = "blocked"
    DONE = "done"
    UNKNOWN = "unknown"


class Tab(StrEnum):
    LOCAL = "local"
    REMOTE = "remote"


@dataclass(frozen=True, slots=True)
class AgentInfo:
    pane_id: str
    agent: str
    state: AgentState
    cwd: str | None = None
    terminal_title: str | None = None
    focused: bool = False
