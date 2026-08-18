import subprocess

from herdr_midi.adapter import HerdrAdapter, MockAdapter
from herdr_midi.config import HerdrConfig
from herdr_midi.models import AgentState


def make_config(**overrides):
    defaults = {
        "adapter": "ssh",
        "ssh_target": "dab0x1",
        "remote_command": "~/.local/bin/herdr",
        "poll_interval_seconds": 0.5,
        "poll_timeout_seconds": 2.0,
        "focus_timeout_seconds": 5.0,
        "failures_before_reconnect": 3,
    }
    defaults.update(overrides)
    return HerdrConfig(**defaults)


def stub_completed(stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess(["ssh"], returncode, stdout=stdout, stderr=stderr)


def test_list_agents_parses_and_filters_agentless_panes():
    adapter = object.__new__(HerdrAdapter)
    adapter.config = make_config()
    adapter._consecutive_failures = 0
    payload = (
        '{"id":"cli:agent:list","result":{"agents":['
        '{"pane_id":"w5:p1","agent":"claude","agent_status":"working",'
        '"cwd":"/repo","terminal_title_stripped":"API","focused":true},'
        '{"pane_id":"w5:p2","agent_status":"unknown"}'
        ']}}'
    )
    adapter._run = lambda *args, timeout: stub_completed(stdout=payload)

    agents = adapter.list_agents()

    assert len(agents) == 1
    assert agents[0].pane_id == "w5:p1"
    assert agents[0].agent == "claude"
    assert agents[0].state == AgentState.WORKING
    assert agents[0].cwd == "/repo"
    assert agents[0].terminal_title == "API"
    assert agents[0].focused is True


def test_list_agents_raises_on_nonzero_exit_and_counts_failure():
    adapter = object.__new__(HerdrAdapter)
    adapter.config = make_config(failures_before_reconnect=3)
    adapter._consecutive_failures = 0
    adapter._run = lambda *args, timeout: stub_completed(returncode=255, stderr="ssh: connect timed out")

    for _ in range(2):
        try:
            adapter.list_agents()
        except RuntimeError:
            pass

    assert adapter._consecutive_failures == 2


def test_list_agents_resets_mux_after_failure_threshold(monkeypatch):
    reset_calls = []
    monkeypatch.setattr("herdr_midi.adapter.reset_mux", lambda: reset_calls.append(True))

    adapter = object.__new__(HerdrAdapter)
    adapter.config = make_config(failures_before_reconnect=2)
    adapter._consecutive_failures = 0
    adapter._run = lambda *args, timeout: stub_completed(returncode=255, stderr="boom")

    for _ in range(2):
        try:
            adapter.list_agents()
        except RuntimeError:
            pass

    assert reset_calls == [True]
    assert adapter._consecutive_failures == 0


def test_list_agents_success_resets_failure_counter():
    adapter = object.__new__(HerdrAdapter)
    adapter.config = make_config()
    adapter._consecutive_failures = 2
    adapter._run = lambda *args, timeout: stub_completed(stdout='{"result":{"agents":[]}}')

    agents = adapter.list_agents()

    assert agents == []
    assert adapter._consecutive_failures == 0


def test_list_agents_raises_on_timeout():
    adapter = object.__new__(HerdrAdapter)
    adapter.config = make_config()
    adapter._consecutive_failures = 0

    def timeout(*args, timeout):
        raise subprocess.TimeoutExpired(cmd="ssh", timeout=timeout)

    adapter._run = timeout

    try:
        adapter.list_agents()
        raised = False
    except RuntimeError:
        raised = True
    assert raised
    assert adapter._consecutive_failures == 1


def test_focus_agent_raises_on_nonzero_exit():
    adapter = object.__new__(HerdrAdapter)
    adapter.config = make_config()
    adapter._consecutive_failures = 0
    adapter._run = lambda *args, timeout: stub_completed(returncode=1, stderr="no such pane")

    try:
        adapter.focus_agent("w5:p1")
        raised = False
    except RuntimeError:
        raised = True
    assert raised


def test_focus_agent_succeeds_silently_on_zero_exit():
    adapter = object.__new__(HerdrAdapter)
    adapter.config = make_config()
    adapter._consecutive_failures = 0
    adapter._run = lambda *args, timeout: stub_completed(returncode=0)

    adapter.focus_agent("w5:p1")  # must not raise


def test_list_agents_raises_on_unrecognized_agent_status_without_counting_failure():
    # An unrecognized agent_status is a protocol/data problem, not a transport
    # problem: it must not feed _register_failure()'s mux-reset threshold, or a
    # single persistently-malformed agent would force a full SSH mux reset
    # every few poll cycles indefinitely.
    adapter = object.__new__(HerdrAdapter)
    adapter.config = make_config(failures_before_reconnect=3)
    adapter._consecutive_failures = 0
    payload = (
        '{"id":"cli:agent:list","result":{"agents":['
        '{"pane_id":"w5:p1","agent":"claude","agent_status":"bogus"}'
        ']}}'
    )
    adapter._run = lambda *args, timeout: stub_completed(stdout=payload)

    try:
        adapter.list_agents()
        raised = False
    except RuntimeError:
        raised = True
    assert raised
    assert adapter._consecutive_failures == 0


def test_list_agents_raises_on_missing_key_without_counting_failure():
    # A missing pane_id/agent key inside an otherwise well-formed payload is
    # also a protocol/data problem, not a transport problem.
    adapter = object.__new__(HerdrAdapter)
    adapter.config = make_config(failures_before_reconnect=3)
    adapter._consecutive_failures = 0
    payload = (
        '{"id":"cli:agent:list","result":{"agents":['
        '{"agent":"claude","agent_status":"working"}'
        ']}}'
    )
    adapter._run = lambda *args, timeout: stub_completed(stdout=payload)

    try:
        adapter.list_agents()
        raised = False
    except RuntimeError:
        raised = True
    assert raised
    assert adapter._consecutive_failures == 0


def test_list_agents_filters_entry_with_agent_explicitly_none():
    # entry.get("agent") truthiness-checks correctly whether the key is
    # omitted or present-but-null; "agent" in entry would wrongly let a
    # {"agent": null} entry through and produce a phantom pad.
    adapter = object.__new__(HerdrAdapter)
    adapter.config = make_config()
    adapter._consecutive_failures = 0
    payload = (
        '{"id":"cli:agent:list","result":{"agents":['
        '{"pane_id":"w5:p1","agent":null,"agent_status":"working"}'
        ']}}'
    )
    adapter._run = lambda *args, timeout: stub_completed(stdout=payload)

    agents = adapter.list_agents()

    assert agents == []


def test_mock_adapter_returns_static_agents_and_accepts_focus():
    adapter = MockAdapter()

    agents = adapter.list_agents()

    assert len(agents) >= 1
    assert all(isinstance(a.state, AgentState) for a in agents)
    adapter.focus_agent(agents[0].pane_id)  # must not raise
