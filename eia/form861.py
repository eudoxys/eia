# pylint: disable=line-too-long # docstring example output is wider than 100 columns
"""EIA Form 861 annual data accessors

The annual EIA Form 861 release contains several tables. This module reads
three of them:

  - `Form861Territory`: the counties in which each utility has distribution
    equipment (Service Territory table)

  - `Form861Sales`: retail revenue, sales and customers by utility, state,
    balancing authority and sector (Sales to Ultimate Customers table)

  - `Form861BA`: balancing authorities by state (Balancing Authority table)

Examples
--------

The following code

    from eia import Form861Territory, Form861Sales, Form861BA
    print(Form861Territory(2023,states="DE").head(4))
    print(Form861Sales(2023,states="DE",utilities=5027)[["utility_name","ind_energy_mwh","ind_customers_qty"]])
    print(Form861BA(2023,states="DE"))

outputs

                                                                  utility_name
    timestamp                 utility state county
    2023-01-01 00:00:00+00:00 3732    DE    Kent        Town of Clayton - (DE)
                              5027    DE    Kent                Delmarva Power
                                            New Castle          Delmarva Power
                                            Sussex              Delmarva Power
                                                                 utility_name  ind_energy_mwh  ind_customers_qty
    timestamp                 utility state ba  part service
    2023-01-01 00:00:00+00:00 5027    DE    PJM A    Bundled   Delmarva Power         79457.0               41.0
                                                C    Delivery  Delmarva Power       1017386.0               71.0
                                         ba_id                   ba_name
    timestamp                 ba  state
    2023-01-01 00:00:00+00:00 PJM DE     14725  PJM Interconnection, LLC

Caveats
-------

- Annual data have no month: `month` must be `None`, and the `timestamp`
  index level is the start of the data year.

- Releases before 2016 are Excel 97 workbooks with other column names and
  are not read.

- The Service Territory table lists counties in which a utility has
  distribution equipment. It approximates, but is not, a service-area map:
  several utilities can serve the same county.

- In the Sales table, EIA reports retail sales in parts: `A` (full service),
  `B` (energy only), `C` (delivery only) and `D` (bundled service by
  retail power marketers). EIA notes that state totals sum parts A, B, C
  and D for revenue, but only parts A, B and D for sales and customers,
  because part C delivers energy also reported in part B.

- Utility `99999` ("Adjustment {year}") rows are EIA's state, service type
  and balancing authority adjustments for non-respondents and
  customer-sited respondents. They add to the reported utilities (values
  can be negative) and do not replace any row: with them, the sum of parts
  A, B and D equals the state totals of `eia.Form861mSales` (checked for
  2018 to 2025: within 0.2% in 2018 and exactly from 2019; without them,
  US sales are 0.9% to 4% low). Include them in state totals and exclude
  them from utility-level analysis.

- EIA's withheld (`88888`) and adjustment (`99999`) utilities can report
  several rows with the same key; because the rows add, their values are
  summed.

See also
--------

- [EIA Form 861 detailed data](https://www.eia.gov/electricity/data/eia861/)
"""

from io import BytesIO
from zipfile import ZipFile

import pandas as pd

from eia.base import FormBase, cache_entry, check_year, check_bool, check_list
from eia.form860 import annual_timestamp, check_annual, download_zip, read_text_cache, zip_member

SECTORS = {
    "RESIDENTIAL": "res",
    "COMMERCIAL": "com",
    "INDUSTRIAL": "ind",
    "TRANSPORTATION": "tra",
    "TOTAL": "tot",
    }
"""@private Sales table sector names and column prefixes"""

MEASURES = {
    "Revenues": "revenue_kusd",
    "Sales": "energy_mwh",
    "Customers": "customers_qty",
    }
"""@private Sales table measures and column suffixes"""

