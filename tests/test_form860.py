"""Form 860 (annual plant data) tests"""
import datetime as dt
import pandas as pd
import pytest
from eia.form860 import Form860
import samples

@pytest.fixture
def zip_download(fake_get):
    """Serve the sample 2020 zip file from the second (latest year) URL; the
    first URL answers with an HTML page, as EIA does for a missing file"""
    content = samples.form860_zip(2020)
    second = Form860.URLS[1].format(year=2020)
    return fake_get(lambda url,params: (200,content) if url == second else (200,b"<!doctype html>"))

def test_plants(zip_download):
    """The plant workbook is read from the first URL serving a zip file and cached"""
    data = Form860(2020)
    assert [x[0] for x in zip_download] == [x.format(year=2020) for x in Form860.URLS]
    assert list(data.index.names) == ["timestamp","plant"]
    assert data.index.get_level_values("timestamp").unique().tolist() \
        == [pd.Timestamp("2020-01-01",tz="UTC")]
    mill = data.loc[(pd.Timestamp("2020-01-01",tz="UTC"),10017)]
    assert mill["sector"] == 7 and mill["sector_name"] == "Industrial CHP"
    assert mill["naics"] == "322" and mill["ba"] == "PJM"
    assert mill["td_owner"] == 19876 and mill["td_owner_name"] == "Virginia Electric & Power Co"
    assert pd.isna(mill["grid_kv"]) and mill["street"] == ""
    assert all(x == x.lower() for x in data.columns)
    zip_download.clear()
    assert len(Form860(2020)) == 2
    assert not zip_download, "cached data was downloaded again"

def test_filters(zip_download): # pylint: disable=unused-argument
    """states, sectors, and plants filters are applied"""
    assert Form860(2020,sectors=[6,7]).index.get_level_values("plant").tolist() == [10017]
    assert Form860(2020,states="AL").index.get_level_values("plant").tolist() == [2]
    assert len(Form860(2020,plants=[2,10017])) == 2

def test_raw(zip_download): # pylint: disable=unused-argument
    """raw=True keeps the EIA headers as text"""
    raw = Form860(2020,raw=True)
    assert isinstance(raw.index,pd.RangeIndex)
    assert "Plant Code" in raw.columns and "Transmission or Distribution System Owner ID" in raw.columns

@pytest.mark.parametrize("kwargs,error",[
    ({"year":2020,"month":8},ValueError),
    ({"year":2012},ValueError),
    ({"year":2020,"sectors":"7"},TypeError),
    ])
def test_arguments(no_network,kwargs,error): # pylint: disable=unused-argument
    """Annual data have no month; years before 2013 and bad filters are refused"""
    with pytest.raises(error):
        Form860(**kwargs)

def test_missing(fake_get):
    """No zip file at any URL raises RuntimeError"""
    fake_get(lambda url,params: (200,b"<!doctype html>"))
    with pytest.raises(RuntimeError,match="year=2020"):
        Form860(2020)

@pytest.mark.network
def test_live():
    """Form 860 plant data from EIA"""
    year = dt.datetime.now().year - 2
    data = Form860(year)
    assert len(data) > 5000
    assert data.index.is_unique
    assert set(data["sector"].unique()) <= set(range(1,8))
    assert len(Form860(year,sectors=7)) > 100
