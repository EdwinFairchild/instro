"""Wire-level tests for the SDM3055 multimeter."""

import math
from unittest.mock import call, patch

import pytest
from pyvisa.constants import StatusCode
from pyvisa.errors import VisaIOError

from instro.contrib.drivers import SiglentSDM3055
from instro.dmm import InstroDMM, MeasurementFunction
from instro.lib.transports.visa import VisaConfig


@pytest.fixture
def meter():
    with patch("instro.contrib.dmm.drivers.siglent_sdm3055.VisaDriver", autospec=True) as factory:
        resource = VisaConfig("TCPIP0::meter::inst0::INSTR")
        driver = SiglentSDM3055(resource)
        factory.assert_called_once_with(resource)
        yield driver, factory.return_value


@pytest.mark.parametrize(
    ("function", "token"),
    [
        (MeasurementFunction.DC_VOLTAGE, "VOLT:DC"),
        (MeasurementFunction.AC_VOLTAGE, "VOLT:AC"),
        (MeasurementFunction.DC_CURRENT, "CURR:DC"),
        (MeasurementFunction.AC_CURRENT, "CURR:AC"),
        (MeasurementFunction.TWO_WIRE_RESISTANCE, "RES"),
        (MeasurementFunction.FOUR_WIRE_RESISTANCE, "FRES"),
    ],
)
def test_read_with_configured_range(meter, function, token):
    driver, visa = meter
    visa.query.side_effect = lambda cmd: {"READ?": "+1.25000000E-02", "SYST:ERR?": "+0, No error"}[cmd]
    with InstroDMM("meter", driver=driver) as dmm:
        dmm.set_measurement_function(function)
        dmm.set_range(2)
        assert dmm.read().latest == pytest.approx(0.0125)
        dmm.set_range(None)
    assert visa.write.call_args_list == [
        call(f'FUNC "{token}"'),
        call(f"{token}:RANG 2"),
        call(f'FUNC "{token}"'),
        call(f"{token}:RANG:AUTO ON"),
    ]
    visa.open.assert_called_once()
    visa.close.assert_called_once()


def test_open_circuit_and_scpi_error(meter):
    driver, visa = meter
    visa.query.side_effect = ["+0, No error", "+9.90000000E+37", "+0, No error"]
    assert math.isnan(driver.measure_resistance())
    visa.query.side_effect = ['-222, "Data out of range"']
    with pytest.raises(RuntimeError, match="-222"):
        driver.measure_dc_voltage()
    assert visa.query.call_args_list.count(call("READ?")) == 1


def test_error_after_read(meter):
    driver, visa = meter
    visa.query.side_effect = ["+0, No error", "1.0", '-222, "Data out of range"']
    with pytest.raises(RuntimeError, match="-222"):
        driver.measure_dc_voltage()


def test_multi_sample_reply(meter):
    driver, visa = meter
    visa.query.side_effect = ["+0, No error", "1.0,1.1", "+0, No error"]
    with pytest.raises(ValueError, match="multiple readings"):
        driver.measure_dc_voltage()


def test_timeout_discards_late_reply_before_retry(meter):
    driver, visa = meter
    replies = iter(
        ["+0, No error", VisaIOError(StatusCode.error_timeout), "1.0", "+0, No error", "2.0", "+0, No error"]
    )

    def query(command):
        reply = next(replies)
        if isinstance(reply, VisaIOError):
            raise reply
        return reply

    visa.query.side_effect = query
    visa.clear.side_effect = lambda: next(replies)
    with pytest.raises(VisaIOError):
        driver.measure_dc_voltage()
    visa.clear.assert_called_once_with()
    assert driver.measure_dc_voltage() == 2.0


def test_integration_time(meter):
    driver, visa = meter
    visa.query.return_value = "+0, No error"
    driver.set_four_wire_resistance_nplc(0.3)
    visa.write.assert_called_once_with("FRES:NPLC 0.3")
    with pytest.raises(ValueError, match="0.3, 1, or 10"):
        driver.set_dc_voltage_nplc(0.5)
    visa.write.assert_called_once()
