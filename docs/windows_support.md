# Windows Support & Script Mapping

## Script Mapping Table

| Linux Script | Windows Script | Status | Execution Environment |
|---|---|---|---|
| `setup.sh` | `setup.bat` | Existing (verified) | Native Windows (`cmd.exe` / PowerShell) |
| `harvest.sh` | `harvest.bat` | Existing (verified) | Native Windows (`cmd.exe` / PowerShell) |
| `harvest_ecfr.sh` | `harvest_ecfr.bat` | **Added** | Native Windows (`cmd.exe` / PowerShell) |
| `harvest_nhtsa.sh` | `harvest_nhtsa.bat` | **Added** | Native Windows (`cmd.exe` / PowerShell) |
| `harvest_uspto.sh` | `harvest_uspto.bat` | **Added** | Native Windows (`cmd.exe` / PowerShell) |
| `run_all_nemo_curator.sh` | `run_all_nemo_curator.bat` | **Added** (WSL/Docker wrapper) | WSL2, Docker, or Linux/DGX Spark |
| `curator_tests/smoke.sh` | `curator_tests/smoke.bat` | **Added** (WSL/Docker wrapper) | WSL2, Docker, or Linux/DGX Spark |

## Requirements & Limitations

### Native Windows (Supported for Harvesting)
- **Requirements:** Python 3.10+ on `PATH`, internet access for `pip install -r requirements.txt` and API harvesters.
- **Setup:** Run `setup.bat` to create `.venv`, install `requirements.txt`, and run `harvest.selftest` + `harvest.netcheck`.
- **USPTO:** Set `set USPTO_API_KEY=<your-key>` (in `cmd.exe`) or `$env:USPTO_API_KEY="<your-key>"` (in PowerShell) before running `harvest.bat` or `harvest_uspto.bat`.
- **Markers:** `harvest_ecfr.bat`, `harvest_nhtsa.bat`, and `harvest_uspto.bat` mirror the `.done_*` marker behavior of their `.sh` counterparts and exit with non-zero status if any step fails.

### NeMo Curator & DGX Spark (Not Supported Natively on Windows)
- `qre_curate.curate_source` depends on **NVIDIA NeMo Curator** and **Ray** (`XennaExecutor`), and optional GPU deduplication depends on **CUDA / RAPIDS (`cudf`/`cuml`)**. These are **not** supported natively on Windows.
- Therefore, `run_all_nemo_curator.bat` and `curator_tests/smoke.bat` do **not** attempt native Windows execution:
  - By default, they print a clear notice explaining the Linux/WSL2/Docker requirement and exit with code `1`.
  - If you have **WSL2** configured with the curation environment, you can delegate to WSL2 by setting `QRE_USE_WSL=1`:
    ```bat
    set QRE_USE_WSL=1
    run_all_nemo_curator.bat
    ```
    or for smoke tests:
    ```bat
    set QRE_USE_WSL=1
    curator_tests\smoke.bat
    ```
