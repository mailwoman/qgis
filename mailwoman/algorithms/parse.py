# SPDX-License-Identifier: GPL-2.0-or-later
"""Processing algorithm: stream-parse an address layer into component columns."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from qgis.core import QgsFeature, QgsGeometry, QgsProcessingException, QgsProcessingParameterFeatureSink

from ..client import MailwomanError
from ..compat import SINK_FLAG_FAST_INSERT, SOURCE_TYPE_VECTOR
from ..errors import format_user_error
from ..fields import build_field_index_map, extend_fields
from ..results import PARSE_FIELDS, parse_attributes
from ..streaming import BoundedLRUCache, ProgressThrottler, iter_chunks, stream_batches
from .base import MailwomanAlgorithm, address_text


@dataclass
class _ParseInputRow:
    input_attrs: list[Any]
    geometry: QgsGeometry
    address: str


class ParseAlgorithm(MailwomanAlgorithm):
    def name(self) -> str:
        return "parse"

    def displayName(self) -> str:
        return "Parse addresses into components"

    def shortHelpString(self) -> str:
        return (
            "Parses addresses evaluated from a field or QGIS expression into labelled component "
            "columns (mw_house_number, mw_street, mw_unit, mw_locality, mw_region, mw_postcode, "
            "mw_country, and more) while preserving each input feature's geometry and CRS.\n\n"
            "Uses POST /v1/parse/batch in bounded concurrent streaming windows, automatically "
            "falling back to POST /v1/parse on older servers. Works without geocoding data packs."
        )

    def createInstance(self) -> ParseAlgorithm:
        return ParseAlgorithm()

    def initAlgorithm(self, config: Any = None) -> None:
        self.add_address_parameters([SOURCE_TYPE_VECTOR])
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "Parsed"))

    def processAlgorithm(self, parameters: dict[str, Any], context: Any, feedback: Any) -> dict[str, Any]:
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, self.INPUT))

        expression, expr_context = self.prepare_expression(parameters, context, source)
        input_mode = self.resolve_input_mode(parameters, context)
        batch_size = self.resolve_batch_size(parameters, context)
        concurrency = self.resolve_concurrency(parameters, context)

        fields = extend_fields(source.fields(), PARSE_FIELDS)
        out_field_index = build_field_index_map(fields, PARSE_FIELDS)
        sink, dest_id = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            fields,
            source.wkbType(),
            source.sourceCrs(),
        )
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))

        total = source.featureCount()
        input_count = source.fields().count()
        total_fields = fields.count()
        throttler = ProgressThrottler(feedback.setProgress, min_delta_percent=1.0, min_interval_s=0.1)
        cache: BoundedLRUCache[str, tuple[dict[str, Any] | None, str | None]] = BoundedLRUCache(maxsize=10_000)

        processed = 0
        error_count = 0

        def _row_stream() -> Iterator[_ParseInputRow]:
            for feature in source.getFeatures():
                if feedback.isCanceled():
                    return
                expr_context.setFeature(feature)
                addr = address_text(expression.evaluate(expr_context))
                yield _ParseInputRow(
                    input_attrs=list(feature.attributes())[:input_count],
                    geometry=QgsGeometry(feature.geometry()),
                    address=addr,
                )

        with self.client_for(parameters, context) as client:

            def _process_chunk(chunk: list[_ParseInputRow]) -> dict[str, tuple[dict[str, Any] | None, str | None]]:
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
                    rows = client.parse_batch(
                        unique_queries,
                        input_mode=input_mode,
                        is_canceled=feedback.isCanceled,
                    )
                    for row in rows:
                        chunk_answers[row.input] = (row.result, row.error)
                return chunk_answers

            def _write_chunk(
                chunk: list[_ParseInputRow],
                chunk_answers: dict[str, tuple[dict[str, Any] | None, str | None]],
            ) -> None:
                nonlocal processed, error_count
                for addr, pair in chunk_answers.items():
                    hit, _ = cache.get(addr)
                    if not hit:
                        cache.put(addr, pair)

                for item in chunk:
                    if feedback.isCanceled():
                        break
                    if item.address:
                        result, error = chunk_answers.get(item.address, (None, "Not parsed"))
                    else:
                        result, error = None, "Empty address"

                    values = parse_attributes(result, error)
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
        feedback.pushInfo(f"Parsed {processed} rows ({error_count} errors)")
        return {self.OUTPUT: dest_id}
