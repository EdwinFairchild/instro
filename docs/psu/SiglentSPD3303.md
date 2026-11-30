---
orphan: true
card: Siglent SPD3303
image: SiglentSPD3303.png
---

# SiglentSPD3303

{.lead}
Control the Siglent SPD3303 power supply from Python through [`InstroPSU`](/psu.md).

![Siglent SPD3303](SiglentSPD3303.png){.driver-image}

The {py:obj}`SiglentSPD3303 <instro.psu.drivers.siglent_spd3303.SiglentSPD3303>` provides a driver that can be used to instantiate an [InstroPSU](/psu.md).

## Creating an [`InstroPSU`](/psu.md) with {py:obj}`SiglentSPD3303 <instro.psu.drivers.siglent_spd3303.SiglentSPD3303>`

```python
from instro import InstroPSU
from instro.drivers import SiglentSPD3303

psu = InstroPSU(
    name="myPSU",
    driver=SiglentSPD3303(visa_resource="USB0::0xF4EC::0x1430::SPD3XJGQ806726::INSTR"),
    num_channels=2,
)
```

Parameters and methods specific to {py:obj}`SiglentSPD3303 <instro.psu.drivers.siglent_spd3303.SiglentSPD3303>` can be found in the [Reference](/ref/index.md).

For an SPD3303X-E on Ethernet, use `SiglentSPD3303("TCPIP0::supply.local::inst0::INSTR")`
with the supply's address and `num_channels=2`. CH1 and CH2 are programmable. CH3 uses
the front-panel selector. The driver uses LF for VXI-11 commands when the VISA write
terminator has its default value. This also applies to JSON configurations.

On the X-E, setting voltage or current and enabling an output select that channel on
the front panel. The driver confirms the selection before sending the command.
