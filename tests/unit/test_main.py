"""Unit tests of the configuration generator, run on the host with its paths moved to a temporary directory.

The integration tests run the same code in the image; these ones measure its coverage.
"""

lazy from pathlib import Path

import pytest
import sekoia_concentrator.__main__ as generator
import yaml

KEY = "A" * 32


@pytest.fixture
def paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Moves the files the generator reads and writes under tmp_path, with no environment set."""
    for variable in ("REGION", "ENDPOINT", "RELP_OUTPUT", "MEMORY_MESSAGES", "DISK_SPACE"):
        monkeypatch.delenv(variable, raising=False)
    (tmp_path / "rsyslog.d").mkdir()
    monkeypatch.setattr(generator, "INTAKES_FILE", tmp_path / "intakes.yaml")
    monkeypatch.setattr(generator, "RSYSLOG_CONF", tmp_path / "rsyslog.conf")
    monkeypatch.setattr(generator, "RSYSLOG_D", tmp_path / "rsyslog.d")
    monkeypatch.setattr(generator, "EXTENDED_CONF", tmp_path / "extended_conf")
    monkeypatch.setattr(generator, "CUSTOM_CA_FILE", tmp_path / "SEKOIA-IO-intake.pem")
    return tmp_path


def generate(paths: Path, intakes: list[dict], capsys: pytest.CaptureFixture[str]) -> str:
    (paths / "intakes.yaml").write_text(yaml.safe_dump({"intakes": intakes}))
    generator.main()
    return capsys.readouterr().out


def intake(name: str = "Techno 1", port: int = 20516, **fields: object) -> dict:
    return {"name": name, "protocol": "tcp", "port": port, "intake_key": KEY, **fields}


def test_syslog_intake(paths, capsys, monkeypatch):
    monkeypatch.setenv("REGION", "FRA2")
    monkeypatch.setenv("MEMORY_MESSAGES", "1000")
    monkeypatch.setenv("DISK_SPACE", "10g")

    out = generate(paths, [intake(), intake("Techno 2", 20517)], capsys)

    assert sorted(path.name for path in (paths / "rsyslog.d").iterdir()) == ["1_techno_1.conf", "2_techno_2.conf"]
    config = (paths / "rsyslog.d" / "1_techno_1.conf").read_text()
    assert 'input(type="imtcp" port="20516"' in config
    assert "StreamDriver.Mode" not in config
    assert 'target="intake.fra2.sekoia.io"' in config
    assert 'queue.size="500"' in config
    assert 'queue.maxDiskSpace="10g"' in config
    assert 'queue.lightDelayMark="0"' in config
    assert "omrelp" not in config
    assert 'queue.maxDiskSpace="10g"' in (paths / "rsyslog.conf").read_text()
    assert out.startswith(
        "Region: FRA2\nEndpoint: intake.fra2.sekoia.io\nCA file: /etc/ssl/certs/ca-certificates.crt\n\n"
        "These Intakes have been set up\n"
    )
    assert "Intake name: Techno 1\nProtocol: tcp\nPort: 20516\n" in out
    assert "Queue size: 500\nDisk space: 10g\nOutput: syslog over TCP/TLS\n" in out


def test_mounted_ca_file_replaces_the_system_bundle(paths, capsys):
    ca_file = paths / "SEKOIA-IO-intake.pem"
    ca_file.write_text("certificate")

    out = generate(paths, [intake(), intake("Techno 2", 20517, relp_output=True)], capsys)

    assert f'defaultNetstreamDriverCAFile="{ca_file}"' in (paths / "rsyslog.conf").read_text()
    assert f'tls.cacert="{ca_file}"' in (paths / "rsyslog.d" / "2_techno_2.conf").read_text()
    assert f"CA file: {ca_file}\n" in out


def test_tls_intake_uses_the_tls_template(paths, capsys):
    generate(paths, [intake(protocol="TLS")], capsys)

    config = (paths / "rsyslog.d" / "1_techno_1.conf").read_text()
    assert 'StreamDriver.Mode="1"' in config
    assert 'streamDriver.KeyFile="/certs/server.key"' in config


def test_relp_intake_defaults(paths, capsys):
    out = generate(paths, [intake(relp_output=True)], capsys)

    config = (paths / "rsyslog.d" / "1_techno_1.conf").read_text()
    assert 'type="omrelp"' in config
    assert 'windowSize="1024"' in config
    assert 'queue.workerThreads="8"' in config
    # 100000 messages for one intake, 8 sessions: 100000 // 160 = 625
    assert 'queue.dequeueBatchSize="625"' in config
    assert "Queue size: 100000\nDisk space: 32g\nOutput: RELP over TLS, window 1024, up to 8 sessions\n" in out


@pytest.mark.parametrize("protocol", ["tcp", "tls"])
def test_relp_output_sends_to_the_intake_host_of_the_region(paths, capsys, monkeypatch, protocol):
    monkeypatch.setenv("REGION", "FRA2")

    generate(paths, [intake(protocol=protocol, relp_output=True)], capsys)

    config = (paths / "rsyslog.d" / "1_techno_1.conf").read_text()
    assert 'target="intake.fra2.sekoia.io"' in config
    assert 'tls.permittedpeer="intake.fra2.sekoia.io"' in config
    assert "relp.intake" not in config


@pytest.mark.parametrize("protocol", ["tcp", "tls"])
def test_syslog_output_aborts_a_connection_the_intake_stops_reading(paths, capsys, protocol):
    generate(paths, [intake(protocol=protocol)], capsys)

    assert 'tcp_user_timeout="60000"' in (paths / "rsyslog.d" / "1_techno_1.conf").read_text()


def test_relp_output_has_no_tcp_user_timeout(paths, capsys):
    generate(paths, [intake(relp_output=True)], capsys)

    assert "tcp_user_timeout" not in (paths / "rsyslog.d" / "1_techno_1.conf").read_text()


def test_stats_output_aborts_a_connection_the_intake_stops_reading(paths, capsys):
    generate(paths, [{"name": "Forwarder Logs", "stats": True, "intake_key": KEY}], capsys)

    assert 'tcp_user_timeout="60000"' in (paths / "rsyslog.d" / "stats_forwarder_logs.conf").read_text()


@pytest.mark.parametrize(
    ("queue_size", "batch_size"),
    [(10, 1), (100_000_000, 1024)],
)
def test_relp_batch_size_stays_between_1_and_1024(paths, capsys, queue_size, batch_size):
    out = generate(paths, [intake(relp_output=True, queue_size=queue_size)], capsys)

    config = (paths / "rsyslog.d" / "1_techno_1.conf").read_text()
    assert f'queue.dequeueBatchSize="{batch_size}"' in config
    assert f"Queue size: {queue_size}\n" in out


def test_relp_output_env_is_the_default_and_intakes_override_it(paths, capsys, monkeypatch):
    monkeypatch.setenv("RELP_OUTPUT", "True")

    generate(paths, [intake(), intake("Techno 2", 20517, relp_output=False)], capsys)

    assert 'type="omrelp"' in (paths / "rsyslog.d" / "1_techno_1.conf").read_text()
    assert 'type="omrelp"' not in (paths / "rsyslog.d" / "2_techno_2.conf").read_text()


def test_relp_output_env_false_keeps_syslog(paths, capsys, monkeypatch):
    monkeypatch.setenv("RELP_OUTPUT", "False")

    generate(paths, [intake()], capsys)

    assert 'type="omrelp"' not in (paths / "rsyslog.d" / "1_techno_1.conf").read_text()


def test_invalid_configuration_stops_with_one_error_per_problem(paths, capsys, monkeypatch):
    monkeypatch.setenv("REGION", "MARS")

    with pytest.raises(SystemExit) as exit_info:
        generate(paths, [intake(relp_output="yes")], capsys)

    assert exit_info.value.code == 1
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 2
    assert out[0].startswith("ERROR: environment variable REGION: Input should be ")
    assert out[1] == "ERROR: intakes.yaml: intake 'Techno 1': relp_output: Input should be a valid boolean"
    assert not list((paths / "rsyslog.d").iterdir())


def test_invalid_intake_key_stops(paths, capsys):
    with pytest.raises(SystemExit) as exit_info:
        generate(paths, [intake(intake_key="too-short")], capsys)

    assert exit_info.value.code == 1
    expected = "ERROR: intakes.yaml: The Intake Key provided for Intake Name Techno 1 is incorrect.\n"
    assert capsys.readouterr().out == expected


def test_stats_entry_configures_the_monitoring(paths, capsys):
    out = generate(paths, [{"name": "Forwarder Logs", "stats": True, "intake_key": KEY}, intake()], capsys)

    assert sorted(path.name for path in (paths / "rsyslog.d").iterdir()) == [
        "1_techno_1.conf",
        "stats_forwarder_logs.conf",
    ]
    assert f"Forwarder monitoring is active\nIntake key: {KEY}\nQueue size: 50000\nDisk space: 32g\n\n" in out


def test_stats_false_is_an_ordinary_intake(paths, capsys):
    generate(paths, [intake(stats=False)], capsys)

    assert [path.name for path in (paths / "rsyslog.d").iterdir()] == ["1_techno_1.conf"]


def test_stats_entry_with_its_own_queue_size(paths, capsys):
    out = generate(paths, [{"name": "Forwarder", "stats": True, "intake_key": KEY, "queue_size": 42}], capsys)

    assert "Queue size: 42\n" in out
    config = (paths / "rsyslog.d" / "stats_forwarder.conf").read_text()
    assert 'queue.size="42"' in config
    assert 'intake_key=\\"' + KEY in config


def test_extended_conf_files_are_reported(paths, capsys):
    extended_conf = paths / "extended_conf"
    extended_conf.mkdir()
    (extended_conf / "custom.conf").write_text("")
    (extended_conf / "notes.txt").write_text("")

    out = generate(paths, [intake()], capsys)

    assert out.endswith("\nDetected an additonal intake defined in file custom.conf\n")
    assert "notes.txt" not in out


def test_no_intakes(paths, capsys):
    (paths / "intakes.yaml").write_text("{}\n")
    generator.main()

    assert capsys.readouterr().out.endswith("These Intakes have been set up\n-----------------------------\n")
    assert not list((paths / "rsyslog.d").iterdir())


def test_tls_intake_with_its_own_certificate_names(paths, capsys):
    generate(paths, [intake(protocol="tls", tls_key_name="fw", tls_cert_name="fw", tls_ca_name="ca")], capsys)

    config = (paths / "rsyslog.d" / "1_techno_1.conf").read_text()
    assert 'streamDriver.KeyFile="/certs/fw.key"' in config
    assert 'streamDriver.CertFile="/certs/fw.crt"' in config
    assert 'streamDriver.CAFile="/certs/ca.crt"' in config
