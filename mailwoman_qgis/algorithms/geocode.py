# SPDX-License-Identifier: GPL-2.0-or-later
"""Processing algorithm: geocode an address field into a point layer."""

from __future__ import annotations

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureSink,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFeatureSink,
)

from ..client import MailwomanError
from ..fields import extend_fields
from ..results import GEOCODE_FIELDS, geocode_attributes
from .base import MailwomanAlgorithm, address_text

WGS84 = "EPSG:4326"


class GeocodeAlgorithm(MailwomanAlgorithm):
    KEEP_UNMATCHED = "KEEP_UNMATCHED"

    def name(self) -> str:
        return "geocode"

    def displayName(self) -> str:
        return "Geocode addresses"

    def shortHelpString(self) -> str:
        return (
            "Geocodes the addresses in a text field with a Mailwoman server and writes a point layer "
            "in WGS 84.\n\n"
            "Each feature keeps its input attributes and gets Mailwoman's answer in fields prefixed "
            "mw_: the resolution tier (address point, street, postcode or administrative area), the "
            "parsed components, the data source of the coordinate, and the credit that source requires.\n\n"
            "Addresses are sent in batches of up to 500 per request (see the plugin settings). "
            "Rows that could not be geocoded keep a NULL geometry and mw_status no_match or error, "
            "unless 'Keep rows without a match' is unchecked.\n\n"
            "Requires a running Mailwoman server (mailwoman serve)."
        )

    def createInstance(self):
        return GeocodeAlgorithm()

    def initAlgorithm(self, config=None) -> None:
        self.add_common_parameters([Qgis.ProcessingSourceType.Vector])
        self.addParameter(
            QgsProcessingParameterBoolean(self.KEEP_UNMATCHED, "Keep rows without a match", defaultValue=True)
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(self.OUTPUT, "Geocoded", Qgis.ProcessingSourceType.VectorPoint)
        )

    def processAlgorithm(self, parameters, context, feedback):
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, self.INPUT))
        address_field = self.parameterAsString(parameters, self.ADDRESS_FIELD, context)
        keep_unmatched = self.parameterAsBoolean(parameters, self.KEEP_UNMATCHED, context)
        client = self.client_for(parameters, context)

        try:
            health = client.health()
        except MailwomanError as error:
            raise QgsProcessingException(str(error)) from error
        model = (health or {}).get("model") or {}
        feedback.pushInfo(f"Mailwoman server {client.endpoint}: model {model.get('name')} {model.get('version')}")

        fields = extend_fields(source.fields(), GEOCODE_FIELDS)
        sink, dest_id = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            fields,
            Qgis.WkbType.Point,
            QgsCoordinateReferenceSystem(WGS84),
        )
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))

        features = list(source.getFeatures())
        total = len(features)
        if total == 0:
            return {self.OUTPUT: dest_id}

        # Send only distinct, non-empty addresses; empty rows are written without a request.
        addresses = [address_text(f[address_field]) for f in features]
        unique = list(dict.fromkeys(a for a in addresses if a))
        answers: dict[str, tuple[dict | None, str | None]] = {}

        from .. import settings  # read at run time so a settings change applies without a reload

        batch_size = settings.batch_size()
        sent = 0
        try:
            for row in client.batch_all(unique, batch_size=batch_size, is_canceled=feedback.isCanceled):
                answers[row.input] = (row.result, row.error)
                sent += 1
                if sent % batch_size == 0 or sent == len(unique):
                    feedback.setProgress(80.0 * sent / max(1, len(unique)))
        except MailwomanError as error:
            raise QgsProcessingException(str(error)) from error
        if feedback.isCanceled():
            return {self.OUTPUT: dest_id}

        counts = {"ok": 0, "no_match": 0, "error": 0}
        input_count = source.fields().count()
        for index, (feature, address) in enumerate(zip(features, addresses)):
            if feedback.isCanceled():
                break
            if address:
                result, error = answers.get(address, (None, "Not geocoded"))
            else:
                result, error = None, "Empty address"
            values = geocode_attributes(result, error)
            counts[values["mw_status"]] += 1
            if values["mw_status"] != "ok" and not keep_unmatched:
                continue

            out = QgsFeature(fields)
            attributes = list(feature.attributes())[:input_count]
            attributes += [None] * (fields.count() - len(attributes))
            out.setAttributes(attributes)
            for name, value in values.items():
                out.setAttribute(fields.indexFromName(name), value)
            if values["mw_status"] == "ok":
                out.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(values["mw_lon"], values["mw_lat"])))
            sink.addFeature(out, QgsFeatureSink.Flag.FastInsert)
            feedback.setProgress(80.0 + 20.0 * (index + 1) / total)

        feedback.pushInfo(
            f"{counts['ok']} geocoded, {counts['no_match']} without a match, {counts['error']} errors "
            f"({len(unique)} distinct addresses sent)"
        )
        return {self.OUTPUT: dest_id}
