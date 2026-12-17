# SPDX-License-Identifier: GPL-2.0-or-later
"""Flatten Mailwoman API answers into GIS attribute rows.

This module does not import QGIS or PyQt. Processing algorithms convert each
``FieldSpec`` into a ``QgsField`` via ``fields.py`` and map API payloads to
row dictionaries using the functions below.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

#: Attribution required when a coordinate originates from OpenStreetMap data.
OPENSTREETMAP_CREDIT = "© OpenStreetMap contributors, ODbL 1.0, https://www.openstreetmap.org/copyright"

#: Resolution tiers, finest first, as reported in ``GeocodeResult.resolution_tier``.
RESOLUTION_TIERS = (
    "address_point",
    "interpolated",
    "intersection",
    "venue",
    "plus_code",
    "digipin",
    "spatial_id",
    "h3",
    "geohash",
    "coordinate",
    "street",
    "postcode",
    "admin",
)


@dataclass(frozen=True)
class FieldSpec:
    name: str
    kind: str  # "string", "double", or "int"
    comment: str


#: Core output columns added by ``GeocodeAlgorithm``.
GEOCODE_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("mw_status", "string", "ok, no_match, or error"),
    FieldSpec("mw_lat", "double", "Latitude (WGS 84)"),
    FieldSpec("mw_lon", "double", "Longitude (WGS 84)"),
    FieldSpec("mw_house_number", "string", "House number"),
    FieldSpec("mw_street", "string", "Street"),
    FieldSpec("mw_unit", "string", "Unit"),
    FieldSpec("mw_venue", "string", "Venue"),
    FieldSpec("mw_locality", "string", "Locality"),
    FieldSpec("mw_region", "string", "Region"),
    FieldSpec("mw_postcode", "string", "Postcode"),
    FieldSpec("mw_country", "string", "Country code"),
    FieldSpec(
        "mw_resolution_tier", "string", "Resolution tier (address_point, interpolated, street, postcode, admin, etc.)"
    ),
    FieldSpec(
        "mw_epistemic_status", "string", "Epistemic status of the coordinate (e.g. designated, observed, unresolved)"
    ),
    FieldSpec("mw_uncertainty_m", "double", "Uncertainty radius in metres, when reported"),
    FieldSpec("mw_source", "string", "Register row that supplied the coordinate"),
    FieldSpec("mw_release", "string", "Data release identifier for the coordinate source"),
    FieldSpec("mw_credit", "string", "Required data attribution, if any"),
    FieldSpec("mw_error", "string", "Error message for this row, if any"),
)

#: Optional provenance & QA columns added by ``GeocodeAlgorithm`` when ``INCLUDE_QA_FIELDS`` is enabled.
GEOCODE_QA_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("mw_dependent_locality", "string", "Dependent locality / sublocality"),
    FieldSpec("mw_placement", "string", "Coordinate placement class (rooftop, entrance, parcel, access, unknown)"),
    FieldSpec("mw_kind", "string", "Result kind: address or grid_reference"),
    FieldSpec("mw_altitude_m", "double", "Altitude in metres above the geoid, when reported"),
    FieldSpec("mw_admin_coherence", "string", "Admin hierarchy coherence verdict (region and country)"),
    FieldSpec("mw_corroboration_status", "string", "Cross-source corroboration status, when reported"),
    FieldSpec("mw_corroboration_m", "double", "Distance in metres to corroborating source, when reported"),
    FieldSpec("mw_support_depth", "string", "Declared locale support depth for this country and script"),
)

#: Component tags promoted to dedicated columns by ``ParseAlgorithm``.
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

#: Output columns added by ``ParseAlgorithm``.
PARSE_FIELDS: tuple[FieldSpec, ...] = tuple(
    FieldSpec(f"mw_{tag}", "string", f"Parsed {tag.replace('_', ' ')}") for tag in PARSE_TAGS
) + (
    FieldSpec("mw_other", "string", "Additional parsed components as tag=value; ..."),
    FieldSpec("mw_error", "string", "Error message for this row, if any"),
)

#: Output columns added by ``ReverseGeocodeAlgorithm``.
REVERSE_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("mw_wof_id", "string", "Who's On First ID of the deepest containing place"),
    FieldSpec("mw_place_name", "string", "Deepest containing place name"),
    FieldSpec("mw_placetype", "string", "Deepest containing placetype"),
    FieldSpec("mw_neighbourhood", "string", "Containing neighbourhood"),
    FieldSpec("mw_locality", "string", "Containing locality"),
    FieldSpec("mw_county", "string", "Containing county"),
    FieldSpec("mw_region", "string", "Containing region or state"),
    FieldSpec("mw_country", "string", "Containing country"),
    FieldSpec("mw_containment", "string", "Containment method: polygon or approximate"),
    FieldSpec("mw_distance_km", "double", "Distance in km from query point to deepest place centroid, when reported"),
    FieldSpec("mw_error", "string", "Error message for this row, if any"),
)

#: Output columns added by ``FormatAlgorithm``.
FORMAT_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("mw_formatted", "string", "Country-formatted postal address"),
    FieldSpec("mw_canonical_key", "string", "Canonical deduplication key"),
    FieldSpec("mw_error", "string", "Error message for this row, if any"),
)


def _str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if num == num else None  # reject NaN


def is_openstreetmap_source(source: str | None) -> bool:
    """Whether a coordinate source stamp names an OpenStreetMap-derived row."""
    return isinstance(source, str) and (source == "openstreetmap" or source.startswith("openstreetmap:"))


def _attribution_text(attribution: Any) -> str | None:
    if isinstance(attribution, str):
        return _str(attribution)
    if isinstance(attribution, Mapping):
        text = _str(attribution.get("text")) or _str(attribution.get("credit")) or _str(attribution.get("attribution"))
        if text:
            return text
    return None


def _component_fallback(result: Mapping[str, Any], key: str) -> str | None:
    direct = _str(result.get(key))
    if direct is not None:
        return direct
    components = result.get("components")
    if isinstance(components, Mapping):
        raw = components.get(key)
        if isinstance(raw, list) and raw:
            return _str(raw[0])
        return _str(raw)
    if isinstance(components, list):
        for comp in components:
            if isinstance(comp, Mapping) and comp.get("tag") == key:
                val = _str(comp.get("value"))
                if val is not None:
                    return val
    return None


def _format_admin_coherence(raw: Any) -> str | None:
    if isinstance(raw, str):
        return _str(raw)
    if isinstance(raw, Mapping):
        region = _str(raw.get("region"))
        country = _str(raw.get("country"))
        parts: list[str] = []
        if region:
            parts.append(f"region={region}")
        if country:
            parts.append(f"country={country}")
        return ", ".join(parts) or None
    return None


def geocode_attributes(
    result: Mapping[str, Any] | None,
    error: str | None = None,
    *,
    include_qa: bool = False,
) -> dict[str, Any]:
    """Map one ``GeocodeResult`` (or row error) onto ``GEOCODE_FIELDS`` (plus optional ``GEOCODE_QA_FIELDS``)."""
    specs = GEOCODE_FIELDS + GEOCODE_QA_FIELDS if include_qa else GEOCODE_FIELDS
    row: dict[str, Any] = {spec.name: None for spec in specs}
    if error is not None or result is None:
        row["mw_status"] = "error"
        row["mw_error"] = error or "No result"
        return row

    lat = _float(result.get("lat"))
    lon = _float(result.get("lon"))
    row["mw_status"] = "ok" if lat is not None and lon is not None else "no_match"
    row["mw_lat"] = lat
    row["mw_lon"] = lon
    row["mw_house_number"] = _component_fallback(result, "house_number")
    row["mw_street"] = _component_fallback(result, "street")
    row["mw_unit"] = _component_fallback(result, "unit")
    row["mw_venue"] = _component_fallback(result, "venue")
    row["mw_locality"] = _component_fallback(result, "locality")
    row["mw_region"] = _component_fallback(result, "region")
    row["mw_postcode"] = _component_fallback(result, "postcode")
    row["mw_country"] = _str(result.get("countryCode")) or _component_fallback(result, "country")
    row["mw_resolution_tier"] = _str(result.get("resolution_tier"))
    row["mw_epistemic_status"] = _str(result.get("epistemic_status"))
    row["mw_uncertainty_m"] = _float(result.get("uncertainty_m"))

    coordinate_source = result.get("coordinate_source")
    if isinstance(coordinate_source, Mapping):
        row["mw_source"] = _str(coordinate_source.get("source"))
        row["mw_release"] = _str(coordinate_source.get("release"))

    credit = _attribution_text(result.get("attribution"))
    if credit is not None:
        row["mw_credit"] = credit
    elif is_openstreetmap_source(row["mw_source"]):
        row["mw_credit"] = OPENSTREETMAP_CREDIT

    if include_qa:
        row["mw_dependent_locality"] = _component_fallback(result, "dependent_locality")
        rooftop = result.get("rooftop")
        rooftop_placement = _str(rooftop.get("placement")) if isinstance(rooftop, Mapping) else None
        row["mw_placement"] = _str(result.get("placement")) or rooftop_placement
        row["mw_kind"] = _str(result.get("kind"))
        row["mw_altitude_m"] = _float(result.get("altitude_m"))
        row["mw_admin_coherence"] = _format_admin_coherence(result.get("admin_coherence"))

        corroboration = result.get("corroboration")
        if isinstance(corroboration, Mapping):
            row["mw_corroboration_status"] = _str(corroboration.get("status"))
            row["mw_corroboration_m"] = _float(corroboration.get("distance_m"))

        support = result.get("support")
        if isinstance(support, Mapping):
            row["mw_support_depth"] = _str(support.get("depth"))

    return row


def parse_attributes(response: Mapping[str, Any] | None, error: str | None = None) -> dict[str, Any]:
    """Map one ``/v1/parse`` or ``/v1/parse/batch`` item onto ``PARSE_FIELDS``."""
    row: dict[str, Any] = {spec.name: None for spec in PARSE_FIELDS}
    if error is not None or response is None:
        row["mw_error"] = error or "No result"
        return row

    other: list[str] = []
    components = response.get("components")
    if isinstance(components, list):
        for component in components:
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
    elif isinstance(components, Mapping):
        for raw_tag, raw_val in components.items():
            tag = _str(raw_tag)
            if not tag:
                continue
            values = raw_val if isinstance(raw_val, list) else [raw_val]
            for item in values:
                value = _str(item)
                if value is None:
                    continue
                column = f"mw_{tag}"
                if tag in PARSE_TAGS and row.get(column) is None:
                    row[column] = value
                else:
                    other.append(f"{tag}={value}")

    row["mw_other"] = "; ".join(other) or None
    return row


def reverse_attributes(response: Mapping[str, Any] | None, error: str | None = None) -> dict[str, Any]:
    """Map one ``/v1/reverse`` answer onto ``REVERSE_FIELDS``."""
    row: dict[str, Any] = {spec.name: None for spec in REVERSE_FIELDS}
    if error is not None or response is None:
        row["mw_error"] = error or "No result"
        return row

    row["mw_containment"] = _str(response.get("containment"))

    hierarchy = response.get("hierarchy")
    entries = [entry for entry in hierarchy if isinstance(entry, Mapping)] if isinstance(hierarchy, list) else []

    if entries:
        deepest = entries[0]
        row["mw_wof_id"] = _str(deepest.get("id"))
        row["mw_place_name"] = _str(deepest.get("name"))
        row["mw_placetype"] = _str(deepest.get("placetype"))
        row["mw_distance_km"] = _float(deepest.get("distanceKm")) or _float(deepest.get("distance_km"))
        for entry in entries:
            ptype = (_str(entry.get("placetype")) or "").lower()
            name = _str(entry.get("name"))
            if not name:
                continue
            if ptype == "neighbourhood" and row["mw_neighbourhood"] is None:
                row["mw_neighbourhood"] = name
            elif ptype == "locality" and row["mw_locality"] is None:
                row["mw_locality"] = name
            elif ptype == "county" and row["mw_county"] is None:
                row["mw_county"] = name
            elif ptype == "region" and row["mw_region"] is None:
                row["mw_region"] = name
            elif ptype == "country" and row["mw_country"] is None:
                row["mw_country"] = name
        if row["mw_country"] is None:
            for entry in entries:
                cc = _str(entry.get("country"))
                if cc is not None:
                    row["mw_country"] = cc
                    break

    # Direct top-level fields fill anything not populated by hierarchy.
    if row["mw_wof_id"] is None:
        row["mw_wof_id"] = _str(response.get("wof_id")) or _str(response.get("id"))
    if row["mw_place_name"] is None:
        row["mw_place_name"] = _str(response.get("place_name")) or _str(response.get("name"))
    if row["mw_placetype"] is None:
        row["mw_placetype"] = _str(response.get("placetype"))
    if row["mw_neighbourhood"] is None:
        row["mw_neighbourhood"] = _str(response.get("neighbourhood"))
    if row["mw_locality"] is None:
        row["mw_locality"] = _str(response.get("locality"))
    if row["mw_county"] is None:
        row["mw_county"] = _str(response.get("county"))
    if row["mw_region"] is None:
        row["mw_region"] = _str(response.get("region"))
    if row["mw_country"] is None:
        row["mw_country"] = _str(response.get("country")) or _str(response.get("countryCode"))
    if row["mw_distance_km"] is None:
        row["mw_distance_km"] = _float(response.get("distanceKm")) or _float(response.get("distance_km"))

    return row


def format_attributes(response: Mapping[str, Any] | None, error: str | None = None) -> dict[str, Any]:
    """Map one ``POST /v1/format`` answer onto ``FORMAT_FIELDS``."""
    row: dict[str, Any] = {spec.name: None for spec in FORMAT_FIELDS}
    if error is not None or response is None:
        row["mw_error"] = error or "No result"
        return row

    row["mw_formatted"] = _str(response.get("formatted"))
    row["mw_canonical_key"] = _str(response.get("canonicalKey")) or _str(response.get("canonical_key"))
    return row
