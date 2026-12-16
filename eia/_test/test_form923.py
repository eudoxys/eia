"""Form 923 tests"""
import os
import datetime as dt
import warnings
import pandas as pd
import pytest
from eia.form923 import Form923
import samples

DATA = os.path.join(os.path.dirname(__file__),"data")
"""Folder holding reduced copies of EIA Form 923 zip files (see `data/README.md`)"""

@pytest.fixture
def zip_download(fake_get):
    """Serve the sample 2020 zip file from the second (recent years) URL"""
    content = samples.form923_zip(2020)
    second = Form923.FORM923_URLS[1].format(year=2020)
    return fake_get(lambda url,params: (200,content) if url == second else (404,b""))

def test_zip(zip_download):
    """The zip file is downloaded from the first URL that exists and parsed"""
    data = Form923(2020,8)
    assert [x[0] for x in zip_download] == [x.format(year=2020) for x in Form923.FORM923_URLS]
    assert list(data.index.names) == ["timestamp","state","ba","fuel"]
    assert list(data.columns) == ["gen_mwh"]
    august = pd.Timestamp("2020-08-01",tz="UTC")
    assert data.loc[(august,"CA","CISO","WAT"),"gen_mwh"] == 10
    assert data.loc[(august,"CA","CISO","NG"),"gen_mwh"] == 20

    # second call uses the cache
    zip_download.clear()
    assert len(Form923(2020)) == 24
    assert not zip_download, "cached data was downloaded again"

def test_plants(zip_download): # pylint: disable=unused-argument
    """by="plant" keeps plant and prime mover, and plants filters"""
    data = Form923(2020,8,by="plant",plants=6099)
    assert list(data.index.names) == ["timestamp","state","ba","plant","pm","fuel"]
    assert data.index[0][3:] == (6099,"HY","WAT")
    assert data["gen_mwh"].tolist() == [10]

def test_filters(zip_download): # pylint: disable=unused-argument
    """fuels filter is applied"""
    data = Form923(2020,8,fuels="NG")
    assert data.index.get_level_values("fuel").tolist() == ["NG"]

def test_raw(zip_download): # pylint: disable=unused-argument
    """raw=True keeps the EIA headers and only the requested month"""
    raw = Form923(2020,8,raw=True)
    assert isinstance(raw.index,pd.RangeIndex)
    assert "Netgen\nAugust" in raw.columns and "Netgen\nJuly" not in raw.columns

def test_html_redirect(fake_get):
    """A missing archive file redirected to HTML (HTTP 200) is skipped (#55)"""
    content = samples.form923_zip(2020)
    second = Form923.FORM923_URLS[1].format(year=2020)
    calls = fake_get(lambda url,params: (200,content) if url == second
        else (200,b"<!doctype html>"))
    data = Form923(2020,8)
    assert len(data) > 0
    assert [x[0] for x in calls] == [x.format(year=2020) for x in Form923.FORM923_URLS]

@pytest.fixture
def partial_year(fake_get):
    """Serve a 2020 zip file published through September, named like a year in progress"""
    content = samples.form923_zip(2020,"M_09_{year}_18NOV{year}",published=9)
    return fake_get(lambda url,params: (200,content))

def test_partial_year(partial_year): # pylint: disable=unused-argument
    """A year in progress names its workbook after the latest month (#55)"""
    assert len(Form923(2020,9)) > 0

def test_partial_year_whole(partial_year): # pylint: disable=unused-argument
    """month=None returns only the months published, even with nonzero=False"""
    for nonzero in [True,False]:
        data = Form923(2020,nonzero=nonzero)
        months = data.index.get_level_values("timestamp").month.unique().tolist()
        assert months == list(range(1,10))
        assert data["gen_mwh"].notna().all()

@pytest.mark.parametrize("raw",[False,True])
def test_unpublished_month(partial_year,raw): # pylint: disable=unused-argument
    """A month EIA has not published raises ValueError instead of an empty table"""
    with pytest.raises(ValueError,match="month=10 is not available"):
        Form923(2020,10,raw=raw)

def test_unpublished_year(fake_get):
    """A file with no month published raises ValueError"""
    content = samples.form923_zip(2020,"M_00_{year}",published=0)
    fake_get(lambda url,params: (200,content))
    with pytest.raises(ValueError,match="month=None is not available"):
        Form923(2020)