class _Form861Base(FormBase):
    """@private Common download and cache handling for annual Form 861 tables"""

    # pylint: disable=invalid-name
    CACHE_VERSION = 1
    """@private Cache schema version (see `eia.base.cache_entry()`)"""

    FIRST_YEAR = 2016
    """First year read (earlier releases are Excel 97 workbooks with other headers)"""

    URLS = [
        "https://www.eia.gov/electricity/data/eia861/archive/zip/f861{year}.zip",
        "https://www.eia.gov/electricity/data/eia861/zip/f861{year}.zip",
        ]
    """URLs to try for the Form 861 zip file (archived years, then the latest year)"""

    TABLE = ""
    """@private Pattern of the table's workbook name in the zip file"""

    @classmethod
    def _zip(cls,year:int,refresh:bool=False) -> bytes:
        """@private Get the Form 861 zip file for a year (cached)"""
        cache = cache_entry("form861",f"{year}.zip",version=cls.CACHE_VERSION)
        if cache.exists() and not refresh:
            with open(cache.pathname,"rb") as fh:
                return fh.read()
        content = download_zip([x.format(year=year) for x in cls.URLS],year)
        with open(cache.pathname,"wb") as fh:
            fh.write(content)
        return content

    @classmethod
    def _sheets(cls,year:int,refresh:bool=False) -> dict[str,pd.DataFrame]:
        """@private Read every sheet of the table's workbook as text, without headers"""
        content = cls._zip(year,refresh=refresh)
        try:
            with ZipFile(BytesIO(content),"r") as fh:
                name = zip_member(fh,cls.TABLE.format(year=year),year)
                with fh.open(name) as member:
                    return pd.read_excel(member,sheet_name=None,header=None,dtype=str,
                        engine="openpyxl")
        except RuntimeError:
            raise
        except Exception as err:
            cache_entry("form861",f"{year}.zip",version=cls.CACHE_VERSION).delete()
            raise RuntimeError(f"{year=} Form 861 zip file cannot be read ({err}); "
                "the cached copy was deleted") from err

    @classmethod
    def _table(cls,year:int,name:str,build,refresh:bool=False) -> pd.DataFrame:
        """@private Get a table as text, from the cache or built with `build(year,refresh)`"""
        cache = cache_entry("form861",f"{year}-{name}.csv.gz",version=cls.CACHE_VERSION)
        data = None if refresh else read_text_cache(cache)
        if data is not None:
            return data
        data = build(year,refresh)
        data.to_csv(cache.pathname,index=False,header=True,compression="gzip")
        return data

    @staticmethod
    def _header(sheet:pd.DataFrame,label:str,year:int) -> int:
        """@private Find the header row: the first row that contains `label`"""
        for n in range(min(6,len(sheet))):
            if label in [str(x).strip() for x in sheet.iloc[n]]:
                return n
        raise RuntimeError(f"{year=} no header row with '{label}' found")

    @staticmethod
    def _data_rows(data:pd.DataFrame,year_column:str="Data Year") -> pd.DataFrame:
        """@private Keep rows whose data year is a number (drops footnotes)"""
        return data[pd.to_numeric(data[year_column],errors="coerce").notna()].reset_index(drop=True)

    def _finish(self,data:pd.DataFrame,year:int,index:list[str]):
        """@private Add the timestamp, set the index and initialize the frame"""
        data.insert(0,"timestamp",annual_timestamp(year))
        super().__init__(data.set_index(["timestamp"]+index).sort_index())

