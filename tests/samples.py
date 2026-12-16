"""Small synthetic EIA data files used by the offline tests

Each function writes (or returns) a minimal copy of an EIA source file with
the same layout as the real one, so that the parsing code can be tested
without network access.
"""
import io
import os
import zipfile
import datetime as dt
import pandas as pd
from eia.form860m import Form860m

def form860m_workbook(year:int,month:int,rows:list[dict],subset:str="Operating") -> bytes:
    """Form 860m generator workbook with one subset sheet

    Rows are dicts keyed by EIA column names. Workbooks before November 2020
    have one title row above the header; later workbooks have two.
    """
    skip = 2 if year > 2020 or (year == 2020 and month > 10) else 1
    columns = list(dict.fromkeys(x for row in rows for x in row))
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer,engine="openpyxl") as writer:
        pd.DataFrame([["title"]+[""]*(len(columns)-1)]*skip + [columns]
                + [[row.get(x,"") for x in columns] for row in rows]
                + [["footnote"]+[""]*(len(columns)-1)]) \
            .to_excel(writer,sheet_name=subset,index=False,header=False)
    return buffer.getvalue()

def form861m_workbook(pathname:str,year:int,months:list[int]):
    """Write a Form 861m small-scale solar workbook containing only the given months"""
    rows = [["header"]*12]*4 + [[year,month,state,"E",1,2,3,6,10,20,30,60]
        for month in months for state in ["CA","WA"]]
    pd.DataFrame(rows).to_excel(pathname,
        sheet_name="Monthly Totals- States",
        index=False,
        header=False,
        )

def form861msales_workbook(rows:list[tuple]) -> bytes:
    """Form 861m sales and revenue workbook (three header rows)

    Rows are `(year,month,state,status,revenue,sales,customers,price)` for the
    residential sector; a footnote row with no status is appended.
    """
    header = [
        ["","","","","RESIDENTIAL","RESIDENTIAL","RESIDENTIAL","RESIDENTIAL"],
        ["","","","","Revenue","Sales","Customers","Price"],
        ["Year","Month","State","Data Status","Thousand Dollars","Megawatthours","Count","Cents/kWh"],
        ]
    footnote = [["Source: EIA",None,None,None,None,None,None,None]]
    buffer = io.BytesIO()
    pd.DataFrame(header + [list(x) for x in rows] + footnote) \
        .to_excel(buffer,index=False,header=False,engine="openpyxl")
    return buffer.getvalue()

FORM923_ROWS = [[6099,"Hydro","CA","CISO","HY","WAT"],[286,"Gas","CA","CISO","CT","NG"]]
"""Plants in the sample Form 923 data (net generation 10 and 20 MWh per month)"""

def form923_table(year:int,published:int=12) -> pd.DataFrame:
    """Form 923 generation and fuel worksheet with the original EIA headers

    Months after `published` hold EIA's `"."` placeholder, as in a year in
    progress
    """
    months = [dt.date(year,x,1).strftime("%B") for x in range(1,13)]
    columns = ["Plant Id","Plant Name","Plant State","Balancing\nAuthority Code",
        "Reported\nPrime Mover","Reported\nFuel Type Code"] \
        + [f"Quantity\n{x}" for x in months] + [f"Netgen\n{x}" for x in months]
    def values(text):
        return [text]*published + ["."]*(12-published)
    return pd.DataFrame([x + values("1") + values(str(10*(n+1)))
        for n,x in enumerate(FORM923_ROWS)],columns=columns)

def form923_zip(year:int,name:str="M_12_{year}_Final",published:int=12) -> bytes:
    """Form 923 zip file containing the generation and fuel workbook

    `name` is the end of the workbook name (a year in progress is named
    after its latest month, e.g. `M_09_{year}_18NOV{year}`); see
    `form923_table()` for `published`
    """
    table = form923_table(year,published)
    sheet = io.BytesIO()
    pd.DataFrame([["title"]+[""]*(len(table.columns)-1)]*5 + [list(table.columns)]
            + table.values.tolist()) \
        .to_excel(sheet,index=False,header=False,engine="openpyxl")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer,"w") as fh:
        fh.writestr(f"EIA923_Schedules_2_3_4_5_{name.format(year=year)}.xlsx",sheet.getvalue())
        fh.writestr("readme.txt","other file")
    return buffer.getvalue()

def form930_records(year:int,month:int,respondent:str,column:str,codes:list[str]) -> list[dict]:
    """Form 930 API records for one month (UTC hour-ending periods)"""
    start = pd.Timestamp(year=year,month=month,day=1,hour=1)
    hours = pd.date_range(start,start+pd.DateOffset(months=1)-pd.Timedelta(hours=1),freq="h")
    return [{"period":x.strftime("%Y-%m-%dT%H"),"respondent":respondent,column:c,"value":1.0}
        for x in hours for c in codes]

