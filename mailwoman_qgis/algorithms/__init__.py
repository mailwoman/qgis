# SPDX-License-Identifier: GPL-2.0-or-later
"""Mailwoman Processing algorithms."""

from .geocode import GeocodeAlgorithm
from .parse import ParseAlgorithm
from .reverse import ReverseGeocodeAlgorithm

__all__ = ["GeocodeAlgorithm", "ParseAlgorithm", "ReverseGeocodeAlgorithm"]
