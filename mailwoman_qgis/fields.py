# SPDX-License-Identifier: GPL-2.0-or-later
"""Turn the plain ``FieldSpec`` declarations into QGIS fields."""

from __future__ import annotations

from typing import Iterable

from qgis.core import QgsField, QgsFields
from qgis.PyQt.QtCore import QMetaType

from .results import FieldSpec

_TYPES = {
    "string": QMetaType.Type.QString,
    "double": QMetaType.Type.Double,
    "int": QMetaType.Type.Int,
}


def to_qgs_field(spec: FieldSpec) -> QgsField:
    field = QgsField(spec.name, _TYPES[spec.kind])
    field.setComment(spec.comment)
    return field


def extend_fields(base: QgsFields, specs: Iterable[FieldSpec]) -> QgsFields:
    """A copy of ``base`` with the spec fields appended.

    A spec whose name already exists in ``base`` replaces nothing; the input column keeps its name and
    the output column is written under the same name, so re-running the algorithm on its own output
    overwrites the previous values.
    """
    fields = QgsFields(base)
    for spec in specs:
        if fields.indexFromName(spec.name) < 0:
            fields.append(to_qgs_field(spec))
    return fields
