from herdr_midi.models import AgentInfo, AgentState, Tab


def test_agent_state_values_match_herdr_statuses():
    assert AgentState.IDLE.value == "idle"
    assert AgentState.WORKING.value == "working"
    assert AgentState.BLOCKED.value == "blocked"
    assert AgentState.DONE.value == "done"
    assert AgentState.UNKNOWN.value == "unknown"
    assert AgentState.EMPTY.value == "empty"


def test_agent_info_defaults():
    info = AgentInfo("w1:p1", "claude", AgentState.WORKING)

    assert info.pane_id == "w1:p1"
    assert info.agent == "claude"
    assert info.cwd is None
    assert info.terminal_title is None
    assert info.focused is False


def test_tab_values():
    assert Tab.LOCAL.value == "local"
    assert Tab.REMOTE.value == "remote"
    assert Tab("local") is Tab.LOCAL
    assert Tab("remote") is Tab.REMOTE
