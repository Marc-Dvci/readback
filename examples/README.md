# Examples

Finished outputs from real decodes, each with the input that produced it. Every file here came out of a saved run
in [`runs/`](../runs), which the web app can play back.

| Example | Input | What Readback produced |
|---|---|---|
| [dBase III country table](dbase-countries/) | [`ne_110m_admin_0_countries.dbf`](../cases/files/dbase-countries/ne_110m_admin_0_countries.dbf), with the record count and two records as the values to reproduce | [`reader.py`](dbase-countries/reader.py), [`ne_110m_admin_0_countries.ksy`](dbase-countries/ne_110m_admin_0_countries.ksy), [the table as CSV](dbase-countries/ne_110m_admin_0_countries.records.csv), [the header fields](dbase-countries/ne_110m_admin_0_countries.fields.json) |

Run a reader on more files, with no model: `python examples/dbase-countries/reader.py some.dbf --out decoded/`.
