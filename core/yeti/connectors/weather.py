"""Weather and warnings from Met Éireann's open data, with a fake of both.

Forecast: the point-forecast XML at `met_eireann_forecast_url`, asked for coordinates rounded to
two decimals (a house is not a point to the metre, and it keeps the cache small). Warnings: the
national JSON, filtered to Dublin. Responses are cached for 30 minutes. Credit: Met Éireann.
"""

import json
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx2

from yeti import clock as clk
from yeti.connectors.base import ConnectorError

CREDIT = "Met Éireann"
USER_AGENT = "YETI-household-assistant/1.0 (personal use; github.com/arnavbhattacharya)"
CACHE = timedelta(minutes=30)
DUBLIN_CODE = "EI07"  # the warning region code for Dublin
HttpOpener = Callable[[], httpx2.AsyncClient]


@dataclass(frozen=True)
class Warning_:
    level: str  # Yellow, Orange, Red
    kind: str  # Rain, Wind ...
    headline: str
    until: datetime | None


@dataclass(frozen=True)
class Outlook:
    low: float
    high: float
    rain_mm: float
    wind_kmh: float
    summary: str  # Met Éireann's own symbol word, "LightRain", "Cloud" ...
    warnings: list[Warning_] = field(default_factory=list)
    fake: bool = False


