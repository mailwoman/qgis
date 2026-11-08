# SPDX-License-Identifier: GPL-2.0-or-later
"""Flatten Mailwoman API answers into attribute values.

This module does not import QGIS. The Processing algorithms turn each ``FieldSpec``
into a ``QgsField`` and each row dict into feature attributes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

#: The credit the OSM Foundation's Geocoding Guideline asks for when a result comes from OSM data.
OPENSTREETMAP_CREDIT = "© OpenStreetMap contributors, ODbL 1.0, https://www.openstreetmap.org/copyright"

#: Resolution tiers, finest first, as ``GeocodeResult.resolution_tier`` reports them.
RESOLUTION_TIERS = ("address_point", "interpolated", "venue", "plus_code", "street", "postcode", "admin")


@dataclass(frozen=True)
class FieldSpec:
    name: str
    kind: str  # "string", "double" or "int"
    comment: str


#: Fields the geocode algorithm adds to each output feature, prefixed with ``mw_``.
GEOCODE_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("mw_status", "string", "ok, no_match or error"),
    FieldSpec("mw_lat", "double", "Latitude (WGS 84)"),
    FieldSpec("mw_lon", "double", "Longitude (WGS 84)"),
    FieldSpec("mw_tier", "string", "Resolution tier: address_point, interpolated, street, postcode, admin, venue or plus_code"),
    FieldSpec("mw_epistemic", "string", "What may be claimed about the coordinate, e.g. designated or observed"),
    FieldSpec("mw_uncert_m", "double", "Uncertainty radius in metres, when the tier reports one"),
    FieldSpec("mw_house", "string", "House number"),
    FieldSpec("mw_street", "string", "Street"),
    FieldSpec("mw_unit", "string", "Unit"),
    FieldSpec("mw_venue", "string", "Venue"),
    FieldSpec("mw_locality", "string", "Locality"),
    FieldSpec("mw_region", "string", "Region"),
    FieldSpec("mw_postcode", "string", "Postcode"),
    FieldSpec("mw_country", "string", "Country code"),
    FieldSpec("mw_source", "string", "Register row that supplied the coordinate, e.g. openstreetmap:nz"),
    FieldSpec("mw_release", "string", "Data release of that register row"),
    FieldSpec("mw_credit", "string", "Attribution required for this result, if any"),
    FieldSpec("mw_error", "string", "Error message for this row, if any"),
)

#: Component tags the parse algorithm writes as columns, in this order.
#: Other tags of Mailwoman's schema (``cedex``, ``prefecture``, ``block`` and so on) go to ``mw_other``.
PARSE_TAGS: tuple[str, ...] = (
    "venue",
    "unit",
    "house_number",
    "street_prefix",
    "street",
    "street_suffix",
    "intersection_a",
    "intersection_b",
    "po_box",
    "dependent_locality",
    "locality",
    "subregion",
    "region",
    "postcode",
    "country",
)

PARSE_FIELDS: tuple[FieldSpec, ...] = tuple(
    FieldSpec(f"mw_{tag}", "string", f"Parsed {tag.replace('_', ' ')}") for tag in PARSE_TAGS
) + (FieldSpec("mw_other", "string", "Other parsed components, as tag=value; ..."),)


def _str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def is_openstreetmap_source(source: str | None) -> bool:
    """Whether a coordinate source stamp names an OpenStreetMap-derived row."""
    return isinstance(source, str) and source.startswith("openstreetmap:")


def geocode_attributes(result: Mapping[str, Any] | None, error: str | None = None) -> dict[str, Any]:
    """Map one ``GeocodeResult`` (or a row error) onto ``GEOCODE_FIELDS``."""
    row: dict[str, Any] = {spec.name: None for spec in GEOCODE_FIELDS}
    if error is not None or result is None:
        row["mw_status"] = "error"
        row["mw_error"] = error or "No result"
        return row

    lat = _float(result.get("lat"))
    lon = _float(result.get("lon"))
    row["mw_status"] = "ok" if lat is not None and lon is not None else "no_match"
    row["mw_lat"] = lat
    row["mw_lon"] = lon
    row["mw_tier"] = _str(result.get("resolution_tier"))
    row["mw_epistemic"] = _str(result.get("epistemic_status"))
    row["mw_uncert_m"] = _float(result.get("uncertainty_m"))
    row["mw_house"] = _str(result.get("house_number"))
    row["mw_street"] = _str(result.get("street"))
    row["mw_unit"] = _str(result.get("unit"))
    row["mw_venue"] = _str(result.get("venue"))
    row["mw_locality"] = _str(result.get("locality"))
    row["mw_region"] = _str(result.get("region"))
    row["mw_postcode"] = _str(result.get("postcode"))
    row["mw_country"] = _str(result.get("countryCode"))

    coordinate_source = result.get("coordinate_source")
    if isinstance(coordinate_source, Mapping):
        row["mw_source"] = _str(coordinate_source.get("source"))
        row["mw_release"] = _str(coordinate_source.get("release"))
    if is_openstreetmap_source(row["mw_source"]):
        row["mw_credit"] = OPENSTREETMAP_CREDIT
    return row


def parse_attributes(response: Mapping[str, Any] | None, error: str | None = None) -> dict[str, Any]:
    """Map one ``/v1/parse`` answer onto ``PARSE_FIELDS``.

    The first value of each known tag gets its own column. Repeated tags and tags
    without a column go to ``mw_other``.
    """
    row: dict[str, Any] = {spec.name: None for spec in PARSE_FIELDS}
    if error is not None or response is None:
        row["mw_other"] = f"error={error or 'No result'}"
        return row

    other: list[str] = []
    for component in response.get("components") or []:
        if not isinstance(component, Mapping):
            continue
        tag = _str(component.get("tag"))
        value = _str(component.get("value"))
        if not tag or value is None:
            continue
        column = f"mw_{tag}"
        if tag in PARSE_TAGS and row.get(column) is None:
            row[column] = value
        else:
            other.append(f"{tag}={value}")
    row["mw_other"] = "; ".join(other) or None
    return row
