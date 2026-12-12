"""Compatibility exports for the canonical ETP data model in ``etp_core``."""

if __package__:
    from .etp_core import (
        BoundingBox,
        EnvironmentalTomographicProfile,
        LandscapeEvolution,
        OccupationPeriod,
        SliceType,
        TerritorialFunction,
        TomographicLayer,
        TomographicSlice,
        VolumetricAnomaly,
    )
else:
    from etp_core import (
        BoundingBox,
        EnvironmentalTomographicProfile,
        LandscapeEvolution,
        OccupationPeriod,
        SliceType,
        TerritorialFunction,
        TomographicLayer,
        TomographicSlice,
        VolumetricAnomaly,
    )

__all__ = [
    "BoundingBox",
    "EnvironmentalTomographicProfile",
    "LandscapeEvolution",
    "OccupationPeriod",
    "SliceType",
    "TerritorialFunction",
    "TomographicLayer",
    "TomographicSlice",
    "VolumetricAnomaly",
]
