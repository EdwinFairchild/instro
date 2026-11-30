"""Software tests for the Siglent SPD3303 PSU driver."""

from collections.abc import Iterator
from unittest.mock import MagicMock, call, patch

import pytest
from pyvisa.constants import StatusCode
from pyvisa.errors import VisaIOError

from instro import InstroPSU
from instro.lib.exceptions import FeatureNotSupportedError
from instro.lib.transports.visa import TerminatorConfig, VisaConfig
from instro.psu.drivers.siglent_spd3303 import SiglentSPD3303


@pytest.fixture
def siglent_visa_cls() -> Iterator[MagicMock]:
    with patch("instro.psu.drivers.siglent_spd3303.VisaDriver", autospec=True) as cls:
        yield cls


@pytest.fixture
def siglent_visa(siglent_visa_cls: MagicMock) -> MagicMock:
    visa = siglent_visa_cls.return_value
    visa.query.return_value = '+0,"No error"'
    return visa


@pytest.fixture
def siglent(siglent_visa_cls: MagicMock) -> SiglentSPD3303:
    return SiglentSPD3303("USB0::Siglent::SN::INSTR")


def test_siglent_init_builds_visa_driver_from_resource(siglent_visa_cls: MagicMock) -> None:
    SiglentSPD3303("USB0::Siglent::SN::INSTR")

    siglent_visa_cls.assert_called_once_with("USB0::Siglent::SN::INSTR")


