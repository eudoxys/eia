# pylint: disable=line-too-long # docstring example output is wider than 100 columns
"""EIA Form 860 annual plant data accessor

The `Form860` class reads Schedule 2 (plant data) of the annual EIA Form 860
release. Unlike `eia.form860m.Form860m`, the annual plant file reports each
plant's primary purpose (NAICS code) and the transmission or distribution
system owner the plant is connected to, which for industrial and commercial
plants is usually the utility serving the host facility.

Example
-------

The following code

    from eia import Form860
    print(Form860(2023,states="KY",sectors=7)[["plant_name","naics","ba","td_owner_name"]])

outputs the industrial CHP plants in Kentucky

                                              plant_name   naics    ba               td_owner_name
    timestamp                 plant
    2023-01-01 00:00:00+00:00 54850  Cox Waste to Energy     321   PJM   Taylor County Rural E C C
                              55308         Calvert City  325188   TVA  Tennessee Valley Authority
                              55429       Kentucky Mills     322  MISO                Kenergy Corp

Sector codes
------------

EIA reports the plant sector as an integer code (`sector`) and a name
(`sector_name`):

  - `1`: Electric Utility
  - `2`: IPP Non-CHP
  - `3`: IPP CHP
  - `4`: Commercial Non-CHP
  - `5`: Commercial CHP
  - `6`: Industrial Non-CHP
  - `7`: Industrial CHP

Caveats
-------

- The annual file is published once a year, several months after the data
  year ends; EIA also posts an early release of the latest year, which this
  class does not read.

- Annual data have no month: `month` must be `None`, and the `timestamp`
  index level is the start of the data year.

- `naics` is the NAICS code of the plant's primary purpose as reported to
  EIA (often 2 to 6 digits), kept as text.

See also
--------

- [EIA Form 860 detailed data](https://www.eia.gov/electricity/data/eia860/)
"""

import re
from io import BytesIO
from zipfile import ZipFile
from warnings import warn

import pandas as pd

from eia.base import FormBase, cache_entry, check_year, check_bool, check_list, download

def _int(series:pd.Series) -> pd.Series:
    """@private Convert text to integers (missing or invalid values are 0)"""
    return pd.to_numeric(series,errors="coerce").fillna(0).astype(int)

def _float(series:pd.Series) -> pd.Series:
    """@private Convert text to floats (missing or invalid values are NaN)"""
    return pd.to_numeric(series,errors="coerce").astype(float)

def _str(series:pd.Series) -> pd.Series:
    """@private Convert text to stripped strings (missing values are `""`)"""
    return series.fillna("").astype(str).str.strip()

def annual_timestamp(year:int) -> pd.Timestamp:
    """@private Get the UTC timestamp of the beginning of a data year"""
    return pd.Timestamp(year=year,month=1,day=1,tz="UTC")

def check_annual(month) -> None:
    """@private Check that no month is given for an annual form

    Raises
    ------

      - `ValueError`: `month` is not `None`
    """
    if month is not None:
        raise ValueError(f"{month=} is not valid: annual data have no month (use month=None)")

def download_zip(urls:list[str],year:int) -> bytes:
    """@private Download the first of several URLs that serves a zip file

    EIA answers a request for a file that does not exist by redirecting to
    an HTML page with HTTP status 200, so a response that is not a zip file
    is skipped like a missing one (HTTP 404).

    Raises
    ------

      - `RuntimeError`: no URL serves a zip file, or a URL cannot be
        downloaded (see `eia.base.download()`)
    """
    for url in urls:
        req = download(url,missing_ok=True)
        if req is not None and req.content[:4] == b"PK\x03\x04":
            return req.content
    raise RuntimeError(f"{year=} no zip file found at any of {urls} (not published yet?)")

def read_text_cache(cache) -> pd.DataFrame|None:
    """@private Read a cached table as text (`None` if missing; an unreadable file is deleted)"""
    if not cache.exists():
        return None
    try:
        return pd.read_csv(cache.pathname,dtype=str,keep_default_na=False,na_values=[""])
    except Exception as err: # pylint: disable=broad-exception-caught
        warn(f"{cache.pathname=} {err=} - regenerating cache")
        cache.delete()
        return None

def zip_member(fh:ZipFile,pattern:str,year:int) -> str:
    """@private Find the zip file member whose base name matches a pattern

    Raises
    ------

      - `RuntimeError`: no member matches
    """
    regex = re.compile(pattern,re.IGNORECASE)
    names = [x for x in fh.namelist() if regex.fullmatch(x.split("/")[-1])]
    if not names:
        raise RuntimeError(f"{year=} no file matching '{pattern}' found in the EIA zip file")
    return names[0]