def test_missing(fake_get):
    """No zip file at any URL raises RuntimeError"""
    fake_get(lambda url,params: (404,b""))
    with pytest.raises(RuntimeError,match="year=2020"):
        Form923(2020,8)

@pytest.mark.network
def test_live():
    """Form 923 data from EIA by BA and by plant"""
    year = dt.datetime.now().year - 2
    data = Form923(year,8)
    assert len(data) > 0
    assert list(data.index.names) == ["timestamp","state","ba","fuel"]
    plants = Form923(year,8,by="plant")
    assert len(plants) > 0
    assert list(plants.index.names) == ["timestamp","state","ba","plant","pm","fuel"]
    assert abs(plants["gen_mwh"].sum() - data["gen_mwh"].sum()) < 1, "plant total does not match BA total"

@pytest.fixture
def eia_copies(fake_get):
    """Serve the reduced EIA copies in `data/` from the URLs where EIA publishes them

    2024 is a final year in the archive (first URL); 2026 is a year in
    progress, published through September, in the recent years folder
    (second URL). Every other URL returns 404.
    """
    urls = {
        Form923.FORM923_URLS[0].format(year=2024): "f923_2024.zip",
        Form923.FORM923_URLS[1].format(year=2026): "f923_2026.zip",
        }
    def serve(url,params): # pylint: disable=unused-argument
        if url not in urls:
            return (404,b"")
        with open(os.path.join(DATA,urls[url]),"rb") as fh:
            return (200,fh.read())
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore",message="year=.* may not be finalized yet")
        yield fake_get(serve)

def test_eia_final_year(eia_copies):
    """A final EIA year is read from the archive with all months and both aggregations"""
    data = Form923(2024)
    assert [x[0] for x in eia_copies] == [Form923.FORM923_URLS[0].format(year=2024)]
    assert list(data.index.names) == ["timestamp","state","ba","fuel"]
    months = data.index.get_level_values("timestamp").unique()
    assert months.tolist() == pd.date_range("2024-01-01",periods=12,freq="MS",tz="UTC").tolist()
    august = data.loc[pd.Timestamp("2024-08-01",tz="UTC")]
    assert august.loc[("CA","CISO","NG"),"gen_mwh"] > 0
    assert august.loc[("WA","BPAT","WAT"),"gen_mwh"] > 0
    plants = Form923(2024,8,by="plant")
    assert list(plants.index.names) == ["timestamp","state","ba","plant","pm","fuel"]
    assert abs(plants["gen_mwh"].sum() - august["gen_mwh"].sum()) < 1, \
        "plant total does not match BA total"
    assert eia_copies[1:] == [], "cached data was downloaded again"

def test_eia_filters(eia_copies): # pylint: disable=unused-argument
    """States, BAs, fuels, and plants filters select the same rows as pandas"""
    data = Form923(2024,8)
    selected = Form923(2024,8,states="CA",bas="CISO",fuels=["NG","WAT"])
    expected = data.loc[(slice(None),"CA","CISO",["NG","WAT"]),:]
    pd.testing.assert_frame_equal(selected,expected)
    plants = Form923(2024,8,by="plant",plants=[6099])
    assert plants.index.get_level_values("plant").unique().tolist() == [6099]

def test_eia_increments(eia_copies): # pylint: disable=unused-argument
    """State-fuel increment estimates (plant 99999) are kept unless increments=False"""
    def has_increments(data):
        return (data.index.get_level_values("plant") == Form923.PLANT_INCREMENT).any()
    assert has_increments(Form923(2024,8,by="plant"))
    assert not has_increments(Form923(2024,8,by="plant",increments=False))

def test_eia_raw(eia_copies): # pylint: disable=unused-argument
    """raw=True keeps the EIA headers and only the requested month"""
    raw = Form923(2024,8,raw=True)
    assert "Netgen\nAugust" in raw.columns and "Netgen\nJuly" not in raw.columns
    assert "Plant Id" in raw.columns

def test_eia_year_in_progress(eia_copies):
    """A year in progress is read from the recent years folder through its latest month (#55)"""
    data = Form923(2026)
    assert [x[0] for x in eia_copies] == [x.format(year=2026) for x in Form923.FORM923_URLS]
    months = data.index.get_level_values("timestamp").month.unique().tolist()
    assert months == list(range(1,10))
    assert len(Form923(2026,9)) > 0
    for raw in [False,True]:
        with pytest.raises(ValueError,match="month=10 is not available"):
            Form923(2026,10,raw=raw)
