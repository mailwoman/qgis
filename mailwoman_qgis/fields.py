# SPDX-License-Identifier: GPL-2.0-or-later
"""Turn plain ``FieldSpec`` declarations into QGIS ``QgsFields`` and precomputed index maps."""

from __future__ import annotations

from collections.abc import Iterable

from qgis.core import QgsField, QgsFields

from .compat import make_qgs_field
from .results import FieldSpec


def to_qgs_field(spec: FieldSpec) -> QgsField:
    return make_qgs_field(spec.name, spec.kind, spec.comment)


def extend_fields(base: QgsFields, specs: Iterable[FieldSpec]) -> QgsFields:
    """Return a copy of ``base`` with missing ``specs`` fields appended.

    Existing fields with the same name are preserved in place so re-running an
    algorithm on its own output overwrites values without creating duplicate columns.
    """
    fields = QgsFields(base)
    for spec in specs:
        if fields.indexOf(spec.name) < 0:
            fields.append(to_qgs_field(spec))
    return fields


def build_field_index_map(fields: QgsFields, specs: Iterable[FieldSpec]) -> dict[str, int]:
    """Precompute ``{field_name: index}`` once before feature iteration."""
    return {spec.name: fields.indexOf(spec.name) for spec in specs}
