"""Tests for the real data files. Run: python -m pytest"""

import json
from datetime import datetime, timedelta, timezone

import pytest

import model


def write_fingrid(path, hours):
    """Create a file like Fingrid's: UTC time, one value every 3 minutes."""
    start = datetime(2026, 12, 22, 18).astimezone()
    rows = []
    for i in range(hours * 20):
        moment = (start + timedelta(minutes=3 * i)).timestamp()
        rows.append({
            "datasetId": 265,
            "startTime": datetime.fromtimestamp(moment, timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%S.000Z"),
            "value": 20 + i // 20})     # 20 in the first hour, then 21 ...
    path.write_text(json.dumps(rows))


def test_the_real_files_can_be_read():
    assert len(model.load_buses(model.BUS_FILE)) == 15
    co2, price = model.load_night(model.NIGHT_FILE)
    assert price[0] == 17.10 and price[-1] == 4.50


def test_fingrid_file_becomes_one_value_per_slot(tmp_path):
    path = tmp_path / "co2.json"
    write_fingrid(path, 14)
    co2 = model.load_fingrid_co2(path)
    assert len(co2) == model.SLOTS
    assert co2[:5] == [20, 20, 20, 20, 21]
    assert co2[-1] == 33


def test_incomplete_or_wrong_co2_files_are_explained(tmp_path):
    path = tmp_path / "co2.json"
    write_fingrid(path, 5)
    with pytest.raises(ValueError, match="no values for 23:00"):
        model.load_fingrid_co2(path)
    path.write_text('[{"price": 5}]')
    with pytest.raises(ValueError, match="not a Fingrid file"):
        model.load_fingrid_co2(path)
