"""
NASA OMNIWeb Hourly Space-Weather Downloader

Retrieve selected hourly OMNI2 space-weather indices through the official
OMNIWeb command-line CGI interface and save them as CSV.

Supported variables:
- kp               : planetary Kp index (OMNI stores Kp*10; raw + scaled saved)
- dst              : Dst index [nT]
- f107             : F10.7 solar radio flux [sfu]
- ae               : AE index [nT]
- imf_b            : IMF magnitude average [nT]
- bz_gsm           : IMF Bz in GSM coordinates [nT]
- solar_wind_speed : solar-wind bulk speed [km/s]
- proton_density   : solar-wind proton density [n/cc]

Data source:
https://omniweb.gsfc.nasa.gov/
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta
from html.parser import HTMLParser
import logging
from pathlib import Path
import re
import sys
from typing import Iterable

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


LOGGER = logging.getLogger(__name__)

OMNI_URL = "https://omniweb.gsfc.nasa.gov/cgi/nx1.cgi"

# OMNIWeb CGI variable IDs used by the hourly OMNI2 Data Explorer.
# The response is validated against the expected column names so that
# unexpected upstream changes fail explicitly instead of silently
# producing mislabeled data.
VARIABLES = {
    "kp": {
        "id": "38",
        "expected_header": ("KP",),
        "output": "kp",
        "fill_values": {"99"},
    },
    "dst": {
        "id": "40",
        "expected_header": ("DST",),
        "output": "dst",
        "fill_values": {"99999"},
    },
    "f107": {
        "id": "50",
        "expected_header": ("F10.7", "F10_7", "F107"),
        "output": "f107",
        "fill_values": {"999.9"},
    },
    "ae": {
        "id": "41",
        "expected_header": ("AE",),
        "output": "ae",
        "fill_values": {"9999"},
    },
    "imf_b": {
        "id": "8",
        "expected_header": ("IMF MAGNITUDE", "FIELD MAGNITUDE"),
        "output": "imf_b",
        "fill_values": {"999.9"},
    },
    "bz_gsm": {
        "id": "16",
        "expected_header": ("BZ, GSM", "BZ GSM"),
        "output": "bz_gsm",
        "fill_values": {"999.9"},
    },
    "solar_wind_speed": {
        "id": "24",
        "expected_header": ("FLOW SPEED", "BULK SPEED"),
        "output": "solar_wind_speed",
        "fill_values": {"9999", "9999.", "9999.0"},
    },
    "proton_density": {
        "id": "23",
        "expected_header": ("PROTON DENSITY",),
        "output": "proton_density",
        "fill_values": {"999.9"},
    },
}


class OMNIError(RuntimeError):
    """Base exception for OMNIWeb retrieval/parsing failures."""


class OMNIRequestError(OMNIError):
    """Raised when the OMNIWeb request fails."""


class OMNIParseError(OMNIError):
    """Raised when the OMNIWeb response cannot be parsed safely."""


class _HTMLTextExtractor(HTMLParser):
    """Minimal HTML-to-text extractor for OMNIWeb responses."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def text(self) -> str:
        return "\n".join(self.parts)


@dataclass
class OMNIRecord:
    timestamp: datetime
    year: int
    doy: int
    hour: int
    values: dict[str, float | None]


