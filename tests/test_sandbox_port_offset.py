import pytest

from benchlocal_cli import sandbox


def test_no_offset_keeps_the_registry_ports(monkeypatch):
    monkeypatch.delenv(sandbox.SANDBOX_PORT_OFFSET_ENV, raising=False)
    assert sandbox.config_for_pack("hermesagent-20").host_port == 9003
    assert sandbox.config_for_pack("bugfind-15").host_port == 9001


def test_an_offset_moves_every_sandbox_port(monkeypatch):
    monkeypatch.setenv(sandbox.SANDBOX_PORT_OFFSET_ENV, "20")
    assert sandbox.config_for_pack("hermesagent-20").host_port == 9023
    assert sandbox.config_for_pack("cli-40").host_port == 9022
    assert sandbox.SANDBOX_REGISTRY["hermesagent-20"].host_port == 9003   # the registry itself is unchanged


@pytest.mark.parametrize("bad", ["-1", "ten", "10001", "1.5"])
def test_an_invalid_offset_is_refused(monkeypatch, bad):
    monkeypatch.setenv(sandbox.SANDBOX_PORT_OFFSET_ENV, bad)
    with pytest.raises(ValueError):
        sandbox.config_for_pack("hermesagent-20")
