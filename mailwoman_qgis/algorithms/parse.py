# SPDX-License-Identifier: GPL-2.0-or-later
"""Processing algorithm: parse an address field into component columns."""

from __future__ import annotations

from qgis.core import (
    Qgis,
    QgsFeature,
    QgsFeatureSink,
    QgsProcessingException,
    QgsProcessingParameterFeatureSink,
)

from ..client import MailwomanError
from ..fields import extend_fields
from ..results import PARSE_FIELDS, parse_attributes
from .base import MailwomanAlgorithm, address_text


class ParseAlgorithm(MailwomanAlgorithm):
    def name(self) -> str:
        return "parse"

    def displayName(self) -> str:
        return "Parse addresses into components"

    def shortHelpString(self) -> str:
        return (
            "Splits the addresses in a text field into components (house number, street, locality, "
            "postcode and so on) with a Mailwoman server, and adds one column per component, "
            "prefixed mw_. Geometry and input attributes are kept unchanged.\n\n"
            "Useful for cleaning and standardizing address tables. No coordinates are looked up, "
            "so it works without a gazetteer on the server.\n\n"
            "Requires a running Mailwoman server (mailwoman serve)."
        )

    def createInstance(self):
        return ParseAlgorithm()

    def initAlgorithm(self, config=None) -> None:
        self.add_common_parameters([Qgis.ProcessingSourceType.Vector])
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "Parsed"))

    def processAlgorithm(self, parameters, context, feedback):
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, self.INPUT))
        address_field = self.parameterAsString(parameters, self.ADDRESS_FIELD, context)
        client = self.client_for(parameters, context)

        fields = extend_fields(source.fields(), PARSE_FIELDS)
        sink, dest_id = self.parameterAsSink(
            parameters, self.OUTPUT, context, fields, source.wkbType(), source.sourceCrs()
        )
        if sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUTPUT))

        total = max(1, source.featureCount())
        cache: dict[str, dict] = {}
        input_count = source.fields().count()
        for index, feature in enumerate(source.getFeatures()):
            if feedback.isCanceled():
                break
            address = address_text(feature[address_field])
            if not address:
                values = parse_attributes(None, "Empty address")
            elif address in cache:
                values = cache[address]
            else:
                try:
                    values = parse_attributes(client.parse(address))
                except MailwomanError as error:
                    if error.status is None:  # server unreachable: stop rather than fail every row
                        raise QgsProcessingException(str(error)) from error
                    values = parse_attributes(None, str(error))
                cache[address] = values

            out = QgsFeature(fields)
            attributes = list(feature.attributes())[:input_count]
            attributes += [None] * (fields.count() - len(attributes))
            out.setAttributes(attributes)
            out.setGeometry(feature.geometry())
            for name, value in values.items():
                out.setAttribute(fields.indexFromName(name), value)
            sink.addFeature(out, QgsFeatureSink.Flag.FastInsert)
            feedback.setProgress(100.0 * (index + 1) / total)

        return {self.OUTPUT: dest_id}
