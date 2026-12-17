# SPDX-License-Identifier: GPL-2.0-or-later
"""Processing algorithm: stream-geocode an address layer into WGS 84 points."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFeatureSink,
)

from ..client import MailwomanError
from ..compat import SINK_FLAG_FAST_INSERT, SOURCE_TYPE_VECTOR, SOURCE_TYPE_VECTOR_POINT, WKB_TYPE_POINT
from ..errors import format_health_summary, format_user_error
from ..fields import build_field_index_map, extend_fields
from ..results import GEOCODE_FIELDS, GEOCODE_QA_FIELDS, geocode_attributes
from ..streaming import BoundedLRUCache, ProgressThrottler, iter_chunks, stream_batches
from .base import MailwomanAlgorithm, _mark_advanced, address_text

WGS84 = "EPSG:4326"


@dataclass
class _GeocodeInputRow:
    input_attrs: list[Any]
    address: str


class GeocodeAlgorithm(MailwomanAlgorithm):
    KEEP_UNMATCHED = "KEEP_UNMATCHED"
    INCLUDE_QA_FIELDS = "INCLUDE_QA_FIELDS"

    def name(self) -> str:
        return "geocode"

    def displayName(self) -> str:
        return "Geocode addresses"

    def shortHelpString(self) -> str:
        return (
            "Geocodes addresses evaluated from a field or QGIS expression (for example "
            '"address" or concat("street", \', \', "city", \' \', "postcode")) using a Mailwoman '
            "server and writes a WGS 84 (EPSG:4326) point layer.\n\n"
            "Features are streamed in bounded chunks with concurrent batch HTTP requests so large "
            "layers run with constant memory. Each output feature preserves input attributes and "
            "appends Mailwoman columns (mw_house_number, mw_street, mw_unit, mw_locality, "
            "mw_region, mw_postcode, mw_country, mw_resolution_tier, mw_epistemic_status, mw_error). "
            "Enable 'Include provenance & QA columns' for placement, altitude, admin coherence, "
            "corroboration, and locale support depth."
        )

    def createInstance(self) -> GeocodeAlgorithm:
        return GeocodeAlgorithm()

    def initAlgorithm(self, config: Any = None) -> None:
        self.add_address_parameters([SOURCE_TYPE_VECTOR])
        self.addParameter(
            QgsProcessingParameterBoolean(self.KEEP_UNMATCHED, "Keep rows without a match", defaultValue=True)
        )
        self.addParameter(
            _mark_advanced(
                QgsProcessingParameterBoolean(
                    self.INCLUDE_QA_FIELDS,
                    "Include provenance & QA columns (placement, coherence, corroboration, support depth)",
                    defaultValue=False,
                )
            )
        )
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "Geocoded", SOURCE_TYPE_VECTOR_POINT))

    def processAlgorithm(self, parameters: dict[str, Any], context: Any, feedback: Any) -> dict[str, Any]:
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, self.INPUT))

        expression, expr_context = self.prepare_expression(parameters, context, source)
        keep_unmatched = self.parameterAsBoolean(parameters, self.KEEP_UNMATCHED, context)
        include_qa = self.parameterAsBoolean(parameters, self.INCLUDE_QA_FIELDS, context)
        input_mode = self.resolve_input_mode(parameters, context)
        batch_size = self.resolve_batch_size(parameters, context)
        concurrency = self.resolve_concurrency(parameters, context)

        out_specs = GEOCODE_FIELDS + GEOCODE_QA_FIELDS if include_qa else GEOCODE_FIELDS
        fields = extend_fields(source.fields(), out_specs)
        out_field_index = build_field_index_map(fields, out_specs)
        sink, dest_id = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            fields,
            WKB_TYPE_POINT,
            QgsCoordinateReferenceSystem(WGS84),
        )
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))

        total = source.featureCount()
        input_count = source.fields().count()
        total_fields = fields.count()
        throttler = ProgressThrottler(feedback.setProgress, min_delta_percent=1.0, min_interval_s=0.1)
        cache: BoundedLRUCache[str, tuple[dict[str, Any] | None, str | None]] = BoundedLRUCache(maxsize=10_000)

        counts = {"ok": 0, "no_match": 0, "error": 0}
        processed = 0
        sent_unique = 0

        def _row_stream() -> Iterator[_GeocodeInputRow]:
            for feature in source.getFeatures():
                if feedback.isCanceled():
                    return
                expr_context.setFeature(feature)
                addr = address_text(expression.evaluate(expr_context))
                yield _GeocodeInputRow(input_attrs=list(feature.attributes())[:input_count], address=addr)

        with self.client_for(parameters, context) as client:
            try:
                health = client.health()
            except MailwomanError as error:
                raise QgsProcessingException(format_user_error(error, client.endpoint)) from error
            feedback.pushInfo(format_health_summary(client.endpoint, health))

            def _process_chunk(chunk: list[_GeocodeInputRow]) -> dict[str, tuple[dict[str, Any] | None, str | None]]:
                unique_queries: list[str] = []
                seen: set[str] = set()
                chunk_answers: dict[str, tuple[dict[str, Any] | None, str | None]] = {}
                for item in chunk:
                    addr = item.address
                    if not addr or addr in seen:
                        continue
                    seen.add(addr)
                    hit, cached = cache.get(addr)
                    if hit and cached is not None:
                        chunk_answers[addr] = cached
                    else:
                        unique_queries.append(addr)

                if unique_queries:
                    rows = client.geocode_batch(unique_queries, input_mode=input_mode)
                    for row in rows:
                        chunk_answers[row.input] = (row.result, row.error)
                return chunk_answers

            def _write_chunk(
                chunk: list[_GeocodeInputRow],
                chunk_answers: dict[str, tuple[dict[str, Any] | None, str | None]],
            ) -> None:
                nonlocal processed, sent_unique
                for addr, pair in chunk_answers.items():
                    hit, _ = cache.get(addr)
                    if not hit:
                        cache.put(addr, pair)
                        sent_unique += 1

                for item in chunk:
                    if feedback.isCanceled():
                        break
                    if item.address:
                        result, error = chunk_answers.get(item.address, (None, "Not geocoded"))
                    else:
                        result, error = None, "Empty address"

                    values = geocode_attributes(result, error, include_qa=include_qa)
                    counts[values["mw_status"]] += 1
                    processed += 1

                    if values["mw_status"] != "ok" and not keep_unmatched:
                        continue

                    out = QgsFeature(fields)
                    attrs = list(item.input_attrs)
                    if len(attrs) < total_fields:
                        attrs.extend([None] * (total_fields - len(attrs)))
                    for name, value in values.items():
                        idx = out_field_index[name]
                        if idx >= 0:
                            attrs[idx] = value
                    out.setAttributes(attrs)
                    if values["mw_status"] == "ok":
                        out.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(values["mw_lon"], values["mw_lat"])))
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
        feedback.pushInfo(
            f"{counts['ok']} geocoded, {counts['no_match']} without a match, {counts['error']} errors "
            f"({processed} rows processed, {sent_unique} distinct addresses requested)"
        )
        return {self.OUTPUT: dest_id}