def test_siglent_open_close_delegate_to_visa(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent_visa.query.return_value = "Siglent Technologies,SPD3303X,serial,firmware"
    siglent.open()
    siglent.close()

    siglent_visa.open.assert_called_once()
    siglent_visa.close.assert_called_once()


@pytest.mark.parametrize(
    ("method", "value", "command"),
    [
        ("set_voltage", 1.0, "CH2:VOLT 1.000"),
        ("set_current_limit", 0.05, "CH2:CURR 0.050"),
        ("output_enable", True, "OUTP CH2,ON"),
    ],
)
def test_xe_waits_for_target_channel(siglent, siglent_visa, method, value, command):
    ok = "0  No Error"
    siglent_visa.query.side_effect = [
        "Siglent Technologies,SPD3303X-E,serial,firmware",
        "CH1",
        ok,
        "CH1",
        ok,
        "CH2",
        ok,
    ]
    siglent.open()
    getattr(siglent, method)(value, channel=2)
    assert siglent_visa.write.call_args_list == [call("INST CH2"), call("INST CH2"), call(command)]
    assert siglent_visa.query.call_args_list == [
        call("*IDN?"),
        call("INST?"),
        call("SYST:ERR?"),
        call("INST?"),
        call("SYST:ERR?"),
        call("INST?"),
        call("SYST:ERR?"),
    ]


def test_xe_cannot_enable_until_channel_selected(siglent, siglent_visa):
    replies = iter(["Siglent Technologies,SPD3303X-E,serial,firmware", "CH1", "0  No Error", "CH2"])
    with patch("instro.psu.drivers.siglent_spd3303.time.monotonic", return_value=0.0) as clock:

        def query(cmd):
            reply = next(replies)
            if reply == "CH2":
                clock.return_value = 2.1
            return reply

        siglent_visa.query.side_effect = query
        siglent.open()
        with pytest.raises(TimeoutError, match="CH2"):
            siglent.output_enable(True, channel=2)
    siglent_visa.write.assert_called_once_with("INST CH2")
    siglent_visa.query.side_effect = ["0  No Error"]
    siglent.output_enable(False, channel=2)
    assert siglent_visa.write.call_args_list[-1] == call("OUTP CH2,OFF")


def test_repeated_open_keeps_existing_session(siglent, siglent_visa):
    siglent_visa.query.side_effect = ["Siglent Technologies,SPD3303X-E,serial,firmware", "0  No Error"]
    siglent.open()
    siglent.open()
    siglent.output_enable(False, channel=1)
    siglent_visa.open.assert_called_once_with()
    siglent_visa.close.assert_not_called()
    siglent_visa.write.assert_called_once_with("OUTP CH1,OFF")


def test_xe_selection_query_timeout_aborts_write(siglent, siglent_visa):
    siglent_visa.query.side_effect = [
        "Siglent Technologies,SPD3303X-E,serial,firmware",
        VisaIOError(StatusCode.error_timeout),
    ]
    siglent.open()
    with pytest.raises(VisaIOError):
        siglent.set_voltage(1.0, channel=2)
    siglent_visa.clear.assert_called_once_with()
    siglent_visa.write.assert_not_called()
    assert 0 < siglent_visa.temporary_timeout.call_args.args[0] <= 2000


def test_identity_failure_closes_session(siglent, siglent_visa):
    siglent_visa.query.return_value = ""
    with pytest.raises(RuntimeError, match="SPD3303-series"):
        siglent.open()
    siglent_visa.close.assert_called_once_with()


def test_original_spd3303x_keeps_channel_qualified_commands(siglent, siglent_visa):
    siglent_visa.query.side_effect = ["Siglent Technologies,SPD3303X,serial,firmware", '+0,"No error"']
    siglent.open()
    siglent.set_voltage(1.0, channel=2)
    siglent_visa.write.assert_called_once_with("CH2:VOLT 1.000")
    assert siglent_visa.query.call_args_list == [call("*IDN?"), call("SYST:ERR?")]


def test_xe_ethernet_defaults_and_explicit_config(siglent_visa_cls: MagicMock) -> None:
    resource = "TCPIP0::supply.local::inst0::INSTR"
    SiglentSPD3303(resource)
    siglent_visa_cls.assert_called_once_with(VisaConfig(resource, terminator=TerminatorConfig(write="\n")))
    custom = VisaConfig(resource, terminator=TerminatorConfig(write="\r"))
    SiglentSPD3303(custom)
    assert siglent_visa_cls.call_args.args[0] is custom


def test_xe_json_config_preserves_visa_options(siglent_visa_cls: MagicMock) -> None:
    resource = "TCPIP0::supply.local::inst0::INSTR"
    InstroPSU(
        config={
            "device": {"name": "supply"},
            "driver": {
                "name": "SiglentSPD3303",
                "num_channels": 2,
                "visa": {"visa_resource": resource, "visa_backend": "@py", "timeout": {"recv": 5}},
            },
        }
    )
    config = siglent_visa_cls.call_args.args[0]
    assert config.visa_resource == resource
    assert config.terminator.write == "\n"
    assert config.visa_backend == "@py"
    assert config.timeout.recv == 5


@pytest.mark.parametrize("address", ["TCPIP::supply.local", "TCPIP0::supply.local::inst0"])
def test_xe_abbreviated_vxi11_resources(siglent_visa_cls: MagicMock, address: str) -> None:
    SiglentSPD3303(address)
    siglent_visa_cls.assert_called_once_with(VisaConfig(address, terminator=TerminatorConfig(write="\n")))


@pytest.mark.parametrize("address", ["supply_alias", "TCPIP0::host::5025::SOCKET", "TCPIP0::host::hislip0::INSTR"])
def test_other_transports_keep_visa_defaults(siglent_visa_cls: MagicMock, address: str) -> None:
    SiglentSPD3303(address)
    siglent_visa_cls.assert_called_once_with(address)


def test_xe_setpoint_and_error_code(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent_visa.query.side_effect = ["1.00", "0  No Error", "1.00", "+01,Command error"]
    assert siglent.get_voltage_setpoint(1) == 1.0
    with pytest.raises(RuntimeError, match="Command error"):
        siglent.get_voltage_setpoint(1)


def test_siglent_set_voltage_writes_per_channel(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent.set_voltage(2.5, channel=1)

    siglent_visa.write.assert_called_once_with("CH1:VOLT 2.500")
    siglent_visa.query.assert_called_once_with("SYST:ERR?")


def test_siglent_get_voltage_returns_float(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent_visa.query.side_effect = ["3.300", '+0,"No error"']

    assert siglent.get_voltage(channel=2) == pytest.approx(3.3)
    assert siglent_visa.query.call_args_list == [call("MEAS:VOLT? CH2"), call("SYST:ERR?")]


def test_siglent_set_current_limit_writes_per_channel(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent.set_current_limit(0.5, channel=2)

    siglent_visa.write.assert_called_once_with("CH2:CURR 0.500")
    siglent_visa.query.assert_called_once_with("SYST:ERR?")


def test_siglent_get_current_returns_float(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent_visa.query.side_effect = ["0.250", '+0,"No error"']

    assert siglent.get_current(channel=1) == pytest.approx(0.25)
    assert siglent_visa.query.call_args_list == [call("MEAS:CURR? CH1"), call("SYST:ERR?")]


def test_siglent_get_voltage_setpoint_uses_ch_query(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent_visa.query.side_effect = ["25.000", '+0,"No error"']

    assert siglent.get_voltage_setpoint(channel=1) == pytest.approx(25.0)
    assert siglent_visa.query.call_args_list == [call("CH1:VOLT?"), call("SYST:ERR?")]


def test_siglent_get_current_setpoint_uses_ch_query(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent_visa.query.side_effect = ["0.500", '+0,"No error"']

    assert siglent.get_current_setpoint(channel=2) == pytest.approx(0.5)
    assert siglent_visa.query.call_args_list == [call("CH2:CURR?"), call("SYST:ERR?")]


def test_siglent_output_enable_formats_on_per_channel(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent.output_enable(True, channel=2)

    siglent_visa.write.assert_called_once_with("OUTP CH2,ON")
    siglent_visa.query.assert_called_once_with("SYST:ERR?")


def test_siglent_output_enable_formats_off_per_channel(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent.output_enable(False, channel=1)

    siglent_visa.write.assert_called_once_with("OUTP CH1,OFF")
    siglent_visa.query.assert_called_once_with("SYST:ERR?")


def test_siglent_get_output_status_decodes_channel_one_enabled(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    siglent_visa.query.side_effect = ["10", '+0,"No error"']

    assert siglent.get_output_status(channel=1) is True
    assert siglent_visa.query.call_args_list == [call("SYST:STAT?"), call("SYST:ERR?")]


def test_siglent_get_output_status_decodes_channel_two_enabled(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    siglent_visa.query.side_effect = ["20", '+0,"No error"']

    assert siglent.get_output_status(channel=2) is True
    assert siglent_visa.query.call_args_list == [call("SYST:STAT?"), call("SYST:ERR?")]


def test_siglent_get_output_status_decodes_disabled(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent_visa.query.side_effect = ["00", '+0,"No error"']

    assert siglent.get_output_status(channel=1) is False
    assert siglent_visa.query.call_args_list == [call("SYST:STAT?"), call("SYST:ERR?")]


def test_siglent_query_status_decodes_bitmap(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent_visa.query.side_effect = ["35", '+0,"No error"']

    assert siglent.query_status() == {
        "ch1_mode": "CC",
        "ch2_mode": "CV",
        "psu_mode": "INDEPENDENT",
        "ch1_enable": True,
        "ch2_enable": True,
    }


def test_siglent_check_errors_raises_on_nonzero(siglent: SiglentSPD3303, siglent_visa: MagicMock) -> None:
    siglent_visa.query.return_value = '-100,"Command error"'

    with pytest.raises(RuntimeError, match="Siglent PSU reported error"):
        siglent.set_voltage(1.0, channel=1)


def test_siglent_set_voltage_channel_three_unsupported_does_not_send_scpi(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="set_voltage is not supported for channel 3"):
        siglent.set_voltage(2.5, channel=3)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_get_voltage_channel_three_unsupported_does_not_send_scpi(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="get_voltage is not supported for channel 3"):
        siglent.get_voltage(channel=3)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_set_current_limit_channel_three_unsupported_does_not_send_scpi(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="set_current_limit is not supported for channel 3"):
        siglent.set_current_limit(0.5, channel=3)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_get_current_channel_three_unsupported_does_not_send_scpi(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="get_current is not supported for channel 3"):
        siglent.get_current(channel=3)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_get_voltage_setpoint_channel_three_unsupported_does_not_send_scpi(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="get_voltage_setpoint is not supported for channel 3"):
        siglent.get_voltage_setpoint(channel=3)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_get_current_setpoint_channel_three_unsupported_does_not_send_scpi(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="get_current_setpoint is not supported for channel 3"):
        siglent.get_current_setpoint(channel=3)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_output_enable_channel_three_unsupported_does_not_send_scpi(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="output_enable is not supported for channel 3"):
        siglent.output_enable(True, channel=3)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_get_output_status_channel_three_unsupported_does_not_send_scpi(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="get_output_status is not supported for channel 3"):
        siglent.get_output_status(channel=3)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_set_overvoltage_protection_level_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="set_overvoltage_protection_level is not supported"):
        siglent.set_overvoltage_protection_level(12.0, channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_get_overvoltage_protection_level_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="get_overvoltage_protection_level is not supported"):
        siglent.get_overvoltage_protection_level(channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_set_overvoltage_protection_enabled_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="set_overvoltage_protection_enabled is not supported"):
        siglent.set_overvoltage_protection_enabled(True, channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_get_overvoltage_protection_enabled_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="get_overvoltage_protection_enabled is not supported"):
        siglent.get_overvoltage_protection_enabled(channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_set_overvoltage_protection_delay_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="set_overvoltage_protection_delay is not supported"):
        siglent.set_overvoltage_protection_delay(0.25, channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_get_overvoltage_protection_delay_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="get_overvoltage_protection_delay is not supported"):
        siglent.get_overvoltage_protection_delay(channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_set_overcurrent_protection_level_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="set_overcurrent_protection_level is not supported"):
        siglent.set_overcurrent_protection_level(1.0, channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_get_overcurrent_protection_level_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="get_overcurrent_protection_level is not supported"):
        siglent.get_overcurrent_protection_level(channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_set_overcurrent_protection_enabled_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="set_overcurrent_protection_enabled is not supported"):
        siglent.set_overcurrent_protection_enabled(True, channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_get_overcurrent_protection_enabled_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="get_overcurrent_protection_enabled is not supported"):
        siglent.get_overcurrent_protection_enabled(channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


@pytest.mark.parametrize(
    "method_name",
    [
        "clear_protection",
        "get_overvoltage_protection_tripped",
        "get_overcurrent_protection_tripped",
    ],
)
def test_siglent_protection_trip_methods_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
    method_name: str,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match=f"{method_name} is not supported"):
        getattr(siglent, method_name)(channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_set_remote_sense_enabled_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="set_remote_sense_enabled is not supported"):
        siglent.set_remote_sense_enabled(True, channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()


def test_siglent_get_remote_sense_enabled_unsupported(
    siglent: SiglentSPD3303,
    siglent_visa: MagicMock,
) -> None:
    with pytest.raises(FeatureNotSupportedError, match="get_remote_sense_enabled is not supported"):
        siglent.get_remote_sense_enabled(channel=1)

    siglent_visa.write.assert_not_called()
    siglent_visa.query.assert_not_called()
