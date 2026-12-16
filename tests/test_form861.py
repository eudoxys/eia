"""Form 861 (annual service territory, sales, and balancing authority) tests"""
import datetime as dt
import pandas as pd
import pytest
from eia.form861 import Form861Territory, Form861Sales, Form861BA
import samples

YEAR = pd.Timestamp("2020-01-01",tz="UTC")

@pytest.fixture
def zip_download(fake_get):
    """Serve the sample 2020 zip file from the first (archive) URL"""
    content = samples.form861_zip(2020)
    first = Form861Sales.URLS[0].format(year=2020)
    return fake_get(lambda url,params: (200,content) if url == first else (404,b""))

def test_territory(zip_download):
    """States and Territories sheets are stacked and the zip file is downloaded once"""
    data = Form861Territory(2020)
    assert list(data.index.names) == ["timestamp","utility","state","county"]
    assert len(data) == 4
    assert data.loc[(YEAR,15497,"PR","Adjuntas"),"utility_name"] == "PREPA"
    assert Form861Territory(2020,states="DE",utilities=5027).index \
        .get_level_values("county").tolist() == ["Kent","Sussex"]
    Form861Sales(2020)
    Form861BA(2020)
    assert len(zip_download) == 1, "zip file was downloaded more than once"

def test_sales(zip_download): # pylint: disable=unused-argument
    """Sales columns are named by sector and measure; duplicate keys are summed"""
    data = Form861Sales(2020)
    assert list(data.index.names) == ["timestamp","utility","state","ba","part","service"]
    assert data.index.is_unique and len(data) == 4
    assert data.loc[(YEAR,5027,"DE","PJM","C","Delivery"),"ind_energy_mwh"] == 20
    assert data.loc[(YEAR,88888,"TX","ERCO","D","Bundled"),"ind_energy_mwh"] == 3
    assert data.loc[(YEAR,15497,"PR","","A","Bundled"),"ind_energy_mwh"] == 5
    assert data.loc[(YEAR,5027,"DE","PJM","A","Bundled"),"ownership"] == "Investor Owned"
    for sector in ["res","com","ind","tra","tot"]:
        for measure in ["revenue_kusd","energy_mwh","customers_qty"]:
            assert f"{sector}_{measure}" in data.columns
    assert len(Form861Sales(2020,states="DE",bas="PJM")) == 2
    assert len(Form861Sales(2020,utilities=[88888])) == 1

def test_sales_raw(zip_download): # pylint: disable=unused-argument
    """raw=True names the columns but keeps every row and the text values"""
    raw = Form861Sales(2020,raw=True)
    assert isinstance(raw.index,pd.RangeIndex)
    assert len(raw) == 5 and "ind_energy_mwh" in raw.columns

def test_ba(zip_download): # pylint: disable=unused-argument
    """Balancing authorities by state"""
    data = Form861BA(2020)
    assert list(data.index.names) == ["timestamp","ba","state"]
    assert data.loc[(YEAR,"PJM","DE"),"ba_id"] == 14725
    assert Form861BA(2020,bas="ERCO").index.get_level_values("state").tolist() == ["TX"]
    assert "BA Code" in Form861BA(2020,raw=True).columns

@pytest.mark.parametrize("form",[Form861Territory,Form861Sales,Form861BA],ids=lambda x: x.__name__)
@pytest.mark.parametrize("kwargs",[{"year":2020,"month":1},{"year":2015}])
def test_arguments(no_network,form,kwargs): # pylint: disable=unused-argument
    """Annual data have no month; years before 2016 are refused"""
    with pytest.raises(ValueError):
        form(**kwargs)

def test_missing(fake_get):
    """No zip file at any URL raises RuntimeError (HTML pages are not zip files)"""
    fake_get(lambda url,params: (200,b"<!doctype html>"))
    with pytest.raises(RuntimeError,match="year=2020"):
        Form861BA(2020)

@pytest.mark.network
def test_live():
    """Form 861 tables from EIA"""
    year = dt.datetime.now().year - 2
    sales = Form861Sales(year)
    assert sales.index.is_unique and len(sales) > 2000
    assert 0.9e9 < sales["ind_energy_mwh"].sum() < 1.5e9, "industrial sales out of range (MWh)"
    territory = Form861Territory(year)
    assert territory.index.is_unique and len(territory) > 10000
    assert Form861BA(year).index.is_unique

@pytest.mark.network
def test_live_adjustments():
    """Adjustment (99999) rows add to reported sales: parts A, B and D sum to the Form 861m state totals"""
    # pylint: disable=import-outside-toplevel
    from eia.form861msales import Form861mSales
    year = dt.datetime.now().year - 2
    sales = Form861Sales(year).reset_index()
    sales = sales[sales["part"].isin(["A","B","D"])].groupby("state")["tot_energy_mwh"].sum()
    monthly = Form861mSales(year).reset_index().groupby("state")["tot_energy_mwh"].sum()
    both = pd.concat([sales,monthly],axis=1,keys=["annual","monthly"]).dropna()
    assert len(both) >= 50
    assert ((both["annual"]/both["monthly"]-1).abs() < 0.005).all(), "state totals do not match"
