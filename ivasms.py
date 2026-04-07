import json
import logging
import re
from datetime import date

import aiohttp
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

IVASMS_BASE_URL = "https://www.ivasms.com"

# Mapping kode negara (prefix) → nama + bendera
COUNTRY_CODES: dict[str, str] = {
    # Afrika Barat (paling banyak di iVAS)
    "225": "🇨🇮 Ivory Coast",
    "228": "🇹🇬 Togo",
    "221": "🇸🇳 Senegal",
    "223": "🇲🇱 Mali",
    "226": "🇧🇫 Burkina Faso",
    "229": "🇧🇯 Benin",
    "224": "🇬🇳 Guinea",
    "227": "🇳🇪 Niger",
    "222": "🇲🇷 Mauritania",
    "220": "🇬🇲 Gambia",
    # Afrika lainnya
    "234": "🇳🇬 Nigeria",
    "233": "🇬🇭 Ghana",
    "237": "🇨🇲 Cameroon",
    "243": "🇨🇩 DR Congo",
    "242": "🇨🇬 Congo",
    "254": "🇰🇪 Kenya",
    "255": "🇹🇿 Tanzania",
    "256": "🇺🇬 Uganda",
    "251": "🇪🇹 Ethiopia",
    "250": "🇷🇼 Rwanda",
    "257": "🇧🇮 Burundi",
    "258": "🇲🇿 Mozambique",
    "260": "🇿🇲 Zambia",
    "263": "🇿🇼 Zimbabwe",
    "27":  "🇿🇦 South Africa",
    "212": "🇲🇦 Morocco",
    "213": "🇩🇿 Algeria",
    "216": "🇹🇳 Tunisia",
    "218": "🇱🇾 Libya",
    # Asia
    "62":  "🇮🇩 Indonesia",
    "63":  "🇵🇭 Philippines",
    "84":  "🇻🇳 Vietnam",
    "91":  "🇮🇳 India",
    "92":  "🇵🇰 Pakistan",
    "880": "🇧🇩 Bangladesh",
    "66":  "🇹🇭 Thailand",
    "60":  "🇲🇾 Malaysia",
    "95":  "🇲🇲 Myanmar",
    "855": "🇰🇭 Cambodia",
    "856": "🇱🇦 Laos",
    "94":  "🇱🇰 Sri Lanka",
    "977": "🇳🇵 Nepal",
    "86":  "🇨🇳 China",
    "82":  "🇰🇷 South Korea",
    "886": "🇹🇼 Taiwan",
    "81":  "🇯🇵 Japan",
    # Amerika Latin
    "55":  "🇧🇷 Brazil",
    "52":  "🇲🇽 Mexico",
    "57":  "🇨🇴 Colombia",
    "51":  "🇵🇪 Peru",
    "54":  "🇦🇷 Argentina",
    "56":  "🇨🇱 Chile",
    "58":  "🇻🇪 Venezuela",
    "593": "🇪🇨 Ecuador",
    "591": "🇧🇴 Bolivia",
    # Eropa/Lainnya
    "7":   "🇷🇺 Russia",
    "380": "🇺🇦 Ukraine",
    "48":  "🇵🇱 Poland",
    "40":  "🇷🇴 Romania",
    "90":  "🇹🇷 Turkey",
}


def get_country_from_range(range_val: str) -> str:
    """Cari nama negara dari range/prefix nomor. Coba 3 digit, lalu 2, lalu 1."""
    digits = re.sub(r"[^0-9]", "", range_val)
    for length in (3, 2, 1):
        prefix = digits[:length]
        if prefix in COUNTRY_CODES:
            return COUNTRY_CODES[prefix]
    return range_val


