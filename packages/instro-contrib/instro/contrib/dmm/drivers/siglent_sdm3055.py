"""Siglent SDM3055 digital multimeter driver."""

from __future__ import annotations

import math

from pyvisa.constants import StatusCode
from pyvisa.errors import VisaIOError

from instro.dmm import DMMDriverBase
from instro.dmm.types import MeasurementFunction
from instro.lib.transports.visa import VisaConfig, VisaDriver

_FUNCTIONS = {
    MeasurementFunction.DC_VOLTAGE: "VOLT:DC",
    MeasurementFunction.AC_VOLTAGE: "VOLT:AC",
    MeasurementFunction.DC_CURRENT: "CURR:DC",
    MeasurementFunction.AC_CURRENT: "CURR:AC",
    MeasurementFunction.TWO_WIRE_RESISTANCE: "RES",
    MeasurementFunction.FOUR_WIRE_RESISTANCE: "FRES",
}


class SiglentSDM3055(DMMDriverBase):
    """Measure voltage, current, and resistance on a Siglent SDM3055.

    For scalar reads, use immediate triggering with one trigger and one sample.
    An overload indication from the meter is returned as NaN.
    """

    def __init__(self, visa_resource: str | VisaConfig) -> None:
        """Connect through VISA, for example ``SiglentSDM3055("TCPIP0::meter.local::inst0::INSTR")``."""
        self._visa = VisaDriver(visa_resource)

    def open(self) -> None:
        self._visa.open()

    def close(self) -> None:
        self._visa.close()

    def _query(self, command: str) -> str:
        try:
            return self._visa.query(command)
        except VisaIOError as exc:
            if exc.error_code == StatusCode.error_timeout:
                # Discard the pending reply before another caller acquires the VISA lock.
                self._visa.clear()
            raise

    def _check_errors(self) -> None:
        reply = self._query("SYST:ERR?").strip()
        if reply.partition(",")[0].strip() not in ("0", "+0"):
            raise RuntimeError(f"Siglent SDM3055 reported error: {reply}")

    def _write_checked(self, command: str) -> None:
        with self._visa.lock():
            self._visa.write(command)
            self._check_errors()

    def set_measurement_function(self, function: MeasurementFunction) -> None:
        self._write_checked(f'FUNC "{_FUNCTIONS[function]}"')

    def _measure(self, function: MeasurementFunction) -> float:
        # FUNC preserves per-function settings. MEAS? resets the range and trigger configuration.
        with self._visa.lock():
            self.set_measurement_function(function)
            reply = self._query("READ?")
            self._check_errors()
            if "," in reply:
                raise ValueError("SDM3055 returned multiple readings. Set trigger count and sample count to 1.")
            value = float(reply)
            return math.nan if abs(value) == 9.9e37 else value

    def measure_dc_voltage(self) -> float:
        return self._measure(MeasurementFunction.DC_VOLTAGE)

    def measure_ac_voltage(self) -> float:
        return self._measure(MeasurementFunction.AC_VOLTAGE)

    def measure_dc_current(self) -> float:
        return self._measure(MeasurementFunction.DC_CURRENT)

    def measure_ac_current(self) -> float:
        return self._measure(MeasurementFunction.AC_CURRENT)

    def measure_resistance(self) -> float:
        return self._measure(MeasurementFunction.TWO_WIRE_RESISTANCE)

    def measure_four_wire_resistance(self) -> float:
        return self._measure(MeasurementFunction.FOUR_WIRE_RESISTANCE)

    def _set_range(self, function: str, value: float | None) -> None:
        if value is None:
            self._write_checked(f"{function}:RANG:AUTO ON")
        elif math.isfinite(value) and value > 0:
            self._write_checked(f"{function}:RANG {value:g}")
        else:
            raise ValueError("Range must be a positive finite value or None for autorange")

    def set_dc_voltage_range(self, value: float | None) -> None:
        self._set_range("VOLT:DC", value)

    def set_ac_voltage_range(self, value: float | None) -> None:
        self._set_range("VOLT:AC", value)

    def set_dc_current_range(self, value: float | None) -> None:
        self._set_range("CURR:DC", value)

    def set_ac_current_range(self, value: float | None) -> None:
        self._set_range("CURR:AC", value)

    def set_two_wire_resistance_range(self, value: float | None) -> None:
        self._set_range("RES", value)

    def set_four_wire_resistance_range(self, value: float | None) -> None:
        self._set_range("FRES", value)

    def _set_nplc(self, function: str, nplc: float) -> None:
        if nplc not in (0.3, 1, 10):
            raise ValueError("SDM3055 integration time must be 0.3, 1, or 10 power-line cycles")
        self._write_checked(f"{function}:NPLC {nplc:g}")

    def set_dc_voltage_nplc(self, nplc: float) -> None:
        self._set_nplc("VOLT:DC", nplc)

    def set_dc_current_nplc(self, nplc: float) -> None:
        self._set_nplc("CURR:DC", nplc)

    def set_two_wire_resistance_nplc(self, nplc: float) -> None:
        self._set_nplc("RES", nplc)

    def set_four_wire_resistance_nplc(self, nplc: float) -> None:
        self._set_nplc("FRES", nplc)
