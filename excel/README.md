# Movetrics Cloud in Excel

Get your Movetrics Cloud results and raw samples into Excel with Power Query, and refresh them with one click.

Movetrics Cloud is the online service that stores recordings and computes results. Power Query is Excel's built-in tool for loading data. You sign in with an access token (a key that works like a password), and the token is never stored in the workbook.

## Excel versions

You need Microsoft 365, or Excel 2021 or later, on Windows or Mac. Excel on the web does not work: it cannot send the Basic sign-in (a user name and password) that the API needs.

## Steps

You set up the queries once, in about two minutes. You paste them yourself, because the workbook cannot hold the queries.

1. In Movetrics Cloud, make a token under Account > Access tokens > New token. It starts with `mvt_`.
2. In Excel, go to Data > Get Data > Launch Power Query Editor. Then choose New Source > Blank Query > Advanced Editor.
3. Paste the text of `queries/BaseUrl.pq` (also shown on the **Queries** sheet of the workbook). Click Done. Name the query `BaseUrl`.
4. Do the same for `Results.pq`, `Recordings.pq`, `Athletes.pq` and `Samples.pq`. Name each query after its file, without `.pq`.
5. Load Results to a sheet (Close & Load To). When Excel asks how to sign in, choose **Basic**. Enter anything as the user name and the `mvt_` token as the password.
6. To get new data later, choose Data > Refresh All. Excel keeps the token in its own credential store (Data > Get Data > Data Source Settings), not in the file.

To check that it works, compare one row of **Results** with the same result in Movetrics Cloud.

## What is here

- `Movetrics-Cloud.xlsx`: a workbook with three sheets. **Start here** has the steps. **Queries** holds the text of each query, ready to paste. **Results** is an empty table with the expected column headers.
- `queries/*.pq`: the Power Query code (in Excel's M language), one file per query:
  - `BaseUrl.pq`: the server address (default `https://beta.movetrics.com`).
  - `Results.pq`: one row per result (`/api/v1/results`).
  - `Recordings.pq`: one row per recording (`/api/v1/recordings`).
  - `Athletes.pq`: the athletes (`/api/v1/athletes`).
  - `Samples.pq`: a function, `Samples("recording-id")`, that reads all stored samples of one recording (`/api/v1/recordings/{id}/samples`, following `next_start`).
- `build_workbook.py`: rebuilds `Movetrics-Cloud.xlsx` from the `.pq` files. Run it with `python3 build_workbook.py` in this folder (needs `openpyxl`; it finds the `.pq` files next to itself).

## API notes

These follow the API definition in `contracts/movetrics-public-api-v1.json`.

- The API returns long tables in pages. `results` and `recordings` use `limit` (max 100) and `next_cursor`. The queries read JSON, because `next_cursor` is only in JSON. A CSV request would give one page only.
- The `origin` column says where a result comes from: `movetrics_engine` (computed from the recording) or `movetrics_capture` (measured at the plates by a guided test in Movetrics Capture; `engine_version` is then empty). Filter on it before you average.
- `recordings` and `athletes` have no CSV option in the contract. `results` and a recording's `samples` do.
- Samples are paged by `start` and `next_start`, at most 100,000 samples a page.
- The API allows 600 requests a minute. Above that it returns 429 with `Retry-After`.
- A request for a recording's samples returns 409 until the samples are ready.

## Tested

The M code is written against the API contract (`contracts/movetrics-public-api-v1.json`). Its paging, limits and sign-in follow the list above, and it was reviewed line by line. Inside Excel (the sign-in prompt, Refresh All, a scheduled refresh) it is not yet measured. To check it on your workspace, load **Results** and compare one row with the same result in Movetrics Cloud.