class OMNIWebDownloader:
    """Retrieve hourly OMNI2 indices from NASA OMNIWeb."""

    def __init__(self, *, timeout: int = 60, retries: int = 3) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be greater than 0.")
        if retries < 0:
            raise ValueError("retries must be 0 or greater.")

        self.timeout = timeout
        self.session = self._create_session(retries)

    @staticmethod
    def _create_session(retries: int) -> requests.Session:
        retry = Retry(
            total=retries,
            connect=retries,
            read=retries,
            status=retries,
            backoff_factor=1.0,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"POST"}),
            respect_retry_after_header=True,
        )

        session = requests.Session()
        session.mount("https://", HTTPAdapter(max_retries=retry))
        session.headers.update(
            {
                "User-Agent": "space-weather-data-tools/1.0",
            }
        )
        return session

    def retrieve(
        self,
        start_date: datetime,
        end_date: datetime,
        variables: Iterable[str],
    ) -> list[OMNIRecord]:
        """Retrieve an inclusive UTC date range from hourly OMNI2."""
        if start_date > end_date:
            raise ValueError("start_date must be earlier than or equal to end_date.")

        selected = self._validate_variables(variables)

        payload: list[tuple[str, str]] = [
            ("activity", "retrieve"),
            ("res", "hour"),
            ("spacecraft", "omni2"),
            ("start_date", start_date.strftime("%Y%m%d")),
            ("end_date", end_date.strftime("%Y%m%d")),
        ]
        payload.extend(("vars", VARIABLES[name]["id"]) for name in selected)

        LOGGER.info(
            "Requesting OMNI2 hourly data: %s to %s | variables: %s",
            start_date.strftime("%Y-%m-%d"),
            end_date.strftime("%Y-%m-%d"),
            ", ".join(selected),
        )

        try:
            response = self.session.post(
                OMNI_URL,
                data=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise OMNIRequestError(f"OMNIWeb request failed: {exc}") from exc

        if not response.text.strip():
            raise OMNIRequestError("OMNIWeb returned an empty response.")

        return self._parse_response(response.text, selected)

    @staticmethod
    def _validate_variables(variables: Iterable[str]) -> list[str]:
        selected = list(dict.fromkeys(v.lower() for v in variables))

        if not selected:
            raise ValueError("At least one variable must be selected.")

        unknown = [v for v in selected if v not in VARIABLES]
        if unknown:
            raise ValueError(
                "Unsupported variable(s): "
                + ", ".join(unknown)
                + ". Supported: "
                + ", ".join(VARIABLES)
            )

        return selected

    @staticmethod
    def _html_to_text(content: str) -> str:
        parser = _HTMLTextExtractor()
        parser.feed(content)
        return parser.text()

    @classmethod
    def _validate_selected_parameters(
        cls,
        text: str,
        selected: list[str],
    ) -> None:
        """
        Confirm that OMNIWeb returned the parameters requested by the CGI IDs.

        This guards against silently mislabeled columns if an upstream CGI
        variable ID is changed or mapped incorrectly.
        """
        normalized = " ".join(text.upper().split())

        expected_names = {
            "kp": ("KP INDEX",),
            "dst": ("DST-INDEX", "DST INDEX"),
            "f107": ("F10.7_INDEX", "F10.7 INDEX"),
            "ae": ("AE-INDEX", "AE INDEX"),
            "imf_b": ("SCALAR B",),
            "bz_gsm": ("BZ, NT (GSM)", "BZ (GSM)"),
            "solar_wind_speed": ("SW PLASMA SPEED",),
            "proton_density": ("SW PROTON DENSITY",),
        }

        missing = []
        for name in selected:
            aliases = expected_names[name]
            if not any(alias in normalized for alias in aliases):
                missing.append(name)

        if missing:
            raise OMNIParseError(
                "OMNIWeb response does not confirm the requested "
                f"parameter(s): {', '.join(missing)}. "
                "The returned parameter labels or CGI variable mapping "
                "may differ from the expected configuration."
            )

    @classmethod
    def _parse_response(
        cls,
        content: str,
        selected: list[str],
    ) -> list[OMNIRecord]:
        text = cls._html_to_text(content)
        cls._validate_selected_parameters(text, selected)

        # Keep only lines that look like hourly OMNI numeric records:
        # YEAR DOY HR value1 value2 ...
        numeric_lines = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if re.match(r"^\d{4}\s+\d{1,3}\s+\d{1,2}\s+", line):
                numeric_lines.append(line)

        if not numeric_lines:
            preview = " ".join(text.split())[:300]
            raise OMNIParseError(
                "No hourly OMNI records were found in the server response. "
                f"Response preview: {preview}"
            )

        records: list[OMNIRecord] = []

        for line in numeric_lines:
            fields = line.split()
            expected_fields = 3 + len(selected)

            if len(fields) < expected_fields:
                raise OMNIParseError(
                    f"Unexpected OMNI record: expected at least "
                    f"{expected_fields} columns, got {len(fields)}: {line}"
                )

            try:
                year = int(fields[0])
                doy = int(fields[1])
                hour = int(fields[2])
                timestamp = (
                    datetime(year, 1, 1)
                    + timedelta(days=doy - 1, hours=hour)
                )
            except ValueError as exc:
                raise OMNIParseError(f"Invalid time fields: {line}") from exc

            values: dict[str, float | None] = {}

            for index, name in enumerate(selected, start=3):
                raw = fields[index]
                fill_values = VARIABLES[name]["fill_values"]

                if raw in fill_values:
                    values[name] = None
                    continue

                try:
                    value = float(raw)
                except ValueError as exc:
                    raise OMNIParseError(
                        f"Invalid value for {name}: {raw!r}"
                    ) from exc

                if name == "kp":
                    # OMNI stores Kp*10. Convert to ordinary decimal Kp.
                    values["kp_x10"] = value
                    values["kp"] = value / 10.0
                else:
                    values[name] = value

            records.append(
                OMNIRecord(
                    timestamp=timestamp,
                    year=year,
                    doy=doy,
                    hour=hour,
                    values=values,
                )
            )

        return records

    def close(self) -> None:
        self.session.close()

    def __enter__(self) -> "OMNIWebDownloader":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()


def save_csv(
    records: list[OMNIRecord],
    output_path: str | Path,
    selected: list[str],
) -> Path:
    """Save parsed OMNI records as CSV."""
    output_path = Path(output_path).expanduser().resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    columns = ["datetime_utc", "year", "doy", "hour"]

    for name in selected:
        if name == "kp":
            columns.extend(["kp", "kp_x10"])
        else:
            columns.append(name)

    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()

        for record in records:
            row = {
                "datetime_utc": record.timestamp.isoformat(),
                "year": record.year,
                "doy": record.doy,
                "hour": record.hour,
            }

            for name in selected:
                if name == "kp":
                    row["kp"] = record.values.get("kp")
                    row["kp_x10"] = record.values.get("kp_x10")
                else:
                    row[name] = record.values.get(name)

            writer.writerow(row)

    return output_path


def parse_date(value: str) -> datetime:
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"Invalid date {value!r}; expected YYYY-MM-DD."
        ) from exc


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Download hourly NASA OMNIWeb space-weather indices "
            "and save them as CSV."
        )
    )

    parser.add_argument(
        "--start-date",
        type=parse_date,
        required=True,
        help="Start date, inclusive (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--end-date",
        type=parse_date,
        required=True,
        help="End date, inclusive (YYYY-MM-DD).",
    )
    parser.add_argument(
        "--variables",
        nargs="+",
        choices=sorted(VARIABLES),
        default=["kp", "dst", "f107"],
        help="Variables to retrieve. Default: kp dst f107.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("omni_data.csv"),
        help="Output CSV path. Default: omni_data.csv",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=60,
        help="HTTP timeout in seconds. Default: 60.",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=3,
        help="Retries for transient HTTP errors. Default: 3.",
    )

    return parser.parse_args()


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


def main() -> int:
    configure_logging()
    args = parse_args()

    if args.start_date > args.end_date:
        LOGGER.error("--start-date must be earlier than or equal to --end-date.")
        return 2

    try:
        with OMNIWebDownloader(
            timeout=args.timeout,
            retries=args.retries,
        ) as downloader:
            records = downloader.retrieve(
                start_date=args.start_date,
                end_date=args.end_date,
                variables=args.variables,
            )

        output = save_csv(records, args.output, args.variables)

        LOGGER.info(
            "Saved %d hourly records to %s",
            len(records),
            output,
        )

    except (ValueError, OMNIError, OSError) as exc:
        LOGGER.error("%s", exc)
        return 1
    except KeyboardInterrupt:
        LOGGER.warning("Download interrupted by user.")
        return 130

    return 0


if __name__ == "__main__":
    sys.exit(main())