class Form861Territory(_Form861Base): # pylint: disable=too-many-ancestors
    """The `Form861Territory` class is a Pandas data frame loaded with the
    Form 861 Service Territory table: the counties, by state, in which each
    utility has distribution equipment.

    Index
    -----

      - `timestamp`: start of the data year (UTC)

      - `utility`: EIA utility id

      - `state`: state or territory code

      - `county`: county name as reported by EIA

    Columns
    -------

      - `utility_name`: EIA utility name

    If the `raw` argument is `True`, the States and Territories sheets are
    returned stacked, with their original column names, all values as
    strings, and a default integer index.
    """

    TABLE = r"Service_Territory_{year}\.xlsx"
    """@private Pattern of the workbook name in the zip file"""

    def __init__(self,
        year:int|str,
        month:int|str|None=None,
        *,
        states:list[str]|None=None,
        utilities:list[int]|None=None,
        raw:bool=False,
        refresh:bool=False,
        ):
        """Construct EIA Form 861 service territory data frame

        Arguments
        ---------

          - `year`: data year (2016 to the latest published year)

          - `month`: must be `None` (annual data)

          - `states`: state or states to include (`None` for all)

          - `utilities`: EIA utility id or ids to include (`None` for all)

          - `raw`: return the EIA table unchanged (default `False`)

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
        utilities = check_list("utilities",utilities,int)
        raw = check_bool("raw",raw)
        refresh = check_bool("refresh",refresh)

        data = self._table(year,"territory",self._build,refresh=refresh)
        if raw:
            super().__init__(data)
            return
        data = pd.DataFrame({
            "utility": pd.to_numeric(data["Utility Number"]).astype(int),
            "state": data["State"].fillna("").str.strip(),
            "county": data["County"].fillna("").str.strip(),
            "utility_name": data["Utility Name"].fillna("").str.strip(),
            })
        for column,values in {"state":states,"utility":utilities}.items():
            if values is not None:
                data = data[data[column].isin(values)]
        self._finish(data,year,["utility","state","county"])

    @classmethod
    def _build(cls,year:int,refresh:bool) -> pd.DataFrame:
        """@private Stack the States and Territories sheets"""
        frames = []
        for sheet in cls._sheets(year,refresh=refresh).values():
            row = cls._header(sheet,"Utility Number",year)
            data = sheet.iloc[row+1:].copy()
            data.columns = [str(x).strip() for x in sheet.iloc[row]]
            frames.append(cls._data_rows(data))
        return pd.concat(frames,ignore_index=True)

class Form861Sales(_Form861Base): # pylint: disable=too-many-ancestors
    """The `Form861Sales` class is a Pandas data frame loaded with the
    Form 861 Sales to Ultimate Customers table: annual retail revenue, sales
    and customers by utility, state, balancing authority, part and sector.

    Index
    -----

      - `timestamp`: start of the data year (UTC)

      - `utility`: EIA utility id

      - `state`: state or territory code

      - `ba`: balancing authority code (`""` if not reported)

      - `part`: EIA reporting part (`A`, `B`, `C` or `D`; see the module
        caveats)

      - `service`: service type (`Bundled`, `Energy` or `Delivery`)

    Columns
    -------

      - `utility_name`: EIA utility name

      - `ownership`: ownership type (e.g., `Investor Owned`, `Cooperative`)

      - `data_type`: `O` (observed) or `I` (imputed)

      - `{sector}_revenue_kusd`: revenue in thousands of US dollars

      - `{sector}_energy_mwh`: retail sales in MWh

      - `{sector}_customers_qty`: number of customers

    where `{sector}` is `res` (residential), `com` (commercial), `ind`
    (industrial), `tra` (transportation) or `tot` (total). Values EIA
    withholds or leaves blank are `NaN`.

    If the `raw` argument is `True`, the States and Territories sheets are
    returned stacked with a default integer index and all values as
    strings. Because EIA's headers span three rows, the columns are named
    as in the normal frame (the exception allowed for `Form861mSales`), and
    no rows are combined.
    """

    TABLE = r"Sales_Ult_Cust_{year}\.xlsx"
    """@private Pattern of the workbook name in the zip file"""

    KEYS = {
        "utility number": "utility",
        "utility name": "utility_name",
        "part": "part",
        "service type": "service",
        "state": "state",
        "ownership": "ownership",
        "ba code": "ba",
        }
    """@private Sales table key columns (labels lower case, `_` read as a space)"""

    def __init__(self,
        year:int|str,
        month:int|str|None=None,
        *,
        states:list[str]|None=None,
        bas:list[str]|None=None,
        utilities:list[int]|None=None,
        raw:bool=False,
        refresh:bool=False,
        ):
        """Construct EIA Form 861 sales to ultimate customers data frame

        Arguments
        ---------

          - `year`: data year (2016 to the latest published year)

          - `month`: must be `None` (annual data)

          - `states`: state or states to include (`None` for all)

          - `bas`: balancing authority code or codes to include (`None` for
            all)

          - `utilities`: EIA utility id or ids to include (`None` for all)

          - `raw`: return the EIA table with only its columns named (default
            `False`)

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
        bas = check_list("bas",bas)
        utilities = check_list("utilities",utilities,int)
        raw = check_bool("raw",raw)
        refresh = check_bool("refresh",refresh)

        data = self._table(year,"sales",self._build,refresh=refresh)
        if raw:
            super().__init__(data)
            return

        values = [f"{x}_{y}" for x in SECTORS.values() for y in MEASURES.values()]
        data = data.assign(
            utility=pd.to_numeric(data["utility"]).astype(int),
            **{x:data[x].fillna("").str.strip()
                for x in ["utility_name","part","service","state","ownership","ba","data_type"]},
            **{x:pd.to_numeric(data[x],errors="coerce").astype(float) for x in values},
            )
        for column,selected in {"state":states,"ba":bas,"utility":utilities}.items():
            if selected is not None:
                data = data[data[column].isin(selected)]
        index = ["utility","state","ba","part","service"]
        data = data.groupby(index,dropna=False).agg(
            {"utility_name":"first","ownership":"first","data_type":"first"}
            | {x:lambda s: s.sum(min_count=1) for x in values}).reset_index()
        self._finish(data[index+["utility_name","ownership","data_type"]+values],year,index)

    @classmethod
    def _build(cls,year:int,refresh:bool) -> pd.DataFrame: # pylint: disable=too-many-locals
        """@private Stack the States and Territories sheets with named columns"""
        frames = []
        for name,sheet in cls._sheets(year,refresh=refresh).items():
            if name.strip().lower() not in ("states","territories"):
                continue
            row = cls._header(sheet,"Utility Number",year)
            names = []
            sector = None
            for n,label in enumerate(str(x).strip() for x in sheet.iloc[row]):
                above = str(sheet.iloc[row-2,n]).strip().upper() if row >= 2 else ""
                measure = str(sheet.iloc[row-1,n]).strip() if row >= 1 else ""
                sector = SECTORS.get(above,sector)
                if measure in MEASURES and sector is not None:
                    names.append(f"{sector}_{MEASURES[measure]}")
                elif label.replace("_"," ").lower() in cls.KEYS:
                    names.append(cls.KEYS[label.replace("_"," ").lower()])
                elif label.startswith("Data Type"):
                    names.append("data_type")
                else:
                    names.append(label)
            data = sheet.iloc[row+1:].copy()
            data.columns = names
            expected = list(cls.KEYS.values())+["data_type"] \
                +[f"{x}_{y}" for x in SECTORS.values() for y in MEASURES.values()]
            missing = [x for x in expected if x not in names]
            if missing:
                raise RuntimeError(f"{year=} sales sheet '{name}' is missing columns {missing}")
            frames.append(cls._data_rows(data,"Data Year")[expected])
        if not frames:
            raise RuntimeError(f"{year=} sales workbook has no States or Territories sheet")
        return pd.concat(frames,ignore_index=True)

