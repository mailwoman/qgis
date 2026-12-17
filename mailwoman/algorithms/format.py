# SPDX-License-Identifier: GPL-2.0-or-later
"""Processing algorithm: format and canonicalize parsed address components via ``POST /v1/format``."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from qgis.core import (
    QgsFeature,
    QgsGeometry,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterString,
)

from ..client import MailwomanError
from ..compat import PARAM_FIELD_STRING, SINK_FLAG_FAST_INSERT, SOURCE_TYPE_VECTOR
from ..errors import format_user_error
from ..fields import build_field_index_map, extend_fields
from ..results import FORMAT_FIELDS, format_attributes
from ..streaming import BoundedLRUCache, ProgressThrottler, iter_chunks, stream_batches
from .base import MailwomanAlgorithm, address_text

#: Component fields accepted by ``FormatAlgorithm``, paired with default ``mw_*`` column names.
FORMAT_COMPONENT_PARAMS: tuple[tuple[str, str, str, str], ...] = (
    ("HOUSE_NUMBER_FIELD", "House number field", "house_number", "mw_house_number"),
    ("STREET_FIELD", "Street field", "street", "mw_street"),
    ("UNIT_FIELD", "Unit field", "unit", "mw_unit"),
    ("VENUE_FIELD", "Venue field", "venue", "mw_venue"),
    ("LOCALITY_FIELD", "Locality / city field", "locality", "mw_locality"),
    ("REGION_FIELD", "Region / state field", "region", "mw_region"),
    ("POSTCODE_FIELD", "Postcode field", "postcode", "mw_postcode"),
)


@dataclass
class _FormatInputRow:
    input_attrs: list[Any]
    geometry: QgsGeometry
    components: tuple[tuple[str, str], ...]
    country: str


class FormatAlgorithm(MailwomanAlgorithm):
    COUNTRY_FIELD = "COUNTRY_FIELD"
    DEFAULT_COUNTRY = "DEFAULT_COUNTRY"

    def name(self) -> str:
        return "format"

    def displayName(self) -> str:
        return "Format and canonicalize addresses"

    def shortHelpString(self) -> str:
        return (
            "Renders parsed address component columns into country-formatted postal addresses "
            "(mw_formatted) and deterministic deduplication keys (mw_canonical_key) via POST /v1/format.\n\n"
            "Works immediately on any Mailwoman server, even without geocoding data packs. "
            "Column selectors default to the mw_* columns produced by 'Parse addresses into components' "
            "and 'Geocode addresses'."
        )

    def createInstance(self) -> FormatAlgorithm:
        return FormatAlgorithm()

    def initAlgorithm(self, config: Any = None) -> None:
        self.addParameter(QgsProcessingParameterFeatureSource(self.INPUT, "Input layer", [SOURCE_TYPE_VECTOR]))
        for param_name, description, _tag, _default_col in FORMAT_COMPONENT_PARAMS:
            self.addParameter(
                QgsProcessingParameterField(
                    param_name,
                    description,
                    parentLayerParameterName=self.INPUT,
                    type=PARAM_FIELD_STRING,
                    optional=True,
                )
            )
        self.addParameter(
            QgsProcessingParameterField(
                self.COUNTRY_FIELD,
                "Country code field (ISO 3166-1 alpha-2, e.g. mw_country)",
                parentLayerParameterName=self.INPUT,
                type=PARAM_FIELD_STRING,
                optional=True,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.DEFAULT_COUNTRY,
                "Fallback ISO 3166-1 alpha-2 country code (used when country field is empty)",
                defaultValue="US",
                optional=True,
            )
        )
        self.add_connection_parameters()
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "Formatted"))

    def _resolve_field_name(
        self, parameters: dict[str, Any], context: Any, param_name: str, source: Any, auto_col: str
    ) -> str:
        chosen = str(self.parameterAsString(parameters, param_name, context) or "").strip()
        if chosen:
            return chosen
        if source.fields().indexOf(auto_col) >= 0:
            return auto_col
        return ""

    def processAlgorithm(self, parameters: dict[str, Any], context: Any, feedback: Any) -> dict[str, Any]:
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, self.INPUT))

        batch_size = self.resolve_batch_size(parameters, context)
        concurrency = self.resolve_concurrency(parameters, context)
        default_country = self.parameterAsString(parameters, self.DEFAULT_COUNTRY, context).strip().upper()

        col_mapping: list[tuple[str, int]] = []
        for param_name, _desc, tag, auto_col in FORMAT_COMPONENT_PARAMS:
            field_name = self._resolve_field_name(parameters, context, param_name, source, auto_col)
            if field_name:
                idx = source.fields().indexOf(field_name)
                if idx >= 0:
                    col_mapping.append((tag, idx))

        country_field = self._resolve_field_name(parameters, context, self.COUNTRY_FIELD, source, "mw_country")
        country_idx = source.fields().indexOf(country_field) if country_field else -1

        fields = extend_fields(source.fields(), FORMAT_FIELDS)
        out_field_index = build_field_index_map(fields, FORMAT_FIELDS)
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
        cache: BoundedLRUCache[tuple[str, tuple[tuple[str, str], ...]], tuple[dict[str, Any] | None, str | None]] = (
            BoundedLRUCache(maxsize=10_000)
        )

        processed = 0
        error_count = 0

        def _row_stream() -> Iterator[_FormatInputRow]:
            for feature in source.getFeatures():
                if feedback.isCanceled():
                    return
                attrs = list(feature.attributes())[:input_count]
                comps: list[tuple[str, str]] = []
                for tag, idx in col_mapping:
                    if idx < len(attrs):
                        text = address_text(attrs[idx])
                        if text:
                            comps.append((tag, text))
                country = ""
                if 0 <= country_idx < len(attrs):
                    country = address_text(attrs[country_idx]).upper()
                if not country:
                    country = default_country
                yield _FormatInputRow(
                    input_attrs=attrs,
                    geometry=QgsGeometry(feature.geometry()),
                    components=tuple(comps),
                    country=country,
                )

        with self.client_for(parameters, context) as client:

            def _process_chunk(
                chunk: list[_FormatInputRow],
            ) -> dict[tuple[str, tuple[tuple[str, str], ...]], tuple[dict[str, Any] | None, str | None]]:
                chunk_answers: dict[
                    tuple[str, tuple[tuple[str, str], ...]],
                    tuple[dict[str, Any] | None, str | None],
                ] = {}
                seen: set[tuple[str, tuple[tuple[str, str], ...]]] = set()
                for item in chunk:
                    if feedback.isCanceled():
                        break
                    if not item.components or not item.country:
                        continue
                    key = (item.country, item.components)
                    if key in seen:
                        continue
                    seen.add(key)
                    hit, cached = cache.get(key)
                    if hit and cached is not None:
                        chunk_answers[key] = cached
                        continue
                    try:
                        payload = client.format_address(dict(item.components), item.country)
                        chunk_answers[key] = (payload, None)
                    except MailwomanError as error:
                        if error.status is None or error.status in (401, 403):
                            raise
                        chunk_answers[key] = (None, format_user_error(error, client.endpoint))
                return chunk_answers

            def _write_chunk(
                chunk: list[_FormatInputRow],
                chunk_answers: dict[
                    tuple[str, tuple[tuple[str, str], ...]],
                    tuple[dict[str, Any] | None, str | None],
                ],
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
                    if not item.components:
                        result, error = None, "No non-empty address components"
                    elif not item.country:
                        result, error = None, "Country code is required for formatting"
                    else:
                        key = (item.country, item.components)
                        result, error = chunk_answers.get(key, (None, "Not formatted"))

                    values = format_attributes(result, error)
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
        feedback.pushInfo(f"Formatted {processed} rows ({error_count} errors)")
        return {self.OUTPUT: dest_id}
