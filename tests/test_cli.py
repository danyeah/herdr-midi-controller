from herdr_midi.cli import parser


def test_run_subcommand_accepts_mock_flag():
    args = parser().parse_args(["run", "--mock"])

    assert args.command == "run"
    assert args.mock is True


def test_run_subcommand_defaults_mock_to_false():
    args = parser().parse_args(["run"])

    assert args.mock is False


def test_list_midi_subcommand_parses():
    args = parser().parse_args(["list-midi"])

    assert args.command == "list-midi"


def test_doctor_and_monitor_midi_subcommands_parse():
    assert parser().parse_args(["doctor"]).command == "doctor"
    assert parser().parse_args(["monitor-midi"]).command == "monitor-midi"


def test_config_flag_defaults_to_config_toml():
    args = parser().parse_args(["list-midi"])

    assert str(args.config) == "config.toml"
