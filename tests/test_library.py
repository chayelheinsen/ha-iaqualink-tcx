"""Sanity checks against the installed iaqualink 0.8.0 library."""

from __future__ import annotations

from importlib.metadata import version

from iaqualink.device import AqualinkClimate, AqualinkFan, AqualinkNumber
from iaqualink.system import SystemStatus, UnsupportedSystem
from iaqualink.systems.tcx.device import (
    TcxClimate,
    TcxFilterPump,
    TcxVariableSpeedPump,
    TcxWaterSensor,
)
from iaqualink.systems.tcx.system import TcxSystem


def test_iaqualink_version_and_tcx_support() -> None:
    """The pinned library is 0.8.0 and registers the TCX system type."""
    assert version("iaqualink") == "0.8.0"
    assert "tcx" in TcxSystem.subclasses
    assert TcxSystem.NAME == "tcx"
    assert hasattr(TcxSystem, "refresh")
    assert SystemStatus.ONLINE
    assert UnsupportedSystem is not None
    assert issubclass(TcxFilterPump, object)
    assert issubclass(TcxVariableSpeedPump, AqualinkFan)
    assert issubclass(TcxClimate, AqualinkClimate)
    assert issubclass(TcxWaterSensor, object)
    assert AqualinkNumber is not None
