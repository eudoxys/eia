"""Access Form 923 generation data

Example
-------

The following code

    from eia import Form923
    print(Form923(2020,8,fuels=["NG","WAT"],bas="CISO"))

outputs

                                                   gen_mwh
    timestamp                 state ba   fuel
    2020-08-01 00:00:00+00:00 CA    CISO NG    9013312.798
                                         WAT   1773947.542
                              NV    CISO NG     153002.000

Plant-level data is returned when `by="plant"`, e.g.,

    from eia import Form923
    print(Form923(2020,8,states="CA",fuels="WAT",by="plant"))

returns one row per plant, prime mover and fuel, indexed by `timestamp`,
`state`, `ba`, `plant`, `pm`, and `fuel`.

Caveats
-------

- Net generation can be negative (e.g., pumped storage, batteries, and plants
  whose station use exceeds output). `nonzero=True` removes only zero and
  missing values, not negative values.

- Plant id `99999` rows are EIA's "State-Fuel Level Increment" estimates for
  plants not surveyed monthly. They are included by default and can be
  excluded with `increments=False`.

See also
--------

- [EIA Form 923 Data Download](https://www.eia.gov/electricity/data/eia923/)
"""

import datetime as dt
import re
from io import BytesIO
from warnings import warn
from zipfile import ZipFile
import calendar

import pandas as pd

from eia.base import FormBase, cache_entry, check_year, check_month, check_bool, check_choice, \
    check_published, check_list, download_first

