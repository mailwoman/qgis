# SPDX-License-Identifier: GPL-2.0-or-later
"""End-to-end tests of the Processing algorithms in a headless QGIS.

Skipped when PyQGIS is not importable. Run with QGIS's Python, for example:

    QT_QPA_PLATFORM=offscreen PYTHONPATH=<qgis>/share/qgis/python python -m pytest
"""

import pytest

qgis_core = pytest.importorskip("qgis.core")

from qgis.core import (  # noqa: E402
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsVectorLayer,
)

from mailwoman_qgis.provider import MailwomanProvider  # noqa: E402
from mailwoman_qgis.results import OPENSTREETMAP_CREDIT  # noqa: E402
from tests.fake_server import FakeServer  # noqa: E402


@pytest.fixture(scope="module")
def qgis_app():
    app = QgsApplication([], False)
    app.initQgis()
    provider = MailwomanProvider()
    assert app.processingRegistry().addProvider(provider)
    yield app
    app.processingRegistry().removeProvider(provider)
    app.exitQgis()


def table_layer(addresses, geometry="NoGeometry"):
    separator = "&" if "?" in geometry else "?"
    uri = f"{geometry}{separator}field=id:integer&field=address:string"
    layer = QgsVectorLayer(uri, "addresses", "memory")
    assert layer.isValid(), uri
    features = []
    for i, address in enumerate(addresses):
        feature = QgsFeature(layer.fields())
        feature.setAttributes([i, address])
        if geometry != "NoGeometry":
            feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(i, i)))
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    return layer


def run(qgis_app, algorithm_id, parameters):
    algorithm = qgis_app.processingRegistry().createAlgorithmById(algorithm_id)
    assert algorithm is not None, f"{algorithm_id} is not registered"
    context = QgsProcessingContext()
    feedback = QgsProcessingFeedback()
    ok, problem = algorithm.checkParameterValues(parameters, context)
    assert ok, problem
    results, ok = algorithm.run(parameters, context, feedback)
    assert ok
    # Take the layer out of the context's temporary store, or it is deleted with the context.
    return context.takeResultLayer(results["OUTPUT"])


def test_algorithms_are_registered(qgis_app):
    ids = {a.id() for a in qgis_app.processingRegistry().providerById("mailwoman").algorithms()}
    assert ids == {"mailwoman:geocode", "mailwoman:parse"}


def test_geocode_writes_points_with_mailwoman_fields(qgis_app):
    addresses = [
        "233 S Wacker Dr, Chicago, IL 60606",
        "12 Queen Street, Auckland",
        "nowhere",
        "boom",
        None,
        "233 S Wacker Dr, Chicago, IL 60606",  # duplicate: sent once
    ]
    with FakeServer() as server:
        layer = run(
            qgis_app,
            "mailwoman:geocode",
            {
                "INPUT": table_layer(addresses),
                "ADDRESS_FIELD": "address",
                "ENDPOINT": server.url,
                "KEEP_UNMATCHED": True,
                "OUTPUT": "TEMPORARY_OUTPUT",
            },
        )
        batch_calls = [r for r in server.requests if r[1] == "/v1/batch"]

    assert len(batch_calls) == 1
    assert batch_calls[0][2]["addresses"] == [
        "233 S Wacker Dr, Chicago, IL 60606",
        "12 Queen Street, Auckland",
        "nowhere",
        "boom",
    ]
    assert layer.crs().authid() == "EPSG:4326"
    features = list(layer.getFeatures())
    assert len(features) == 6
    by_id = {f["id"]: f for f in features}

    chicago = by_id[0]
    assert chicago["mw_status"] == "ok" and chicago["mw_tier"] == "admin"
    point = chicago.geometry().asPoint()
    assert (round(point.x(), 6), round(point.y(), 6)) == (-87.685969, 41.837235)

    auckland = by_id[1]
    assert auckland["mw_tier"] == "address_point"
    assert auckland["mw_credit"] == OPENSTREETMAP_CREDIT

    assert by_id[2]["mw_status"] == "no_match" and by_id[2].geometry().isNull()
    assert by_id[3]["mw_status"] == "error" and by_id[3]["mw_error"] == "row failed"
    assert by_id[4]["mw_error"] == "Empty address"
    assert by_id[5]["mw_tier"] == "admin"


def test_geocode_can_drop_unmatched(qgis_app):
    with FakeServer() as server:
        layer = run(
            qgis_app,
            "mailwoman:geocode",
            {
                "INPUT": table_layer(["12 Queen Street, Auckland", "nowhere"]),
                "ADDRESS_FIELD": "address",
                "ENDPOINT": server.url,
                "KEEP_UNMATCHED": False,
                "OUTPUT": "TEMPORARY_OUTPUT",
            },
        )
    assert [f["mw_status"] for f in layer.getFeatures()] == ["ok"]


def test_parse_adds_columns_and_keeps_geometry(qgis_app):
    with FakeServer() as server:
        layer = run(
            qgis_app,
            "mailwoman:parse",
            {
                "INPUT": table_layer(["1 madison ave madison wi 53703", "boom"], geometry="Point?crs=EPSG:3857"),
                "ADDRESS_FIELD": "address",
                "ENDPOINT": server.url,
                "OUTPUT": "TEMPORARY_OUTPUT",
            },
        )
    assert layer.crs().authid() == "EPSG:3857"
    features = list(layer.getFeatures())
    first = features[0]
    assert (first["mw_house_number"], first["mw_street"], first["mw_street_suffix"]) == ("1", "Madison", "Ave")
    assert (first["mw_locality"], first["mw_region"], first["mw_postcode"]) == ("Madison", "WI", "53703")
    assert not first.geometry().isNull()
    assert features[1]["mw_other"].startswith("error=internal error")


def test_unreachable_server_fails_the_run(qgis_app):
    algorithm = qgis_app.processingRegistry().createAlgorithmById("mailwoman:geocode")
    context = QgsProcessingContext()
    results, ok = algorithm.run(
        {
            "INPUT": table_layer(["somewhere"]),
            "ADDRESS_FIELD": "address",
            "ENDPOINT": "http://127.0.0.1:9",
            "OUTPUT": "TEMPORARY_OUTPUT",
        },
        context,
        QgsProcessingFeedback(),
    )
    assert not ok
