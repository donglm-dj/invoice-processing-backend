import re
from abc import ABC
from datetime import date, datetime, time
from typing import Any, Dict, List, Optional, Type, TypeVar, Union

from pydantic import BaseModel

from app.core.logger import get_logger
from app.services.sap.sap_client import SAPClient

T = TypeVar("T", bound=BaseModel)


class BaseSAPService(ABC):
    """Base class cho tất cả SAP services"""

    def __init__(self):
        self.sap_client = SAPClient()
        self.logger = get_logger(self.__class__.__name__)

    @staticmethod
    def parse_sap_date(value: Union[str, date, datetime, None]) -> Optional[date]:
        """
        Parse SAP OData date format: /Date(1756252800000)/
        Returns date object or None
        """
        if value is None or value == "":
            return None

        # If already a date/datetime object
        if isinstance(value, datetime):
            return value.date()
        elif isinstance(value, date):
            return value

        # Parse SAP OData format: /Date(1756252800000)/
        if isinstance(value, str):
            value = value.strip()

            # Match SAP date format
            match = re.match(r"/Date\((\d+)\)/", value)
            if match:
                try:
                    timestamp_ms = int(match.group(1))
                    timestamp_s = timestamp_ms / 1000
                    return datetime.fromtimestamp(timestamp_s).date()
                except (ValueError, OSError):
                    return None

            # Fallback: try standard date formats
            date_formats = ["%Y-%m-%d", "%Y/%m/%d", "%d.%m.%Y", "%d/%m/%Y", "%Y%m%d"]
            for fmt in date_formats:
                try:
                    return datetime.strptime(value, fmt).date()
                except ValueError:
                    continue

        return None

    @staticmethod
    def parse_sap_datetime(
        value: Union[str, date, datetime, None],
    ) -> Optional[datetime]:
        """
        Parse SAP OData datetime format: /Date(1756252800000)/
        Returns datetime object or None
        """
        if value is None or value == "":
            return None

        if isinstance(value, datetime):
            return value
        elif isinstance(value, date):
            return datetime.combine(value, datetime.min.time())

        if isinstance(value, str):
            value = value.strip()

            # Match SAP date format
            match = re.match(r"/Date\((\d+)\)/", value)
            if match:
                try:
                    timestamp_ms = int(match.group(1))
                    timestamp_s = timestamp_ms / 1000
                    return datetime.fromtimestamp(timestamp_s)
                except (ValueError, OSError):
                    return None

            # Fallback: try standard datetime formats
            datetime_formats = [
                "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%dT%H:%M:%SZ",
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d",
            ]
            for fmt in datetime_formats:
                try:
                    return datetime.strptime(value, fmt)
                except ValueError:
                    continue

        return None

    @staticmethod
    def parse_sap_time(value: Union[str, time, datetime, None]) -> Optional[time]:
        """
        Parse SAP OData time format: PT20H04M17S (ISO 8601 duration format)
        Returns time object or None
        """
        if value is None or value == "":
            return None

        # If already a time/datetime object
        if isinstance(value, time):
            return value
        elif isinstance(value, datetime):
            return value.time()

        if isinstance(value, str):
            value = value.strip()

            # Parse ISO 8601 duration format: PT20H04M17S
            match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", value)
            if match:
                try:
                    hours = int(match.group(1)) if match.group(1) else 0
                    minutes = int(match.group(2)) if match.group(2) else 0
                    seconds = float(match.group(3)) if match.group(3) else 0

                    # Convert to microseconds for time object
                    total_seconds = int(seconds)
                    microseconds = int((seconds - total_seconds) * 1000000)

                    # Handle case where hours >= 24 (convert to within 24h range)
                    hours = hours % 24

                    return time(
                        hour=hours,
                        minute=minutes,
                        second=total_seconds,
                        microsecond=microseconds,
                    )
                except (ValueError, TypeError):
                    return None

            # Fallback: try standard time formats
            time_formats = ["%H:%M:%S", "%H:%M", "%H:%M:%S.%f"]
            for fmt in time_formats:
                try:
                    return datetime.strptime(value, fmt).time()
                except ValueError:
                    continue

        return None

    def _preprocess_sap_data(
        self, raw_data: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Preprocess SAP data để convert datetime fields
        Override method này trong subclass để specify datetime fields
        """
        return self._convert_datetime_fields(raw_data, self._get_datetime_fields())

    def _get_datetime_fields(self) -> Dict[str, str]:
        """
        Return mapping of datetime fields và conversion type
        Override trong subclass.
        Format: {"field_name": "date|datetime"}
        """
        return {}

    def _convert_datetime_fields(
        self, raw_data: List[Dict[str, Any]], datetime_fields: Dict[str, str]
    ) -> List[Dict[str, Any]]:
        """Convert datetime fields trong raw data"""
        if not datetime_fields:
            return raw_data

        processed_data: List[Dict[str, Any]] = []
        for record in raw_data:
            processed_record = record.copy()

            for field_name, conversion_type in datetime_fields.items():
                if field_name in processed_record:
                    original_value = processed_record[field_name]

                    converted_value: Any = None
                    if conversion_type == "date":
                        converted_value = self.parse_sap_date(original_value)
                    elif conversion_type == "datetime":
                        converted_value = self.parse_sap_datetime(original_value)
                    elif conversion_type == "time":
                        converted_value = self.parse_sap_time(original_value)
                    else:
                        self.logger.warning(
                            f"Unknown conversion type: {conversion_type}"
                        )
                        continue

                    processed_record[field_name] = converted_value

            processed_data.append(processed_record)

        return processed_data

    def _build_date_filters(
        self,
        start_date: Optional[date],
        end_date: Optional[date],
        date_field: str = "CreationDate",
    ) -> List[str]:
        """Build date range filters cho OData"""
        filters = []
        if start_date:
            filters.append(
                f"{date_field} ge datetime'{start_date.isoformat()}T00:00:00'"
            )
        if end_date:
            filters.append(f"{date_field} le datetime'{end_date.isoformat()}T23:59:59'")
        return filters

    def _build_basic_params(
        self,
        limit: int = 1000,
        sap_client: str = "120",
        select_fields: Optional[str] = None,
        expand_fields: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Build basic OData parameters"""
        params = {
            "$top": limit,
            "$format": "json",
            "sap-client": sap_client,
        }

        if select_fields:
            params["$select"] = select_fields
        if expand_fields:
            params["$expand"] = expand_fields

        return params

    async def _fetch_odata_results(
        self, endpoint: str, params: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Generic OData fetcher - extract results array"""
        try:
            self.logger.info(f"Fetching data from {endpoint}")
            self.logger.debug(f"Request params: {params}")

            response = await self.sap_client.get(endpoint, params)
            results = response.get("d", {}).get("results", [])

            self.logger.info(f"Fetched {len(results)} records from SAP")
            return results

        except Exception as e:
            self.logger.error(f"Error fetching data from {endpoint}: {str(e)}")
            raise

    def _parse_records(
        self,
        raw_data: List[Dict[str, Any]],
        schema_class: Type[T],
        record_name: str = "record",
    ) -> List[T]:
        """Parse raw data với schema validation và datetime preprocessing"""
        # Preprocess datetime fields trước khi parse
        processed_data = self._preprocess_sap_data(raw_data)

        parsed_records: List[T] = []

        for i, record in enumerate(processed_data):
            try:
                parsed = schema_class(**record)
                parsed_records.append(parsed)
            except Exception as e:
                # Log error nhưng continue processing
                record_id = (
                    record.get("id") or record.get("PurchasingDocument") or f"index_{i}"
                )
                self.logger.error(f"Error parsing {record_name} {record_id}: {str(e)}")
                # Log raw data để debug
                self.logger.debug(f"Raw data for failed {record_name}: {record}")

        self.logger.info(
            f"Successfully parsed {len(parsed_records)}/{len(raw_data)} {record_name}s"
        )
        return parsed_records
