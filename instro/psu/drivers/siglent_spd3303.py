"""Siglent SPD3303-series PSU driver."""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace

from pyvisa.constants import StatusCode
from pyvisa.errors import VisaIOError
from pyvisa.rname import InvalidResourceName, ResourceName, TCPIPInstr

from instro.lib.exceptions import FeatureNotSupportedError
from instro.lib.transports.visa import TerminatorConfig, VisaConfig, VisaDriver
from instro.psu import PSUDriverBase


class SiglentSPD3303(PSUDriverBase):
    """Siglent SPD3303-series PSU."""

    def __init__(self, visa_resource: str | VisaConfig) -> None:
        # The X-E returns an empty VXI-11 reply when commands end in CRLF.
        config = VisaConfig(visa_resource) if isinstance(visa_resource, str) else visa_resource
        if config.terminator.write == TerminatorConfig().write and _is_vxi11(config.visa_resource):
            visa_resource = replace(config, terminator=replace(config.terminator, write="\n"))
        self._visa = VisaDriver(visa_resource)
        self._timeout_ms = config.timeout.recv * 1000
        self._select_before_programming: bool | None = None

    def open(self) -> None:
        with self._visa.lock():
            if self._select_before_programming is not None:
                return
            self._visa.open()
            try:
                identity = self._visa.query("*IDN?")
                model = identity.partition(",")[2].partition(",")[0].strip().upper()
                if not model.startswith("SPD3303"):
                    raise RuntimeError(f"Expected an SPD3303-series supply, received {identity!r}")
                self._select_before_programming = model == "SPD3303X-E"
            except Exception:
                self._visa.close()
                raise

    def close(self) -> None:
        with self._visa.lock():
            self._select_before_programming = None
            self._visa.close()

    def set_voltage(self, voltage: float, channel: int) -> None:
        _require_programmable_channel("set_voltage", channel)
        self._write_checked(f"CH{channel}:VOLT {voltage:.3f}", select_channel=channel)

    def get_voltage(self, channel: int) -> float:
        _require_programmable_channel("get_voltage", channel)
        return self._query_checked_float(f"MEAS:VOLT? CH{channel}")

    def set_current_limit(self, current_limit: float, channel: int) -> None:
        _require_programmable_channel("set_current_limit", channel)
        self._write_checked(f"CH{channel}:CURR {current_limit:.3f}", select_channel=channel)

    def get_current(self, channel: int) -> float:
        _require_programmable_channel("get_current", channel)
        return self._query_checked_float(f"MEAS:CURR? CH{channel}")

    def get_voltage_setpoint(self, channel: int) -> float:
        _require_programmable_channel("get_voltage_setpoint", channel)
        return self._query_checked_float(f"CH{channel}:VOLT?")

    def get_current_setpoint(self, channel: int) -> float:
        _require_programmable_channel("get_current_setpoint", channel)
        return self._query_checked_float(f"CH{channel}:CURR?")

    def output_enable(self, enable: bool, channel: int) -> None:
        _require_programmable_channel("output_enable", channel)
        cmd = f"OUTP CH{channel},ON" if enable else f"OUTP CH{channel},OFF"
        self._write_checked(cmd, select_channel=channel if enable else None)

    def get_output_status(self, channel: int) -> bool:
        _require_programmable_channel("get_output_status", channel)
        return bool(self.query_status()[f"ch{channel}_enable"])

    # OCP exists as a front-panel mode, but the published SCPI table has no OVP, OCP, or remote-sense commands.
    def set_overvoltage_protection_level(self, voltage: float, channel: int) -> None:
        raise FeatureNotSupportedError(
            "set_overvoltage_protection_level is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def get_overvoltage_protection_level(self, channel: int) -> float:
        raise FeatureNotSupportedError(
            "get_overvoltage_protection_level is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def set_overvoltage_protection_enabled(self, enabled: bool, channel: int) -> None:
        raise FeatureNotSupportedError(
            "set_overvoltage_protection_enabled is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def get_overvoltage_protection_enabled(self, channel: int) -> bool:
        raise FeatureNotSupportedError(
            "get_overvoltage_protection_enabled is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def set_overvoltage_protection_delay(self, delay: float, channel: int) -> None:
        raise FeatureNotSupportedError(
            "set_overvoltage_protection_delay is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def get_overvoltage_protection_delay(self, channel: int) -> float:
        raise FeatureNotSupportedError(
            "get_overvoltage_protection_delay is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def set_overcurrent_protection_level(self, current: float, channel: int) -> None:
        raise FeatureNotSupportedError(
            "set_overcurrent_protection_level is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def get_overcurrent_protection_level(self, channel: int) -> float:
        raise FeatureNotSupportedError(
            "get_overcurrent_protection_level is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def set_overcurrent_protection_enabled(self, enabled: bool, channel: int) -> None:
        raise FeatureNotSupportedError(
            "set_overcurrent_protection_enabled is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def get_overcurrent_protection_enabled(self, channel: int) -> bool:
        raise FeatureNotSupportedError(
            "get_overcurrent_protection_enabled is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def clear_protection(self, channel: int) -> None:
        raise FeatureNotSupportedError(
            "clear_protection is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def get_overvoltage_protection_tripped(self, channel: int) -> bool:
        raise FeatureNotSupportedError(
            "get_overvoltage_protection_tripped is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def get_overcurrent_protection_tripped(self, channel: int) -> bool:
        raise FeatureNotSupportedError(
            "get_overcurrent_protection_tripped is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def set_remote_sense_enabled(self, enabled: bool, channel: int) -> None:
        raise FeatureNotSupportedError(
            "set_remote_sense_enabled is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def get_remote_sense_enabled(self, channel: int) -> bool:
        raise FeatureNotSupportedError(
            "get_remote_sense_enabled is not supported by SiglentSPD3303; "
            "the published SPD3303X/X-E SCPI command list does not define OVP, OCP, or remote-sense commands"
        )

    def query_status(self) -> dict:
        """Query the status of the PSU (per-channel mode/enable + tracking mode)."""
        with self._visa.lock():
            resp = self._visa.query("SYST:STAT?")
            self._check_errors()
        return self._decode_status(int(resp, 16))

    def _decode_status(self, value: int) -> dict:
        return {
            "ch1_mode": "CC" if bool(value & 1) else "CV",
            "ch2_mode": "CC" if bool(value & 2) else "CV",
            "psu_mode": _psu_mode_to_str((value >> 2) & 3),
            "ch1_enable": bool(value & 16),
            "ch2_enable": bool(value & 32),
        }

    def _select_channel(self, channel: int) -> None:
        # An inactive X-E channel can echo the new setpoint but output its old voltage.
        target = f"CH{channel}"
        deadline = time.monotonic() + 2.0

        @contextmanager
        def selection_io() -> Iterator[None]:
            remaining_ms = int((deadline - time.monotonic()) * 1000)
            if remaining_ms <= 0:
                raise TimeoutError(f"SPD3303X-E did not select {target}")
            with self._visa.temporary_timeout(min(self._timeout_ms, remaining_ms)):
                try:
                    yield
                except VisaIOError as exc:
                    if exc.error_code == StatusCode.error_timeout:
                        self._visa.clear()
                    raise
            if time.monotonic() >= deadline:
                raise TimeoutError(f"SPD3303X-E did not select {target}")

        while True:
            with selection_io():
                if self._visa.query("INST?").strip() == target:
                    return
            with selection_io():
                self._visa.write(f"INST {target}")
            with selection_io():
                self._check_errors()
            time.sleep(max(0.0, min(0.15, deadline - time.monotonic())))

    def _write_checked(self, command: str, *, select_channel: int | None = None) -> None:
        with self._visa.lock():
            if select_channel is not None and self._select_before_programming:
                self._select_channel(select_channel)
            self._visa.write(command)
            self._check_errors()

    def _query_checked_float(self, command: str) -> float:
        with self._visa.lock():
            value = self._visa.query(command)
            self._check_errors()
            return float(value)

    def _check_errors(self) -> None:
        err = self._visa.query("SYST:ERR?")
        fields = err.replace(",", " ", 1).split(maxsplit=1)
        if not fields or fields[0] not in ("0", "+0"):
            raise RuntimeError(f"Siglent PSU reported error: {err}")


def _is_vxi11(address: str) -> bool:
    try:
        parsed = ResourceName.from_string(address)
    except InvalidResourceName:
        # VISA aliases are resolved by the backend when the session opens.
        return False
    return isinstance(parsed, TCPIPInstr) and not parsed.lan_device_name.lower().startswith("hislip")


def _psu_mode_to_str(mode: int) -> str:
    match mode:
        case 1:
            return "INDEPENDENT"
        case 2:
            return "PARALLEL"
        case 3:
            return "SERIES"
        case _:
            return "UNDEFINED"


def _require_programmable_channel(method_name: str, channel: int) -> None:
    if channel in (1, 2):
        return
    if channel == 3:
        raise FeatureNotSupportedError(
            f"{method_name} is not supported for channel 3 by SiglentSPD3303; "
            "the SPD3303X/X-E channel 3 output is selectable via front panel switch and does not expose a programming interface"
        )
    raise ValueError("SiglentSPD3303 channel must be 1, 2, or 3")
