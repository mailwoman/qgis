# SPDX-License-Identifier: GPL-2.0-or-later
"""Processing algorithm: stream reverse-geocode point features with automatic CRS transform."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsGeometry,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterNumber,
    QgsProcessingParameterString,
)

from ..client import MailwomanError
from ..compat import PARAM_NUMBER_INTEGER, SINK_FLAG_FAST_INSERT, SOURCE_TYPE_VECTOR_POINT
from ..errors import format_user_error
from ..fields import build_field_index_map, extend_fields
from ..results import REVERSE_FIELDS, reverse_attributes
from ..streaming import BoundedLRUCache, ProgressThrottler, iter_chunks, stream_batches
from .base import MailwomanAlgorithm, _mark_advanced

WGS84 = "EPSG:4326"


@dataclass
class _ReverseInputRow:
    input_attrs: list[Any]
    geometry: QgsGeometry
    coord_key: tuple[float, float] | None
    geom_error: str | None


class ReverseGeocodeAlgorithm(MailwomanAlgorithm):
    LAYERS = "LAYERS"
    LIMIT = "LIMIT"

    def name(self) -> str:
        return "reverse"

    def displayName(self) -> str:
        return "Reverse geocode points"

    def shortHelpString(self) -> str:
        return (
            "Resolves each point feature to its containing Mailwoman administrative hierarchy "
            "(mw_wof_id, mw_place_name, mw_placetype, mw_neighbourhood, mw_locality, mw_county, "
            "mw_region, mw_country, mw_containment, mw_distance_km, mw_error).\n\n"
            "Automatically transforms points from any projected or geographic CRS into WGS 84 "
            "(EPSG:4326) before querying GET /v1/reverse, while preserving the output layer's "
            "original geometry and CRS."
        )

    def createInstance(self) -> ReverseGeocodeAlgorithm:
        return ReverseGeocodeAlgorithm()

    def initAlgorithm(self, config: Any = None) -> None:
        self.addParameter(
            QgsProcessingParameterFeatureSource(self.INPUT, "Input point layer", [SOURCE_TYPE_VECTOR_POINT])
        )
        self.addParameter(
            _mark_advanced(
                QgsProcessingParameterString(
                    self.LAYERS,
                    "Optional comma-separated WOF placetypes to keep (e.g. locality,region,country)",
                    defaultValue="",
                    optional=True,
                )
            )
        )
        self.addParameter(
            _mark_advanced(
                QgsProcessingParameterNumber(
                    self.LIMIT,
                    "Maximum hierarchy levels to return (0 uses server default)",
                    type=PARAM_NUMBER_INTEGER,
                    defaultValue=0,
                    optional=True,
                    minValue=0,
                    maxValue=64,
                )
            )
        )
        self.add_connection_parameters()
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "Reverse geocoded", SOURCE_TYPE_VECTOR_POINT))

    def processAlgorithm(self, parameters: dict[str, Any], context: Any, feedback: Any) -> dict[str, Any]:
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, self.INPUT))

        batch_size = self.resolve_batch_size(parameters, context)
        concurrency = self.resolve_concurrency(parameters, context)
        raw_layers = self.parameterAsString(parameters, self.LAYERS, context).strip()
        layers = [part.strip() for part in raw_layers.split(",") if part.strip()] if raw_layers else None
        raw_limit = self.parameterAsInt(parameters, self.LIMIT, context)
        limit = raw_limit if raw_limit and raw_limit > 0 else None

        source_crs = source.sourceCrs()
        wgs84_crs = QgsCoordinateReferenceSystem(WGS84)
        transform: QgsCoordinateTransform | None = None
        if source_crs.isValid() and source_crs != wgs84_crs:
            transform = QgsCoordinateTransform(source_crs, wgs84_crs, context.transformContext())

        fields = extend_fields(source.fields(), REVERSE_FIELDS)
        out_field_index = build_field_index_map(fields, REVERSE_FIELDS)
        sink, dest_id = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            fields,
            source.wkbType(),
            source_crs,
        )
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))

        total = source.featureCount()
        input_count = source.fields().count()
        total_fields = fields.count()
        throttler = ProgressThrottler(feedback.setProgress, min_delta_percent=1.0, min_interval_s=0.1)
        cache: BoundedLRUCache[tuple[float, float], tuple[dict[str, Any] | None, str | None]] = BoundedLRUCache(
            maxsize=10_000
        )

        processed = 0
        error_count = 0

        def _extract_wgs84_point(geom: QgsGeometry) -> tuple[tuple[float, float] | None, str | None]:
            if geom is None or geom.isNull() or geom.isEmpty():
                return None, "Empty geometry"
            try:
                if geom.isMultipart():
                    pts = geom.asMultiPoint()
                    if not pts:
                        return None, "Empty multipoint geometry"
                    pt = pts[0]
                else:
                    pt = geom.asPoint()
                if transform is not None:
                    pt = transform.transform(pt)
                lat = float(pt.y())
                lon = float(pt.x())
            except Exception as exc:
                return None, f"Coordinate transform failed: {exc}"
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                return None, f"Coordinate out of WGS 84 range ({lat}, {lon})"
            return (round(lat, 7), round(lon, 7)), None

        def _row_stream() -> Iterator[_ReverseInputRow]:
            for feature in source.getFeatures():
                if feedback.isCanceled():
                    return
                geom = QgsGeometry(feature.geometry())
                coord_key, geom_error = _extract_wgs84_point(geom)
                yield _ReverseInputRow(
                    input_attrs=list(feature.attributes())[:input_count],
                    geometry=geom,
                    coord_key=coord_key,
                    geom_error=geom_error,
                )

        with self.client_for(parameters, context) as client:

            def _process_chunk(
                chunk: list[_ReverseInputRow],
            ) -> dict[tuple[float, float], tuple[dict[str, Any] | None, str | None]]:
                chunk_answers: dict[tuple[float, float], tuple[dict[str, Any] | None, str | None]] = {}
                seen: set[tuple[float, float]] = set()
                for item in chunk:
                    if feedback.isCanceled():
                        break
                    key = item.coord_key
                    if key is None or key in seen:
                        continue
                    seen.add(key)
                    hit, cached = cache.get(key)
                    if hit and cached is not None:
                        chunk_answers[key] = cached
                        continue
                    try:
                        payload = client.reverse(key[0], key[1], layers=layers, limit=limit)
                        chunk_answers[key] = (payload, None)
                    except MailwomanError as error:
                        if error.status is None or error.status in (401, 403):
                            raise
                        chunk_answers[key] = (None, format_user_error(error, client.endpoint))
                return chunk_answers

            def _write_chunk(
                chunk: list[_ReverseInputRow],
                chunk_answers: dict[tuple[float, float], tuple[dict[str, Any] | None, str | None]],
            ) -> None:
                nonlocal processed, error_count
                for key, pair in chunk_answers.items():
                    hit, _ = cache.get(key)
                    if not hit:
                        cache.put(key, pair)

                for item in chunk:
                    if feedback.isCanceled():
                        break
                    result: dict[str, Any] | None
                    error: str | None
                    if item.geom_error is not None or item.coord_key is None:
                        result, error = None, item.geom_error or "Empty geometry"
                    else:
                        result, error = chunk_answers.get(item.coord_key, (None, "Not reverse geocoded"))

                    values = reverse_attributes(result, error)
                    if values["mw_error"] is not None:
                        error_count += 1
                    processed += 1

                    out = QgsFeature(fields)
                    attrs = list(item.input_attrs)
                    if len(attrs) < total_fields:
                        attrs.extend([None] * (total_fields - len(attrs)))
                    for name, value in values.items():
                        idx = out_field_index[name]
                        if idx >= 0:
                            attrs[idx] = value
                    out.setAttributes(attrs)
                    out.setGeometry(item.geometry)
                    sink.addFeature(out, SINK_FLAG_FAST_INSERT)

                if total > 0:
                    throttler.update(100.0 * processed / total)

            try:
                stream_batches(
                    iter_chunks(_row_stream(), batch_size),
                    _process_chunk,
                    _write_chunk,
                    max_workers=concurrency,
                    is_canceled=feedback.isCanceled,
                )
            except MailwomanError as error:
                raise QgsProcessingException(format_user_error(error, client.endpoint)) from error

        if not feedback.isCanceled():
            throttler.update(100.0, force=True)
        feedback.pushInfo(f"Reverse geocoded {processed} points ({error_count} errors)")
        return {self.OUTPUT: dest_id}