def form930_balance(year:int,half:str,bas:dict[str,str],fuels:bool=True) -> bytes:
    """Form 930 six-month balance file for balancing authorities `{code: region}`

    Values are reported for every UTC hour-ending in the half-year with local
    time 8 hours behind UTC. Demand is 5, net generation is `"1,004"` for the
    first BA and 4 otherwise, total interchange is -1, and the adjusted
    demand is 99. With `fuels`, `Coal` is 1000 for the first BA
    (written with a thousands separator) and 1 otherwise, `Solar` is the UTC
    hour-ending, and the other energy sources are empty.
    """
    start = pd.Timestamp(year=year,month=1 if half == "Jan_Jun" else 7,day=1,hour=1)
    hours = pd.date_range(start,start+pd.DateOffset(months=6)-pd.Timedelta(hours=1),freq="h")
    sources = ["Coal","Natural Gas","Nuclear","All Petroleum Products",
        "Hydropower and Pumped Storage","Solar","Wind","Other Fuel Sources","Unknown Fuel Sources"]
    header = ["Balancing Authority","Data Date","Hour Number","Local Time at End of Hour",
        "UTC Time at End of Hour","Demand (MW)","Net Generation (MW)","Total Interchange (MW)",
        "Demand (MW) (Adjusted)"]
    if fuels:
        header += [f"Net Generation (MW) from {x}" for x in sources]
        header += [f"Net Generation (MW) from {x} (Adjusted)" for x in sources]
    header += ["Region"]
    lines = [",".join(f'"{x}"' for x in header)]
    for n,(ba,region) in enumerate(bas.items()):
        for hour in hours:
            local = hour - pd.Timedelta(hours=8)
            row = [ba,local.strftime("%m/%d/%Y"),str(local.hour or 24),
                local.strftime("%m/%d/%Y %-I:%M:%S %p"),hour.strftime("%m/%d/%Y %-I:%M:%S %p"),
                "5",'"1,004"' if n == 0 else "4","-1","99"]
            if fuels:
                values = ['"1,000"' if n == 0 else "1"] + [""]*4 + [str(hour.hour)] + [""]*3
                row += values + ["99"]*len(sources)
            row += [region]
            lines.append(",".join(row))
    return ("\n".join(lines)+"\n").encode()

def form930_reference(*codes:str) -> bytes:
    """Form 930 reference workbook containing the given BA codes"""
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer,engine="openpyxl") as writer:
        pd.DataFrame({"BA Code":list(codes)}).to_excel(writer,sheet_name="BAs",index=False)
        pd.DataFrame({"Region/Country Code":["CAL"]}).to_excel(writer,sheet_name="Regions",index=False)
    return buffer.getvalue()

def sales_table(years=(2021,2022),months=range(1,13),states=("CA","WA")) -> pd.DataFrame:
    """Form 861m sales table as cached in memory by `eia.form861msales`"""
    return pd.DataFrame([{"year":y,"month":m,"state":s,"status":"Final","tot_energy_mwh":1.0}
        for y in years for m in months for s in states])

def write_cache_files(cachedir:str):
    """Write cache files for August 2020 for every form under `cachedir`"""
    base = os.path.join(cachedir,"eia","1")

    # Form 860m: workbook placeholder and subset cache with EIA headers
    form860m = os.path.join(cachedir,"eia",str(Form860m.CACHE_VERSION),"form860m")
    os.makedirs(form860m)
    with open(os.path.join(form860m,"2020-08.xlsx"),"wb") as fh:
        fh.write(b"placeholder")
    pd.DataFrame({
        "Entity ID":[1,1],"Entity Name":["Owner","Owner"],"Plant ID":[10,10],
        "Plant Name":["Plant","Plant"],"Plant State":["CA","CA"],"Generator ID":["G2","G1"],
        "Balancing Authority Code":["CISO","CISO"],"Nameplate Capacity (MW)":[5.0,7.5],
        "Energy Source Code":["SUN","NG"],"Prime Mover Code":["PV","GT"],"Operating Year":[2019,2001],
        }).to_csv(os.path.join(form860m,"2020-08-operating.csv.gz"),index=False,compression="gzip")

    # Form 861m: workbook with two months
    os.makedirs(os.path.join(base,"form861m"))
    form861m_workbook(os.path.join(base,"form861m","2020.xlsx"),2020,[7,8])

    # Form 923: raw worksheet cache with the original EIA headers
    os.makedirs(os.path.join(base,"form923"))
    form923_table(2020).to_csv(os.path.join(base,"form923","2020-raw.csv.gz"),
        index=False,compression="gzip")

    # Form 930: API records cache
    for route,column,codes in [("region-data","type",["D","NG","TI"]),
            ("fuel-type-data","fueltype",["NG","WAT"])]:
        os.makedirs(os.path.join(base,"form930",route))
        pd.DataFrame(form930_records(2020,8,"CAL",column,codes)).to_csv(
            os.path.join(base,"form930",route,"CAL-2020-08.csv.gz"),index=False,compression="gzip")

