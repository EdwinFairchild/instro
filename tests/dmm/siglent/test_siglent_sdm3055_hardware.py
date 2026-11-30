"""Exercise an unconnected SDM3055 on immediate trigger and one sample per reading.

Set INSTRO_SDM3055_RESOURCE to the meter's VISA address. Disconnect test leads before running.
"""

import math
import os

import pytest

from instro.contrib.drivers import SiglentSDM3055
from instro.dmm import InstroDMM, MeasurementFunction
from instro.lib.transports.visa import VisaDriver

pytestmark = pytest.mark.hardware


@pytest.fixture(scope="module")
def bench():
    resource = os.environ.get("INSTRO_SDM3055_RESOURCE")
    if not resource:
        pytest.skip("Set INSTRO_SDM3055_RESOURCE for an unloaded SDM3055")
    wire = VisaDriver(resource)
    wire.open()
    try:
        assert wire.query("*IDN?").split(",")[1].strip() == "SDM3055"
        assert wire.query("TRIG:SOUR?").strip() == "IMM"
        assert int(wire.query("SAMP:COUN?")) == int(wire.query("TRIG:COUN?")) == 1
        function = wire.query("FUNC?").strip()
        with InstroDMM("meter", driver=SiglentSDM3055(resource), publishers=None) as dmm:
            try:
                yield dmm, wire
            finally:
                wire.write(f"FUNC {function}")
                assert wire.query("FUNC?").strip() == function
    finally:
        wire.close()


@pytest.mark.parametrize(
    ("function", "root", "selected", "test_range", "has_nplc"),
    [
        (MeasurementFunction.DC_VOLTAGE, "VOLT:DC", "VOLT", 2, True),
        (MeasurementFunction.AC_VOLTAGE, "VOLT:AC", "VOLT:AC", 2, False),
        (MeasurementFunction.DC_CURRENT, "CURR:DC", "CURR", 0.02, True),
        (MeasurementFunction.AC_CURRENT, "CURR:AC", "CURR:AC", 0.02, False),
        (MeasurementFunction.TWO_WIRE_RESISTANCE, "RES", "RES", 2000, True),
        (MeasurementFunction.FOUR_WIRE_RESISTANCE, "FRES", "FRES", 2000, True),
    ],
)
def test_unloaded_read_and_settings(bench, function, root, selected, test_range, has_nplc):
    dmm, wire = bench
    dmm.set_measurement_function(function)
    assert wire.query("FUNC?").strip().strip('"') == selected
    original_auto = int(wire.query(f"{root}:RANG:AUTO?"))
    original_range = float(wire.query(f"{root}:RANG?"))
    original_nplc = float(wire.query(f"{root}:NPLC?")) if has_nplc else None
    try:
        dmm.set_range(test_range)
        if has_nplc:
            dmm.set_aperture_nplc(1)
        value = float(dmm.read().latest)
        # Floating inputs provide no calibrated reference. An open resistance range can overload.
        assert (math.isfinite(value) and abs(value) < 9.9e37) or (root in ("RES", "FRES") and math.isnan(value))
        assert int(wire.query(f"{root}:RANG:AUTO?")) == 0
        assert float(wire.query(f"{root}:RANG?")) == pytest.approx(test_range)
        if has_nplc:
            assert float(wire.query(f"{root}:NPLC?")) == pytest.approx(1)
        dmm.set_range(None)
        assert int(wire.query(f"{root}:RANG:AUTO?")) == 1
    finally:
        try:
            if original_nplc is not None:
                dmm.set_aperture_nplc(original_nplc)
        finally:
            dmm.set_range(None if original_auto else original_range)


if __name__ == "__main__":
    raise SystemExit(pytest.main(["-m", "hardware", "-q", __file__]))