# Mapping nama negara (uppercase) → emoji bendera
_NAME_TO_EMOJI: dict[str, str] = {
    "IVORY COAST": "🇨🇮", "COTE D'IVOIRE": "🇨🇮",
    "TOGO": "🇹🇬", "NIGER": "🇳🇪", "SENEGAL": "🇸🇳",
    "MALI": "🇲🇱", "BURKINA FASO": "🇧🇫", "BENIN": "🇧🇯",
    "GUINEA": "🇬🇳", "MAURITANIA": "🇲🇷", "GAMBIA": "🇬🇲",
    "NIGERIA": "🇳🇬", "GHANA": "🇬🇭", "CAMEROON": "🇨🇲",
    "DR CONGO": "🇨🇩", "CONGO": "🇨🇬", "KENYA": "🇰🇪",
    "TANZANIA": "🇹🇿", "UGANDA": "🇺🇬", "ETHIOPIA": "🇪🇹",
    "RWANDA": "🇷🇼", "BURUNDI": "🇧🇮", "MOZAMBIQUE": "🇲🇿",
    "ZAMBIA": "🇿🇲", "ZIMBABWE": "🇿🇼", "SOUTH AFRICA": "🇿🇦",
    "MOROCCO": "🇲🇦", "ALGERIA": "🇩🇿", "TUNISIA": "🇹🇳",
    "LIBYA": "🇱🇾", "EGYPT": "🇪🇬", "MADAGASCAR": "🇲🇬",
    "FIJI": "🇫🇯", "GEORGIA": "🇬🇪", "UKRAINE": "🇺🇦",
    "INDONESIA": "🇮🇩", "PHILIPPINES": "🇵🇭", "VIETNAM": "🇻🇳",
    "INDIA": "🇮🇳", "PAKISTAN": "🇵🇰", "BANGLADESH": "🇧🇩",
    "THAILAND": "🇹🇭", "MALAYSIA": "🇲🇾", "MYANMAR": "🇲🇲",
    "CAMBODIA": "🇰🇭", "LAOS": "🇱🇦", "SRI LANKA": "🇱🇰",
    "NEPAL": "🇳🇵", "CHINA": "🇨🇳", "SOUTH KOREA": "🇰🇷",
    "TAIWAN": "🇹🇼", "JAPAN": "🇯🇵", "BRAZIL": "🇧🇷",
    "MEXICO": "🇲🇽", "COLOMBIA": "🇨🇴", "PERU": "🇵🇪",
    "ARGENTINA": "🇦🇷", "CHILE": "🇨🇱", "VENEZUELA": "🇻🇪",
    "ECUADOR": "🇪🇨", "BOLIVIA": "🇧🇴", "RUSSIA": "🇷🇺",
    "POLAND": "🇵🇱", "ROMANIA": "🇷🇴", "TURKEY": "🇹🇷",
}


def _country_emoji(country_name: str) -> str:
    """Cari emoji bendera dari nama negara."""
    return _NAME_TO_EMOJI.get(country_name.upper(), "🌍")


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/117.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;"
        "q=0.9,image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

XHR_HEADERS = {
    "Accept": "text/html, */*; q=0.01",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "X-Requested-With": "XMLHttpRequest",
    "Origin": IVASMS_BASE_URL,
    "Referer": f"{IVASMS_BASE_URL}/portal/sms/received",
}


def parse_cookies(cookies_raw: str) -> dict:
    """Parse cookies from multiple formats:
    - JSON dict: {"laravel_session": "abc", ...}
    - JSON list: [{"name": "key", "value": "val"}, ...]
    - Cookie string: "key=value; key2=value2"
    """
    if not cookies_raw or not cookies_raw.strip():
        return {}

    stripped = cookies_raw.strip()

    # Try JSON format
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            data = json.loads(stripped)
            if isinstance(data, dict):
                return {k: v for k, v in data.items() if k and v}
            elif isinstance(data, list):
                result = {}
                for item in data:
                    if isinstance(item, dict) and "name" in item and "value" in item:
                        if item["name"]:
                            result[item["name"]] = item["value"]
                return result
        except Exception:
            pass

    # Try cookie string format: "key=value; key2=value2"
    result = {}
    for part in stripped.split(";"):
        part = part.strip()
        if "=" in part:
            key, _, value = part.partition("=")
            key = key.strip()
            value = value.strip()
            if key:
                result[key] = value
    if result:
        return result

    logger.warning(f"Gagal parse cookies — format tidak dikenal (len={len(cookies_raw)})")
    return {}