FORM860_PLANTS = [
    {"Utility ID":"195","Utility Name":"Utility","Plant Code":"2","Plant Name":"Dam","State":"AL",
        "County":"Tuscaloosa","Latitude":"33.4","Longitude":"-87.3","Balancing Authority Code":"SOCO",
        "Primary Purpose (NAICS Code)":"22","Sector":"1","Sector Name":"Electric Utility",
        "Transmission or Distribution System Owner ID":"195",
        "Transmission or Distribution System Owner":"Utility","Grid Voltage (kV)":"115"},
    {"Utility ID":"900","Utility Name":"Mill Co","Plant Code":"10017","Plant Name":"Mill","State":"VA",
        "County":"King William","Latitude":"37.5","Longitude":"-76.8","Balancing Authority Code":"PJM",
        "Primary Purpose (NAICS Code)":"322","Sector":"7","Sector Name":"Industrial CHP",
        "Transmission or Distribution System Owner ID":"19876",
        "Transmission or Distribution System Owner":"Virginia Electric & Power Co",
        "Grid Voltage (kV)":""},
    ]
"""Plants in the sample Form 860 plant file (EIA column names)"""

def _workbook(sheets:dict[str,list[list]]) -> bytes:
    """Excel workbook with the given rows (no header) in each sheet"""
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer,engine="openpyxl") as writer:
        for name,rows in sheets.items():
            pd.DataFrame(rows).to_excel(writer,sheet_name=name,index=False,header=False)
    return buffer.getvalue()

def _zip(files:dict[str,bytes]) -> bytes:
    """Zip file with the given members"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer,"w") as fh:
        for name,content in files.items():
            fh.writestr(name,content)
    return buffer.getvalue()

def form860_zip(year:int) -> bytes:
    """Form 860 zip file with a plant workbook (one title row above the header)"""
    from eia.form860 import Form860 # pylint: disable=import-outside-toplevel
    columns = list(Form860.COLUMNS)
    rows = [[f"{year} Form EIA-860 Data - Schedule 2"]+[""]*(len(columns)-1), columns] \
        + [[x.get(c,"") for c in columns] for x in FORM860_PLANTS]
    return _zip({f"2___Plant_Y{year}.xlsx":_workbook({"Plant":rows}),
        f"3_1_Generator_Y{year}.xlsx":b"other file"})

def form861_zip(year:int) -> bytes:
    """Form 861 zip file with service territory, sales, and balancing authority workbooks

    Sales rows: utility 5027 (DE, PJM) parts A and C with 10 and 20 MWh of
    industrial sales, and two withheld utility 88888 rows (TX, ERCO) with 1
    and 2 MWh that share a key; a footnote row ends the sheet.
    """
    territory = {"Counties_States":[["Data Year","Utility Number","Utility Name","State","County"],
            [year,5027,"Delmarva Power","DE","Kent"],[year,5027,"Delmarva Power","DE","Sussex"],
            [year,3732,"Town of Clayton - (DE)","DE","Kent"]],
        "Counties_Territories":[["Data Year","Utility Number","Utility Name","State","County"],
            [year,15497,"PREPA","PR","Adjuntas"]]}
    sectors = ["RESIDENTIAL","COMMERCIAL","INDUSTRIAL","TRANSPORTATION","TOTAL"]
    keys = ["Data Year","Utility Number","Utility Name","Part","Service Type",
        "Data Type\nO = Observed\nI = Imputed","State","Ownership","BA Code"]
    top = ["Utility Characteristics"]+[""]*8 + [x for s in sectors for x in [s,"",""]]
    middle = [""]*9 + ["Revenues","Sales","Customers"]*5
    header = keys + ["Thousand Dollars","Megawatthours","Count"]*5
    def row(utility,name,part,service,state,ba,ind):
        values = [1,2,3, 1,2,3, 1,ind,3, 0,0,0, 3,2+ind,9]
        return [year,utility,name,part,service,"O",state,"Investor Owned",ba]+values
    states = [top,middle,header,
        row(5027,"Delmarva Power","A","Bundled","DE","PJM",10),
        row(5027,"Delmarva Power","C","Delivery","DE","PJM",20),
        row(88888,"Withheld","D","Bundled","TX","ERCO",1),
        row(88888,"Withheld","D","Bundled","TX","ERCO",2),
        ["To calculate a state or the US total, sum Parts (A,B,C & D)"]+[""]*23]
    territories = [top,middle,header,row(15497,"PREPA","A","Bundled","PR","",5)]
    balancing = [["Data Year","BA ID","BA Code","State","Balancing Authority Name"],
        [year,14725,"PJM","DE","PJM Interconnection, LLC"],
        [year,5723,"ERCO","TX","Electric Reliability Council of Texas, Inc."]]
    return _zip({
        f"Service_Territory_{year}.xlsx":_workbook(territory),
        f"Sales_Ult_Cust_{year}.xlsx":_workbook({"States":states,"Territories":territories,
            "Decoupled":[["other"]]}),
        f"Sales_Ult_Cust_CS_{year}.xlsx":_workbook({"States":[["customer sited"]]}),
        f"Balancing_Authority_{year}.xlsx":_workbook({"Balancing Authority":balancing}),
        })
