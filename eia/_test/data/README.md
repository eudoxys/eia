# Test data

Reduced copies of real EIA Form 923 zip files. The Form 923 tests in
`test_form923.py` (`test_eia_*`) serve them in place of eia.gov downloads, so
the full parsing path (zip file, workbook, headers, cache) runs on real EIA
data with no network access and no dependency on EIA being up.

| File | Source | EIA workbook | Contents |
| ---- | ------ | ------------ | -------- |
| `f923_2024.zip` | https://www.eia.gov/electricity/data/eia923/archive/xls/f923_2024.zip | `EIA923_Schedules_2_3_4_5_M_12_2024_Final.xlsx` | final year, 12 months, 17,964 rows |
| `f923_2026.zip` | https://www.eia.gov/electricity/data/eia923/xls/f923_2026.zip | `EIA923_Schedules_2_3_4_5_M_09_2026_18NOV2026.xlsx` | year in progress, published through September, 7,881 rows |

Both were downloaded on 2026-12-16.

## How the copies are reduced

`form923_copy.py` writes each copy from the original zip file:

- only the generation and fuel workbook is kept (the original zip files also
  hold the Schedule 6/7 and Schedule 8 workbooks);
- in it, only the first worksheet, "Page 1 Generation and Fuel Data", is kept;
- the five title rows keep their first cell, and the header row and every
  data row keep only the 18 columns `eia.Form923` reads: `Plant Id`,
  `Plant Name`, `Plant State`, `Balancing Authority Code`,
  `Reported Prime Mover`, `Reported Fuel Type Code`, and `Netgen January`
  to `Netgen December`. Header text, values, and the `"."` placeholders of
  unpublished months are unchanged.

`Form923(year)` and `Form923(year,by="plant")` return the same data frames
from a copy as from the original zip file. `raw=True` returns only the 18
columns kept.

The originals are 22.8 MB (2024) and 16.9 MB (2026); the copies are 1.8 MB
and 0.7 MB.

## Regenerating

Run this only on purpose, for example when EIA changes the Form 923 layout:

```bash
curl -L -o /tmp/f923_2024.zip https://www.eia.gov/electricity/data/eia923/archive/xls/f923_2024.zip
python3 eia/_test/data/form923_copy.py /tmp/f923_2024.zip eia/_test/data/f923_2024.zip
```

Replacing a year (for example with a newer year in progress) also requires
updating the years and URLs in the `eia_copies` fixture of `test_form923.py`.
