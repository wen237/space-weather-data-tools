# Space Weather Data Tools

A lightweight Python toolkit for downloading selected space-weather and solar-wind parameters from NASA OMNIWeb.

This repository provides a reproducible command-line workflow for retrieving hourly OMNI2 data and exporting the results to CSV format for scientific analysis.

## Features

- Downloads hourly OMNI2 data from NASA OMNIWeb
- Supports user-defined date ranges
- Supports a curated set of commonly used space-weather parameters
- Allows flexible parameter selection from the command line
- Converts the OMNI Kp × 10 representation to conventional decimal Kp values
- Preserves the original Kp × 10 values for traceability
- Handles OMNI missing/fill values
- Validates returned parameter labels against the requested variables
- Includes retry and error-handling mechanisms for network requests
- Exports data to a structured CSV file

## Supported Parameters

The current version supports the following parameters:

| Command-line name | OMNIWeb parameter | Unit |
| --- | --- | --- |
| `kp` | Kp index | dimensionless |
| `dst` | Dst index | nT |
| `f107` | F10.7 index | sfu |
| `ae` | AE index | nT |
| `imf_b` | Scalar B | nT |
| `bz_gsm` | Bz (GSM) | nT |
| `solar_wind_speed` | Solar-wind plasma speed | km/s |
| `proton_density` | Solar-wind proton density | N/cm³ |

The supported variables are intentionally limited to a curated subset commonly used for characterizing solar, interplanetary, and geomagnetic conditions.

## Repository Structure

```text
space-weather-data-tools/
├── omni_downloader.py
├── requirements.txt
├── README.md
├── LICENSE
└── .gitignore
```

## Requirements

- Python 3.10 or later
- `requests`
- `urllib3`

Install the required packages with:

```bash
pip install -r requirements.txt
```

## Data Source

Data are retrieved from the NASA OMNIWeb service:

- OMNIWeb Data Explorer: <https://omniweb.gsfc.nasa.gov/form/dx1.html>
- OMNIWeb documentation: <https://omniweb.gsfc.nasa.gov/html/ow_data.html>

The downloader accesses the OMNIWeb CGI interface programmatically and retrieves hourly OMNI2 records for the requested date range and variables.

## Usage

### Basic usage

To download the default set of parameters:

```bash
python omni_downloader.py \
    --start-date 2022-05-01 \
    --end-date 2022-05-03 \
    --output omni_data.csv
```

### Selecting variables

Variables can be specified with the `--variables` option:

```bash
python omni_downloader.py \
    --start-date 2022-05-01 \
    --end-date 2022-05-03 \
    --variables kp dst f107 ae imf_b bz_gsm solar_wind_speed proton_density \
    --output omni_data.csv
```

A smaller subset can also be requested:

```bash
python omni_downloader.py \
    --start-date 2022-05-01 \
    --end-date 2022-05-03 \
    --variables kp dst f107 \
    --output omni_data.csv
```

## Output Format

The downloaded data are saved as a CSV file.

For example:

```text
datetime_utc,year,doy,hour,kp,kp_x10,dst,f107,ae,imf_b,bz_gsm,solar_wind_speed,proton_density
2022-05-01T00:00:00,2022,121,0,3.0,30,-24,110.6,286,6.4,-2.9,484.0,2.9
2022-05-01T01:00:00,2022,121,1,3.0,30,-23,110.6,310,6.1,-2.4,478.0,2.9
```

The exact columns depend on the variables selected by the user.

## Data Notes

### Kp representation

OMNI2 stores the Kp index as Kp × 10. For example:

```text
30 → Kp = 3.0
27 → Kp = 2.7
17 → Kp = 1.7
```

The downloader therefore provides both:

- `kp`: decimal representation
- `kp_x10`: original OMNI representation

This preserves the original value while providing a more convenient representation for analysis.

### Temporal resolution

The downloader requests hourly OMNI2 records.

Not all parameters have an intrinsic hourly cadence. For example, Kp is a 3-hour geomagnetic index, while F10.7 is a daily solar radio flux index. Their values may therefore repeat across multiple hourly OMNI2 records.

Users should consider the native temporal resolution of each parameter when interpreting the downloaded data.

### Missing values

OMNI2 uses parameter-specific fill values to represent unavailable observations.

The downloader detects the supported fill values and exports missing measurements as empty values in the CSV output rather than treating the fill values as physical observations.

## Example Workflow

A typical workflow is:

```text
NASA OMNIWeb
      │
      ▼
omni_downloader.py
      │
      ▼
Hourly OMNI2 records
      │
      ▼
Missing-value handling
and Kp conversion
      │
      ▼
CSV
      │
      ▼
Scientific analysis / visualization
```

The resulting CSV files can be loaded with common scientific Python tools such as NumPy or pandas for subsequent analysis and visualization.

## Data Attribution

This repository provides software for accessing data distributed through NASA OMNIWeb. The downloaded data are not part of this repository and are not covered by the software license.

Users should follow the data-use and citation guidance provided by NASA OMNIWeb and the original data providers when using downloaded data in publications or other research products.

OMNIWeb integrates data originating from multiple scientific data providers. Users should consult the official OMNIWeb documentation for the appropriate acknowledgments and references associated with individual parameters.

## Citation

If you use this software in research, please cite the repository and, where applicable, the associated research publication.

Citation information for the associated publication will be added here.

Users should also cite or acknowledge the OMNI/OMNIWeb data products and the relevant original data providers according to the official data-use guidance.

## License

The source code in this repository is released under the MIT License. See [LICENSE](LICENSE) for details.

The license applies only to the software contained in this repository and does not apply to third-party data downloaded using these tools.