class Form861BA(_Form861Base): # pylint: disable=too-many-ancestors
    """The `Form861BA` class is a Pandas data frame loaded with the Form 861
    Balancing Authority table: the balancing authorities operating in each
    state.

    Index
    -----

      - `timestamp`: start of the data year (UTC)

      - `ba`: balancing authority code

      - `state`: state code

    Columns
    -------

      - `ba_id`: EIA balancing authority id

      - `ba_name`: balancing authority name

    If the `raw` argument is `True`, the EIA table is returned with its
    original column names, all values as strings, and a default integer
    index.
    """

    TABLE = r"Balancing_Authority_{year}\.xlsx"
    """@private Pattern of the workbook name in the zip file"""

    def __init__(self,
        year:int|str,
        month:int|str|None=None,
        *,
        states:list[str]|None=None,
        bas:list[str]|None=None,
        raw:bool=False,
        refresh:bool=False,
        ):
        """Construct EIA Form 861 balancing authority data frame

        Arguments
        ---------

          - `year`: data year (2016 to the latest published year)

          - `month`: must be `None` (annual data)

          - `states`: state or states to include (`None` for all)

          - `bas`: balancing authority code or codes to include (`None` for
            all)

          - `raw`: return the EIA table unchanged (default `False`)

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
        bas = check_list("bas",bas)
        raw = check_bool("raw",raw)
        refresh = check_bool("refresh",refresh)

        data = self._table(year,"ba",self._build,refresh=refresh)
        if raw:
            super().__init__(data)
            return
        data = pd.DataFrame({
            "ba": data["BA Code"].fillna("").str.strip(),
            "state": data["State"].fillna("").str.strip(),
            "ba_id": pd.to_numeric(data["BA ID"],errors="coerce").fillna(0).astype(int),
            "ba_name": data["Balancing Authority Name"].fillna("").str.strip(),
            })
        for column,values in {"state":states,"ba":bas}.items():
            if values is not None:
                data = data[data[column].isin(values)]
        self._finish(data,year,["ba","state"])

    @classmethod
    def _build(cls,year:int,refresh:bool) -> pd.DataFrame:
        """@private Read the balancing authority sheet"""
        sheet = next(iter(cls._sheets(year,refresh=refresh).values()))
        row = cls._header(sheet,"BA Code",year)
        data = sheet.iloc[row+1:].copy()
        data.columns = [str(x).strip() for x in sheet.iloc[row]]
        return cls._data_rows(data)
