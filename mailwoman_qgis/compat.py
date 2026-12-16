# SPDX-License-Identifier: GPL-2.0-or-later
"""Qt5/Qt6 and QGIS 3.34–4.x compatibility helpers.

All Qt imports go through ``qgis.PyQt`` and all version-sensitive enums and
constructors are resolved once here so the same plugin runs unmodified on
QGIS 3.34–3.44 (Qt5) and QGIS 4.x (Qt6).
"""

from __future__ import annotations

from typing import Any

from qgis.core import (
    Qgis,
    QgsFeatureSink,
    QgsField,
    QgsLocatorFilter,
    QgsProcessing,
    QgsProcessingParameterDefinition,
    QgsProcessingParameterNumber,
    QgsTask,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QMetaType, QVariant
from qgis.PyQt.QtWidgets import QLineEdit

try:
    from qgis.PyQt.QtGui import QAction  # Qt6 / PyQt6
except ImportError:  # pragma: no cover - Qt5 / PyQt5
    from qgis.PyQt.QtWidgets import QAction  # type: ignore[assignment]


def _enum_member(container: Any, scoped_attr: str, member: str, fallback: Any) -> Any:
    scoped = getattr(container, scoped_attr, None)
    if scoped is not None and hasattr(scoped, member):
        return getattr(scoped, member)
    return fallback


# Processing source types (QGIS 3.34 uses QgsProcessing.TypeVector*; 3.36+/4.x adds Qgis.ProcessingSourceType).
SOURCE_TYPE_VECTOR = _enum_member(Qgis, "ProcessingSourceType", "Vector", getattr(QgsProcessing, "TypeVector", -1))
SOURCE_TYPE_VECTOR_POINT = _enum_member(
    Qgis, "ProcessingSourceType", "VectorPoint", getattr(QgsProcessing, "TypeVectorPoint", 0)
)
SOURCE_TYPE_VECTOR_ANY = _enum_member(
    Qgis,
    "ProcessingSourceType",
    "VectorAnyGeometry",
    getattr(QgsProcessing, "TypeVectorAnyGeometry", 5),
)

# Geometry WKB point type.
WKB_TYPE_POINT = _enum_member(Qgis, "WkbType", "Point", getattr(QgsWkbTypes, "Point", 1))

# Processing parameter flags.
PARAM_FLAG_ADVANCED = _enum_member(
    Qgis,
    "ProcessingParameterFlag",
    "Advanced",
    getattr(QgsProcessingParameterDefinition, "FlagAdvanced", 0x2),
)

# Number parameter types.
PARAM_NUMBER_INTEGER = _enum_member(
    Qgis,
    "ProcessingNumberParameterType",
    "Integer",
    getattr(QgsProcessingParameterNumber, "Integer", 0),
)

# FeatureSink FastInsert flag.
SINK_FLAG_FAST_INSERT = _enum_member(QgsFeatureSink, "Flag", "FastInsert", getattr(QgsFeatureSink, "FastInsert", 1))

# Locator filter flags.
LOCATOR_FLAG_FAST = _enum_member(QgsLocatorFilter, "Flag", "FlagFast", getattr(QgsLocatorFilter, "FlagFast", 0))

# QgsTask flags & Qgis message levels.
TASK_FLAG_CAN_CANCEL = _enum_member(QgsTask, "Flag", "CanCancel", getattr(QgsTask, "CanCancel", 1))
MESSAGE_LEVEL_WARNING = _enum_member(Qgis, "MessageLevel", "Warning", getattr(Qgis, "Warning", 1))

# QLineEdit echo modes (Qt5 uses QLineEdit.Normal; Qt6 uses QLineEdit.EchoMode.Normal).
ECHO_MODE_NORMAL = _enum_member(QLineEdit, "EchoMode", "Normal", getattr(QLineEdit, "Normal", 0))
ECHO_MODE_PASSWORD = _enum_member(QLineEdit, "EchoMode", "Password", getattr(QLineEdit, "Password", 2))


def make_qgs_field(name: str, kind: str, comment: str = "") -> QgsField:
    """Create a ``QgsField`` compatible with both QGIS 3.34 (QVariant) and QGIS 3.38+/4.x (QMetaType)."""
    meta_type_enum = getattr(QMetaType, "Type", QMetaType)
    meta_map = {
        "string": getattr(meta_type_enum, "QString", None),
        "double": getattr(meta_type_enum, "Double", None),
        "int": getattr(meta_type_enum, "Int", None),
    }
    qvariant_map = {
        "string": getattr(QVariant, "String", None),
        "double": getattr(QVariant, "Double", None),
        "int": getattr(QVariant, "Int", None),
    }

    field: QgsField | None = None
    meta_type = meta_map.get(kind)
    if meta_type is not None:
        try:
            field = QgsField(name, meta_type)
        except TypeError:
            field = None

    if field is None:
        qv_type = qvariant_map.get(kind)
        if qv_type is None:
            raise ValueError(f"Unsupported field kind: {kind!r}")
        field = QgsField(name, qv_type)

    if comment:
        field.setComment(comment)
    return field


def vertex_marker_icon_cross(vertex_marker_cls: Any) -> Any:
    """Resolve ``QgsVertexMarker.ICON_CROSS`` across Qt5/Qt6 enum styles."""
    return _enum_member(vertex_marker_cls, "IconType", "ICON_CROSS", getattr(vertex_marker_cls, "ICON_CROSS", 2))


def locator_result_user_data(result: Any) -> Any:
    """Read ``userData`` from a ``QgsLocatorResult`` across QGIS 3.x and 4.x."""
    getter = getattr(result, "getUserData", None)
    if callable(getter):
        data = getter()
        if data is not None:
            return data
    return getattr(result, "userData", None)


def set_locator_result_user_data(result: Any, data: Any) -> None:
    """Attach ``userData`` to a ``QgsLocatorResult`` across QGIS 3.x and 4.x."""
    setter = getattr(result, "setUserData", None)
    if callable(setter):
        setter(data)
    else:
        result.userData = data


__all__ = [
    "ECHO_MODE_NORMAL",
    "ECHO_MODE_PASSWORD",
    "LOCATOR_FLAG_FAST",
    "MESSAGE_LEVEL_WARNING",
    "PARAM_FLAG_ADVANCED",
    "PARAM_NUMBER_INTEGER",
    "QAction",
    "SINK_FLAG_FAST_INSERT",
    "SOURCE_TYPE_VECTOR",
    "SOURCE_TYPE_VECTOR_ANY",
    "SOURCE_TYPE_VECTOR_POINT",
    "TASK_FLAG_CAN_CANCEL",
    "WKB_TYPE_POINT",
    "locator_result_user_data",
    "make_qgs_field",
    "set_locator_result_user_data",
    "vertex_marker_icon_cross",
]