class Form860(FormBase):
    """The `Form860` class is a Pandas data frame loaded with Schedule 2
    (plant data) of the annual EIA Form 860.

    Index
    -----

      - `timestamp`: start of the data year (UTC)

      - `plant`: EIA plant id

    Columns
    -------

      - `utility`, `utility_name`: EIA id and name of the operating utility

      - `plant_name`: EIA plant name

      - `street`, `city`, `state`, `zip`, `county`: plant address

      - `latitude`, `longitude`: plant location in degrees

      - `nerc`: NERC region

      - `ba`, `ba_name`: balancing authority code and name

      - `naics`: NAICS code of the plant's primary purpose (text)

      - `regulatory`: regulatory status code

      - `sector`, `sector_name`: sector code and name (see the module
        documentation)

      - `td_owner`, `td_owner_name`, `td_owner_state`: EIA id, name and
        state of the transmission or distribution system owner the plant
        is connected to

      - `grid_kv`, `grid2_kv`, `grid3_kv`: grid voltages in kV

    Missing integers are `0`, missing floats are `NaN`, and missing text is
    `""`.

    If the `raw` argument is `True`, the EIA worksheet is returned with a
    default integer index, its original column names, and all values as
    strings.
    """

    # pylint: disable=invalid-name
    CACHE_VERSION = 1
    """@private Cache schema version (see `eia.base.cache_entry()`)"""

    FIRST_YEAR = 2013
    """First year read (earlier releases have other layouts)"""

    URLS = [
        "https://www.eia.gov/electricity/data/eia860/archive/xls/eia860{year}.zip",
        "https://www.eia.gov/electricity/data/eia860/xls/eia860{year}.zip",
        ]
    """URLs to try for the Form 860 zip file (archived years, then the latest year)"""

    PLANT_FILE = r"2___Plant_Y{year}\.xlsx"
    """Pattern of the plant workbook name in the zip file"""

    COLUMNS = {
        "Utility ID": ("utility",_int),
        "Utility Name": ("utility_name",_str),
        "Plant Code": ("plant",_int),
        "Plant Name": ("plant_name",_str),
        "Street Address": ("street",_str),
        "City": ("city",_str),
        "State": ("state",_str),
        "Zip": ("zip",_str),
        "County": ("county",_str),
        "Latitude": ("latitude",_float),
        "Longitude": ("longitude",_float),
        "NERC Region": ("nerc",_str),
        "Balancing Authority Code": ("ba",_str),
        "Balancing Authority Name": ("ba_name",_str),
        "Primary Purpose (NAICS Code)": ("naics",_str),
        "Regulatory Status": ("regulatory",_str),
        "Sector": ("sector",_int),
        "Sector Name": ("sector_name",_str),
        "Transmission or Distribution System Owner": ("td_owner_name",_str),
        "Transmission or Distribution System Owner ID": ("td_owner",_int),
        "Transmission or Distribution System Owner State": ("td_owner_state",_str),
        "Grid Voltage (kV)": ("grid_kv",_float),
        "Grid Voltage 2 (kV)": ("grid2_kv",_float),
        "Grid Voltage 3 (kV)": ("grid3_kv",_float),
        }
    """Table mapping EIA plant file columns to `Form860` columns"""

    INDEX = ["timestamp","plant"]
    """Index levels of the data frame"""

    def __init__(self,
        year:int|str,
        month:int|str|None=None,
        *,
        states:list[str]|None=None,
        sectors:list[int]|None=None,
        plants:list[int]|None=None,
        raw:bool=False,
        refresh:bool=False,
        ):
        """Construct EIA Form 860 plant data frame

        Arguments
        ---------

          - `year`: data year (2013 to the latest published year)

          - `month`: must be `None` (annual data)

          - `states`: state or states to include (`None` for all)

          - `sectors`: sector code or codes to include (`None` for all; see
            the module documentation)

          - `plants`: EIA plant id or ids to include (`None` for all)

          - `raw`: return the EIA worksheet unchanged (default `False`); the
            filters are ignored

          - `refresh`: refresh data cache (default `False`)

        Raises
        ------

          - `TypeError`: an argument has the wrong type

          - `ValueError`: `year` is not valid, or `month` is not `None`

          - `RuntimeError`: the zip file cannot be downloaded or read
        """
        # pylint: disable=too-many-arguments
        year = check_year(year,self.FIRST_YEAR)
        check_annual(month)
        states = check_list("states",states)
        sectors = check_list("sectors",sectors,int)
        plants = check_list("plants",plants,int)
        raw = check_bool("raw",raw)
        refresh = check_bool("refresh",refresh)

        data = self._worksheet(year,refresh=refresh)
        if raw:
            super().__init__(data)
            return

        missing = [x for x in self.COLUMNS if x not in data.columns]
        if missing:
            raise RuntimeError(f"{year=} plant file is missing columns {missing}")
        data = pd.DataFrame({name:convert(data[column])
            for column,(name,convert) in self.COLUMNS.items()})
        data = data[data["plant"] > 0]
        for column,values in {"state":states,"sector":sectors,"plant":plants}.items():
            if values is not None:
                data = data[data[column].isin(values)]
        data.insert(0,"timestamp",annual_timestamp(year))
        super().__init__(data.set_index(self.INDEX).sort_index())

    @classmethod
    def _worksheet(cls,year:int,refresh:bool=False) -> pd.DataFrame:
        """@private Load the plant worksheet with its EIA column names, as text (cached)"""
        cache = cache_entry("form860",f"{year}-plant-raw.csv.gz",version=cls.CACHE_VERSION)
        data = None if refresh else read_text_cache(cache)
        if data is not None:
            return data

        content = download_zip([x.format(year=year) for x in cls.URLS],year)
        try:
            with ZipFile(BytesIO(content),"r") as fh:
                name = zip_member(fh,cls.PLANT_FILE.format(year=year),year)
                with fh.open(name) as member:
                    data = pd.read_excel(member,header=None,dtype=str,engine="openpyxl")
        except RuntimeError:
            raise
        except Exception as err:
            raise RuntimeError(f"{year=} Form 860 zip file cannot be read ({err})") from err

        # the header is the first row that names the plant code (a title row precedes it)
        rows = [n for n in range(min(5,len(data))) if "Plant Code" in data.iloc[n].tolist()]
        if not rows:
            raise RuntimeError(f"{year=} plant file has no header row with 'Plant Code'")
        data.columns = [str(x).strip() for x in data.iloc[rows[0]]]
        data = data.iloc[rows[0]+1:].reset_index(drop=True)
        data.to_csv(cache.pathname,index=False,header=True,compression="gzip")
        return data
