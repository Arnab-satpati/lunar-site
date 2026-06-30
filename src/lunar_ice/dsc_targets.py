"""Known Doubly Shadowed Crater (DSC) database for the lunar south pole.

These DSCs have been identified by planetary radar missions and are
micro-cold traps permanently insulated to ~25 Kelvin.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DSCTarget:
    """A known Doubly Shadowed Crater target."""
    dsc_id: str
    region: str
    lat: float   # negative for south
    lon: float   # positive for east, negative for west
    priority: str  # 'primary', 'secondary', 'tertiary'
    notes: str
    diameter_km: float = 0.0  # approximate


# ── Known DSCs at the lunar south pole ──────────────────────────────────────
# Source: Planetary radar missions (O'Brien & Byrne 2022, others)

KNOWN_DSCS: list[DSCTarget] = [
    # Faustini Crater DSCs (highest priority globally — strongest ice signatures)
    DSCTarget("F1", "Faustini", -87.436, 80.655, "primary",
              "Highest-priority DSC. Distinct lobate-rim, clean subsurface water ice.",
              diameter_km=1.2),
    DSCTarget("F2", "Faustini", -87.391, 81.204, "secondary",
              "Faustini floor DSC.", diameter_km=0.8),
    DSCTarget("F3", "Faustini", -87.524, 79.952, "secondary",
              "Partial lobate debris-sheet pattern.", diameter_km=1.0),
    DSCTarget("F4", "Faustini", -87.211, 82.103, "tertiary",
              "Faustini floor DSC.", diameter_km=0.6),

    # Haworth Crater DSCs (in DFSAR coverage)
    DSCTarget("H1", "Haworth", -87.312, -5.201, "primary",
              "No boulder block fields — clean floor for drilling.", diameter_km=1.5),
    DSCTarget("H2", "Haworth", -87.453, -6.155, "secondary",
              "Deep, well-protected interior.", diameter_km=1.0),
    DSCTarget("H3", "Haworth", -87.120, -4.802, "secondary",
              "Localized impact melt sheets.", diameter_km=0.8),

    # Shoemaker Crater DSCs (deepest south)
    DSCTarget("S1", "Shoemaker", -88.155, 45.204, "secondary",
              "Degraded, shallow slopes 13-16 deg.", diameter_km=2.0),
    DSCTarget("S2", "Shoemaker", -88.310, 44.101, "tertiary",
              "Shoemaker complex DSC.", diameter_km=1.5),
]


def get_dsc_by_id(dsc_id: str) -> DSCTarget | None:
    """Look up a DSC by its ID (e.g., 'H1', 'F1')."""
    for dsc in KNOWN_DSCS:
        if dsc.dsc_id.upper() == dsc_id.upper():
            return dsc
    return None


def get_dscs_in_bounds(
    lat_min: float, lat_max: float,
    lon_min: float, lon_max: float,
) -> list[DSCTarget]:
    """Find all known DSCs within geographic bounds."""
    results = []
    for dsc in KNOWN_DSCS:
        if lat_min <= dsc.lat <= lat_max and lon_min <= dsc.lon <= lon_max:
            results.append(dsc)
    return results


def get_primary_dscs() -> list[DSCTarget]:
    """Return all primary-priority DSCs."""
    return [d for d in KNOWN_DSCS if d.priority == "primary"]
