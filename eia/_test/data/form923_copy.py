"""Write a reduced copy of a Form 923 zip file for the eia tests

Keeps the generation and fuel workbook only, and in it only the first
worksheet ("Page 1 Generation and Fuel Data") with its five title rows, its
header row, every data row, and the columns that `eia.Form923` reads.
Usage: python3 eia/_test/data/form923_copy.py SOURCE.zip DEST.zip (see README.md)
"""
import io
import re
import sys
import zipfile
import openpyxl

KEEP = re.compile(r"^(plant id|plant name|plant state|balancing authority code|"
    r"reported prime mover|reported fuel type code|netgen \w+)$")

def read_sheet(src):
    """Read the workbook name, first worksheet title, and its rows from a Form 923 zip file"""
    with zipfile.ZipFile(src) as zin:
        name = [x for x in zin.namelist() if re.match(r"EIA923_Schedules_2_3_4_5_M_\d\d_",x)][0]
        ws = openpyxl.load_workbook(io.BytesIO(zin.read(name)),read_only=True).worksheets[0]
        return name,ws.title,list(ws.iter_rows(values_only=True))

def main(src,dst):
    """Write the reduced copy of `src` to `dst`"""
    name,title,rows = read_sheet(src)
    header = rows[5]
    keep = [n for n,x in enumerate(header) if x and KEEP.match(" ".join(str(x).split()).lower())]
    assert len(keep) == 18, [header[n] for n in keep]
    out = openpyxl.Workbook(write_only=True)
    sheet = out.create_sheet(title)
    for n,row in enumerate(rows):
        if n < 5:
            sheet.append([row[0]])  # title rows: first cell only
        else:
            sheet.append([row[x] for x in keep])
    buffer = io.BytesIO()
    out.save(buffer)
    with zipfile.ZipFile(dst,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as zout:
        zinfo = zipfile.ZipInfo(name,date_time=(2000,1,1,0,0,0))  # fixed zip entry date
        zinfo.compress_type = zipfile.ZIP_DEFLATED
        zout.writestr(zinfo,buffer.getvalue())
    print(f"{dst}: {name} {len(rows)-6} rows, {len(keep)} columns",file=sys.stderr)

if __name__ == "__main__":
    main(*sys.argv[1:3])