class IVASMSClient:
    def __init__(self, cookies_raw: str):
        self.cookies = parse_cookies(cookies_raw)
        self.csrf_token: str | None = None
        self.session: aiohttp.ClientSession | None = None

    async def open(self):
        if self.session and not self.session.closed:
            return
        self.session = aiohttp.ClientSession(headers=DEFAULT_HEADERS)

    async def close(self):
        if self.session and not self.session.closed:
            await self.session.close()
        self.session = None
        self.csrf_token = None

    async def __aenter__(self):
        await self.open()
        return self

    async def __aexit__(self, *args):
        await self.close()

    def _apply_cookies(self):
        for name, value in self.cookies.items():
            self.session.cookie_jar.update_cookies({name: value})

    def get_updated_cookies_str(self) -> str:
        """Serialize current session cookies to JSON string.
        Merges original cookies with any updated ones from server responses.
        """
        if not self.session:
            return json.dumps(self.cookies) if self.cookies else ""
        merged = dict(self.cookies)
        for cookie in self.session.cookie_jar:
            if cookie.key and cookie.value:
                merged[cookie.key] = cookie.value
        return json.dumps(merged) if merged else ""

    async def login(self) -> bool:
        self._apply_cookies()
        try:
            async with self.session.get(
                f"{IVASMS_BASE_URL}/portal/sms/received",
                allow_redirects=True,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    logger.error(f"Login check failed: HTTP {resp.status}")
                    return False
                html = await resp.text()
                soup = BeautifulSoup(html, "lxml")
                csrf_input = soup.find("input", {"name": "_token"})
                if csrf_input:
                    self.csrf_token = csrf_input.get("value")
                    logger.info("Login OK — CSRF token acquired")
                    return True
                logger.error("CSRF token not found — cookies mungkin expired")
                return False
        except Exception as e:
            logger.error(f"Login error: {e}")
            return False

    async def _get_ranges(self, from_date: str, to_date: str) -> list[dict]:
        payload = {
            "from": from_date,
            "to": to_date,
            "_token": self.csrf_token,
        }
        try:
            async with self.session.post(
                f"{IVASMS_BASE_URL}/portal/sms/received/getsms",
                data=payload,
                headers=XHR_HEADERS,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    logger.error(f"getsms failed: HTTP {resp.status}")
                    return []
                html = await resp.text()
                soup = BeautifulSoup(html, "lxml")
                ranges = []
                for item in soup.select("div.item"):
                    col = item.select_one(".col-sm-4")
                    if not col:
                        continue

                    onclick = col.get("onclick", "")
                    onclick_parts = onclick.split("'")
                    range_val = onclick_parts[1] if len(onclick_parts) > 1 else col.text.strip()
                    if not range_val:
                        continue

                    # Ambil display text — bisa "IVORY COAST 3217" atau "WS IVORY COAST 3217"
                    display = col.text.strip()

                    # Coba deteksi tipe (WS = WhatsApp, TG = Telegram)
                    item_text = item.get_text(" ", strip=True).upper()
                    if "#WS" in item_text or " WS " in item_text:
                        type_tag = "WS"
                    elif "#TG" in item_text or " TG " in item_text:
                        type_tag = "TG"
                    else:
                        type_tag = "WS"  # default

                    # Coba ekstrak nama negara dan nomor range dari display text
                    # Contoh: "IVORY COAST 3217" → country="IVORY COAST", range_num="3217"
                    m = re.match(r'^(.*?)\s+(\d+)\s*$', display)
                    if m:
                        country_raw = m.group(1).strip().title()
                        range_num = m.group(2)
                    else:
                        # Fallback: coba tebak dari prefix angka
                        country_raw = get_country_from_range(range_val)
                        range_num = range_val

                    ranges.append({
                        "range": range_val,
                        "display": display,
                        "type": type_tag,
                        "country": country_raw,
                        "range_num": range_num,
                    })
                return ranges
        except Exception as e:
            logger.error(f"Error getting ranges: {e}")
            return []

    async def _get_numbers_for_range(
        self, phone_range: str, from_date: str, to_date: str
    ) -> list[dict]:
        payload = {
            "_token": self.csrf_token,
            "start": from_date,
            "end": to_date,
            "range": phone_range,
        }
        try:
            async with self.session.post(
                f"{IVASMS_BASE_URL}/portal/sms/received/getsms/number",
                data=payload,
                headers=XHR_HEADERS,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    return []
                html = await resp.text()
                soup = BeautifulSoup(html, "lxml")
                numbers = []
                for card in soup.select("div.card.card-body"):
                    col = card.select_one(".col-sm-4")
                    if col:
                        phone_number = col.text.strip()
                        if phone_number:
                            numbers.append({
                                "phone_number": phone_number,
                                "range": phone_range,
                            })
                return numbers
        except Exception as e:
            logger.error(f"Error getting numbers for range {phone_range}: {e}")
            return []

    async def _get_otp_message(
        self, phone_number: str, phone_range: str, from_date: str, to_date: str
    ) -> str | None:
        payload = {
            "_token": self.csrf_token,
            "start": from_date,
            "end": to_date,
            "Number": phone_number,
            "Range": phone_range,
        }
        try:
            async with self.session.post(
                f"{IVASMS_BASE_URL}/portal/sms/received/getsms/number/sms",
                data=payload,
                headers=XHR_HEADERS,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    return None
                html = await resp.text()
                soup = BeautifulSoup(html, "lxml")
                msg_el = soup.select_one(".col-9.col-sm-6 p")
                if msg_el:
                    return msg_el.text.strip()
                return None
        except Exception as e:
            logger.error(f"Error getting OTP for {phone_number}: {e}")
            return None

    async def get_all_otp_messages(
        self, from_date: str = "", to_date: str = ""
    ) -> list[dict]:
        if not from_date:
            from_date = date.today().strftime("%d/%m/%Y")
        if not to_date:
            to_date = from_date

        if not self.csrf_token:
            logger.error("No CSRF token — call login() first")
            return []

        ranges = await self._get_ranges(from_date, to_date)
        logger.info(f"Found {len(ranges)} active ranges")

        all_messages = []
        for r in ranges:
            phone_range = r["range"]
            numbers = await self._get_numbers_for_range(phone_range, from_date, to_date)
            for num in numbers:
                phone_number = num["phone_number"]
                otp_text = await self._get_otp_message(
                    phone_number, phone_range, from_date, to_date
                )
                if otp_text:
                    all_messages.append({
                        "phone_number": phone_number,
                        "range": phone_range,
                        "otp_message": otp_text,
                    })

        return all_messages

    async def get_range_stats(
        self, from_date: str = "", to_date: str = ""
    ) -> dict:
        """
        Ambil statistik range lengkap:
        - Per negara: total range + total nomor aktif
        - Per range: tipe, negara, range number, jumlah nomor
        - Top 20 range terbanyak nomor aktif
        """
        if not from_date:
            from_date = date.today().strftime("%d/%m/%Y")
        if not to_date:
            to_date = from_date

        empty = {
            "countries": [],
            "top_ranges": [],
            "total_ranges": 0,
            "total_msgs": 0,
        }

        if not self.csrf_token:
            logger.error("No CSRF token — call login() first")
            return empty

        ranges = await self._get_ranges(from_date, to_date)
        logger.info(f"Range stats: checking {len(ranges)} ranges")

        # Kumpulkan data per range
        range_data = []
        for r in ranges:
            numbers = await self._get_numbers_for_range(r["range"], from_date, to_date)
            count = len(numbers)
            if count > 0:
                range_data.append({
                    "range": r["range"],
                    "display": r.get("display", r["range"]),
                    "type": r.get("type", "WS"),
                    "country": r.get("country", get_country_from_range(r["range"])),
                    "range_num": r.get("range_num", r["range"]),
                    "count": count,
                })

        if not range_data:
            return empty

        # Group by negara
        country_map: dict[str, dict] = {}
        for rd in range_data:
            c = rd["country"]
            if c not in country_map:
                country_map[c] = {
                    "country": c,
                    "emoji": _country_emoji(c),
                    "total_ranges": 0,
                    "total_msgs": 0,
                    "ranges": [],
                }
            country_map[c]["total_ranges"] += 1
            country_map[c]["total_msgs"] += rd["count"]
            country_map[c]["ranges"].append({
                "type": rd["type"],
                "range_num": rd["range_num"],
                "count": rd["count"],
            })

        # Sort countries by total_msgs desc
        countries = sorted(
            country_map.values(),
            key=lambda x: x["total_msgs"],
            reverse=True
        )
        # Sort ranges within each country by count desc
        for c in countries:
            c["ranges"].sort(key=lambda x: x["count"], reverse=True)

        # Top 20 ranges overall by count
        top_ranges = sorted(range_data, key=lambda x: x["count"], reverse=True)[:20]

        total_msgs = sum(rd["count"] for rd in range_data)

        return {
            "countries": countries,
            "top_ranges": top_ranges,
            "total_ranges": len(range_data),
            "total_msgs": total_msgs,
        }