class Form923(FormBase):
    """Form923 DataFrame

    Index
    -----
    - `timestamp`: month and year of record
    - `state`: state to which record applies
    - `ba`: balancing authority to which record applies
    - `plant`: EIA plant id (only when `by="plant"`)
    - `pm`: EIA prime mover code (only when `by="plant"`)
    - `fuel`: fuel type to which record applies

    Columns
    -------
    - `gen_mwh`: total net energy production of record in MWh
    """
    FORM923_URLS = [
        "https://www.eia.gov/electricity/data/eia923/archive/xls/f923_{year}.zip",
        "https://www.eia.gov/electricity/data/eia923/xls/f923_{year}.zip",
        ]
    """URLs to try for Form 923 zip files (archived years, then recent years)"""

    FILENAME = r"EIA923_Schedules_2_3_4_5_M_\d\d_{year}"
    """Pattern of the start of the generation and fuel workbook name in the zip
    file (`M_12` for a complete year, the latest month published otherwise)"""

    PLANT_INCREMENT = 99999
    """Plant id EIA uses for state-fuel level increment estimates"""

    COLUMNS = {
        "plant id": "PLANT",
        "plant name": "NAME",
        "plant state": "STATE",
        "balancing authority code": "BA",
        "reported prime mover": "PM",
        "reported fuel type code": "FUEL",
        }
    """@private normalized raw header -> cache column name"""

    INDEX = {
        "ba": ["STATE","BA","FUEL"],
        "plant": ["STATE","BA","PLANT","PM","FUEL"],
        }
    """@private grouping columns by aggregation level"""

    def __init__(self,
        year:int|str,
        month:int|str|None=None,
        *,
        states:list[str]|None=None,
        bas:list[str]|None=None,
        fuels:list[str]|None=None,
        plants:list[int]|None=None,
        by:str="ba",
        increments:bool=True,
        nonzero:bool=True,
        precision:int=3,
        raw:bool=False,
        refresh:bool=False,
        ):
        """Construct Form923 data frame

        Arguments
        ---------
        - `year`: year of query (2008 to present, as `int` or `str`)
        - `month`: month to include (1 to 12, or a name or abbreviation such
          as `"Aug"`; `None` returns entire year)
        - `states`: state or states to include (`None` returns all states found)
        - `bas`: balancing authority or authorities to include (`None` returns
          all BAs found)
        - `fuels`: fuel type or types to include (`None` returns all fuel types
          found)
        - `plants`: plant id or ids to include (`None` returns all plants found)
        - `by`: aggregation level, `"ba"` (default) or `"plant"`
        - `increments`: include state-fuel level increment rows (plant `99999`)
        - `nonzero`: drop zero and missing values (negative values are kept)
        - `precision`: precision of cached data
        - `raw`: return the EIA "Page 1 Generation and Fuel Data" worksheet
          with its original column names, all values as strings, and a
          default integer index; when `month` is given, the monthly columns
          of the other months are omitted; the other filters are ignored
        - `refresh`: force cache refresh

        Raises
        ------
        - `TypeError`: an argument has the wrong type
        - `ValueError`: `year`, `month` or `by` is not valid, or the month (or,
          when `month` is `None`, every month of the year) is not published
          yet; for a year in progress, `month=None` returns only the months
          EIA has published
        """
        # pylint: disable=too-many-arguments,too-many-locals,too-many-branches

        # check arguments
        year = check_year(year,2008)
        if year >= dt.datetime.now().year-1:
            warn(f"{year=} may not be finalized yet")
        month = check_month(month,optional=True)
        if month is not None:
            check_published(year,month)
        check_choice("by",by,self.INDEX)
        states = check_list("states",states)
        bas = check_list("bas",bas)
        fuels = check_list("fuels",fuels)
        plants = check_list("plants",plants,int)
        increments = check_bool("increments",increments)
        nonzero = check_bool("nonzero",nonzero)
        raw = check_bool("raw",raw)
        refresh = check_bool("refresh",refresh)

        # raw worksheet
        if raw:
            df = self._workbook(year,refresh=refresh)
            if month is not None:
                name = calendar.month_name[month].lower()
                netgen = [x for x in df.columns if str(x).split()[0].lower() == "netgen"
                    and str(x).split()[-1].lower() == name]
                values = df[netgen]
                if netgen and (values.isna() | (values == ".")).all(axis=None):
                    self._unpublished(year,month)
                others = {calendar.month_name[x].lower() for x in range(1,13) if x != month}
                df = df[[x for x in df.columns if str(x).split()[-1].lower() not in others]]
            super().__init__(df)
            return

        # load plant-level data (cached)
        df = self._load(year,precision=precision,refresh=refresh)

        # months EIA has published (a year in progress has empty columns for
        # the months after the latest one published)
        published = [x for x in df.columns if x.startswith(f"{year}-") and df[x].notna().any()]
        if month is not None and f"{year}-{month:02d}" not in published:
            self._unpublished(year,month)
        if not published:
            self._unpublished(year,None)

        # select plant-level rows before aggregating
        if not increments:
            df = df.loc[df["PLANT"]!=self.PLANT_INCREMENT]
        if plants is not None:
            df = df.loc[df["PLANT"].isin(plants)]

        # aggregate to requested level
        months = [f"{year}-{month:02d}"] if month else published
        index = self.INDEX[by]
        df = df.groupby(index,dropna=False)[months].sum(min_count=1).reset_index().melt(
            id_vars=index,
            value_vars=months,
            var_name="month",
            value_name="gen_mwh",
            ).rename({x:x.lower() for x in index},axis=1)

        # select non-zero values if specified
        if nonzero:
            df = df[(df["gen_mwh"]!=0) & df["gen_mwh"].notna()]

        # select states, balancing authorities, and fuels
        for column,values in {"state":states,"ba":bas,"fuel":fuels}.items():
            if values is not None:
                df = df.loc[df[column].isin(values)]

        # make date/time index
        df = df.assign(timestamp=pd.DatetimeIndex([f"{x}-01 00:00:00+0000" for x in df["month"]]))

        # construct final data frame
        df = df.set_index(["timestamp"]+[x.lower() for x in index])
        super().__init__(df[["gen_mwh"]].sort_index())

    @staticmethod
    def _unpublished(year:int,month:int|None):
        """@private Raise the error for a period with no data in the EIA file"""
        raise ValueError(f"{year=} {month=} is not available in the EIA Form 923 data "
            "(not yet published by EIA, or use refresh=True to download a newer file)")

    @classmethod
    def _workbook(cls,year:int,refresh:bool=False) -> pd.DataFrame:
        """@private Load the EIA generation and fuel worksheet for a year

        Returns the worksheet with its original column names and all values
        as strings (cached).
        """
        cache = cache_entry("form923",f"{year}-raw.csv.gz",version=1)
        if cache.exists() and not refresh:
            try:
                return pd.read_csv(cache.pathname,dtype=str,keep_default_na=False,na_values=[""])
            except Exception as err: # pylint: disable=broad-exception-caught
                warn(f"{cache.pathname=} {err=} - regenerating cache")
                cache.delete()

        # download from EIA
        try:
            content = download_first([x.format(year=year) for x in cls.FORM923_URLS],zip_only=True)
        except RuntimeError as err:
            raise RuntimeError(f"{year=} {err}") from err

        # extract data
        with ZipFile(BytesIO(content),"r") as fh:
            prefix = cls.FILENAME.format(year=year)
            names = [x for x in fh.namelist() if re.match(prefix,x) and x.endswith(".xlsx")]
            if not names:
                raise RuntimeError(f"no file matching {prefix=} found for {year=}")
            df = pd.read_excel(fh.open(names[0]),skiprows=5,dtype=str)

        # save data to cache
        df.to_csv(cache.pathname,index=False,header=True,compression="gzip")
        return df

    @classmethod
    def _load(cls,year:int,precision:int=3,refresh:bool=False) -> pd.DataFrame:
        """@private Load plant-level monthly net generation for a year

        Returns a data frame with columns `PLANT`, `NAME`, `STATE`, `BA`, `PM`,
        `FUEL`, and one column per month named `YYYY-MM`.
        """
        cache = cache_entry("form923",f"{year}.csv.gz",version=1)
        if cache.exists() and not refresh:
            try:
                return pd.read_csv(cache.pathname,
                    dtype={"STATE":str,"BA":str,"PM":str,"FUEL":str,"NAME":str},
                    keep_default_na=False,
                    na_values=[""],
                    )
            except Exception as err: # pylint: disable=broad-exception-caught
                warn(f"{cache.pathname=} {err=} - regenerating cache")
                cache.delete()

        df = cls._workbook(year,refresh=refresh)

        # normalize headers (e.g., "Reported\\nFuel Type Code" -> "reported fuel type code")
        df.columns = [" ".join(str(x).split()).lower() for x in df.columns]
        months = {f"netgen {calendar.month_name[x].lower()}":f"{year}-{x:02d}" for x in range(1,13)}
        missing = [x for x in list(cls.COLUMNS)+list(months) if x not in df.columns]
        if missing:
            raise RuntimeError(f"{year=} workbook is missing columns {missing}")
        df = df[list(cls.COLUMNS)+list(months)].rename(cls.COLUMNS|months,axis=1)
        df["PLANT"] = df["PLANT"].astype(int)
        df[list(months.values())] = df[list(months.values())].apply(
            pd.to_numeric,errors="coerce").astype(float).round(precision)

        # save data to cache
        df.to_csv(cache.pathname,index=False,header=True,compression="gzip")
        return df