def _moment(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def parse_forecast(xml: str, start: datetime, end: datetime) -> dict:
    """Low, high, rain, wind and a symbol word for the hours from `start` to `end`."""
    temps, wind, rain, symbols = [], [], 0.0, []
    try:
        root = ET.fromstring(xml)  # noqa: S314  (Met Éireann's own response, over https)
    except ET.ParseError as err:
        raise ConnectorError("The forecast was not readable.") from err
    for node in root.iter("time"):
        at, to = _moment(node.get("from")), _moment(node.get("to"))
        if at is None or to is None or not start <= to <= end:
            continue
        for el in node.iter():
            value = el.get("value")
            if el.tag == "temperature" and value:
                temps.append(float(value))
            elif el.tag == "windSpeed" and el.get("mps"):
                wind.append(float(el.get("mps", 0)) * 3.6)
            elif el.tag == "precipitation" and value:
                rain += float(value)
            elif el.tag == "symbol" and el.get("id"):
                symbols.append(el.get("id", ""))
    if not temps:
        raise ConnectorError("The forecast has nothing for that time.")
    words = max(set(symbols), key=symbols.count) if symbols else ""
    return {
        "low": min(temps),
        "high": max(temps),
        "rain_mm": round(rain, 1),
        "wind_kmh": round(max(wind, default=0.0)),
        "summary": words,
    }


def parse_warnings(body: str, now: datetime) -> list[Warning_]:
    """The warnings that cover Dublin and have not ended."""
    try:
        data = json.loads(body)
    except ValueError as err:
        raise ConnectorError("The warnings were not readable.") from err
    rows = data.get("warnings", []) if isinstance(data, dict) else data
    out = []
    for row in rows if isinstance(rows, list) else []:
        regions = [str(r) for r in row.get("regions") or []]
        covers = DUBLIN_CODE in regions or "dublin" in str(row.get("headline", "")).lower()
        ends = _moment(row.get("expiry") or row.get("expires"))
        if not covers or (ends and ends <= now):
            continue
        out.append(
            Warning_(
                level=str(row.get("level", "")).title(),
                kind=str(row.get("type", "")).title(),
                headline=str(row.get("headline", ""))[:160],
                until=ends,
            )
        )
    return out


class Weather:
    def __init__(
        self,
        open_http: HttpOpener,
        *,
        forecast_url: str,
        warnings_url: str,
        lat: float,
        lon: float,
        clock: clk.Clock = clk.system_clock,
        fake: bool = False,
    ):
        self._open, self.fake, self._clock = open_http, fake, clock
        self.forecast_url, self.warnings_url = forecast_url, warnings_url
        self.lat, self.lon = round(lat, 2), round(lon, 2)
        self._cache: dict[str, tuple[datetime, str]] = {}
        self.requests = 0

    async def _get(self, url: str, params: dict | None = None) -> str:
        key = f"{url}?{params}"
        now = self._clock()
        if key in self._cache and now - self._cache[key][0] < CACHE:
            return self._cache[key][1]
        self.requests += 1
        try:
            async with self._open() as http:
                resp = await http.get(url, params=params, headers={"User-Agent": USER_AGENT})
        except httpx2.HTTPError as err:
            raise ConnectorError("Met Éireann could not be reached.") from err
        if resp.status_code != 200:
            raise ConnectorError(f"Met Éireann answered {resp.status_code}.")
        self._cache[key] = (now, resp.text)
        return resp.text

    async def outlook(self, day_start: datetime, day_end: datetime) -> Outlook:
        """The weather between two moments, with any Dublin warning. A warning feed that is down
        does not stop the forecast."""
        xml = await self._get(self.forecast_url, {"lat": self.lat, "long": self.lon})
        facts = parse_forecast(xml, day_start, day_end)
        try:
            warnings = parse_warnings(await self._get(self.warnings_url), self._clock())
        except ConnectorError:
            warnings = []
        return Outlook(**facts, warnings=warnings, fake=self.fake)


# --- the fake ------------------------------------------------------------------------------


def fake_forecast_xml(day: datetime) -> str:
    """A morning of light rain clearing, in Met Éireann's shape, for the UTC day of `day`."""
    base = day.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = []
    for hour in range(24):
        at = base + timedelta(hours=hour)
        to = at + timedelta(hours=1)
        rain = "0.6" if 6 <= hour < 10 else "0.0"
        symbol = "LightRain" if 6 <= hour < 10 else "PartlyCloud"
        stamp, stop = f"{at:%Y-%m-%dT%H:%M:%SZ}", f"{to:%Y-%m-%dT%H:%M:%SZ}"
        where = '<location latitude="53.35" longitude="-6.26">'
        rows.append(
            f'<time datatype="forecast" from="{stamp}" to="{stamp}">{where}'
            f'<temperature id="TTT" unit="celsius" value="{7 + hour // 3}"/>'
            f'<windSpeed id="ff" mps="{4 + hour % 3}" beaufort="3"/></location></time>'
            f'<time datatype="forecast" from="{stamp}" to="{stop}">{where}'
            f'<precipitation unit="mm" value="{rain}"/>'
            f'<symbol id="{symbol}" number="9"/></location></time>'
        )
    body = "".join(rows)
    head = '<?xml version="1.0"?><weatherdata><product class="pointData">'
    return f"{head}{body}</product></weatherdata>"


def fake_warnings_json(day: datetime) -> str:
    end = day.astimezone(UTC).replace(hour=0, minute=0) + timedelta(days=1, hours=6)
    return json.dumps(
        [
            {
                "level": "yellow",
                "type": "wind",
                "headline": "Yellow wind warning for Dublin",
                "regions": [DUBLIN_CODE],
                "expiry": end.isoformat(),
            },
            {"level": "orange", "type": "rain", "headline": "Orange rain warning for Kerry",
             "regions": ["EI15"], "expiry": end.isoformat()},
        ]
    )  # fmt: skip


def fake_weather(clock: clk.Clock = clk.system_clock, **kw) -> Weather:
    def handler(request: httpx2.Request) -> httpx2.Response:
        now = clock()
        if "warning" in request.url.path:
            return httpx2.Response(200, text=fake_warnings_json(now))
        return httpx2.Response(200, text=fake_forecast_xml(now))

    return Weather(
        lambda: httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        forecast_url="http://met.fake/forecast",
        warnings_url="http://met.fake/warning_IRELAND.json",
        lat=kw.get("lat", 53.3498),
        lon=kw.get("lon", -6.2603),
        clock=clock,
        fake=True,
    )
