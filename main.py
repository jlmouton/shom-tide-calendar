import re

# Allowlist for harbor IDs: only uppercase/lowercase letters, digits, hyphens, underscores.
# Longest real ID in harbors_geo.json is 25 chars; 50 gives comfortable headroom.
HARBOR_ID_RE = re.compile(r'^[A-Za-z0-9_-]{1,50}$')

def sanitize_ical_text(value: str, max_len: int = 200) -> str:
    """Strip control characters (CR, LF, etc.) that could inject iCal properties."""
    value = re.sub(r'[\x00-\x1F\x7F]', '', value)
    return value[:max_len]
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET
from fastapi import FastAPI, HTTPException, Response, Request
from fastapi.responses import FileResponse
from bs4 import BeautifulSoup
from icalendar import Calendar, Event
import httpx
from cachetools import TTLCache

app = FastAPI(title="SHOM Tide Webcal Microservice")

# 12 hours TTL Cache
cache = TTLCache(maxsize=100, ttl=43200)

@app.get("/", response_class=FileResponse)
async def serve_index():
    return FileResponse("index.html")

@app.get("/favicon.svg", response_class=FileResponse)
async def serve_favicon_svg():
    return FileResponse("favicon.svg", media_type="image/svg+xml")

@app.get("/favicon.ico", response_class=FileResponse)
async def serve_favicon_ico():
    return FileResponse("favicon.svg", media_type="image/svg+xml")

@app.get("/tides")
async def list_harbors(request: Request):
    # Check cache for harbors list
    if "harbors_list" in cache:
        return cache["harbors_list"]
        
    import json
    try:
        with open("harbors_geo.json", "r", encoding="utf-8") as f:
            geo_data = json.load(f)
    except FileNotFoundError:
        raise HTTPException(status_code=500, detail="harbors_geo.json not found")
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail="Failed to parse harbors_geo.json")
        
    harbors = []
    base_url = str(request.base_url).rstrip('/')
    
    for h in geo_data:
        cst = h.get("id")
        if cst:
            harbor_entry = h.copy()
            harbor_entry["webcal_url"] = f"webcal://{request.url.netloc}/tides/{cst}.ics"
            harbor_entry["ics_url"] = f"{base_url}/tides/{cst}.ics"
            harbors.append(harbor_entry)
            
    cache["harbors_list"] = harbors
    return harbors

@app.get("/tides/{harbor_id}.ics")
async def get_tides_ics(harbor_id: str, lang: str = "en"):
    # Validate harbor_id against strict allowlist to prevent SSRF and iCal injection
    if not HARBOR_ID_RE.match(harbor_id):
        raise HTTPException(status_code=400, detail="Invalid harbor ID")

    if lang not in ["en", "fr"]:
        lang = "en"
        
    # Check internal cache
    cache_key = f"{harbor_id}_{lang}"
    if cache_key in cache:
        ics_data = cache[cache_key]
        return Response(
            content=ics_data,
            media_type="text/calendar; charset=utf-8",
            headers={
                "Cache-Control": "public, max-age=43200, s-maxage=43200"
            }
        )
    
    # Fetch data
    url = f"https://services.data.shom.fr/hdm/vignette/grande/{harbor_id}?locale={lang}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate"
    }

    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, headers=headers, timeout=10.0)
            response.raise_for_status()
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                raise HTTPException(status_code=404, detail="Harbor ID not found")
            raise HTTPException(status_code=502, detail="Upstream SHOM server error")
        except httpx.RequestError:
            raise HTTPException(status_code=502, detail="Failed to connect to SHOM server")
    
    text_data = response.text
    
    # Extract HTML
    matches = re.findall(r"ifrm\.document\.write\('(.*?)'\);", text_data)
    if not matches:
        raise HTTPException(status_code=502, detail="Failed to parse SHOM widget data")
        
    html_content = "".join(matches)

    # Guard against unexpectedly large upstream responses
    if len(html_content) > 200_000:
        raise HTTPException(status_code=502, detail="Upstream response unexpectedly large")
    
    # Parse HTML
    soup = BeautifulSoup(html_content, 'html.parser')

    # Extract Timezone
    harbor_tz = ZoneInfo("Europe/Paris") # default
    utc_p = soup.find('p', class_='utc')
    if utc_p:
        tz_text = utc_p.get_text(strip=True).replace('Time system :', '').strip()
        if tz_text != 'Standard time' and 'UTC' in tz_text:
            # Handle formats like "UTC+0", "UTC--10", "UTC-4"
            offset_str = tz_text.replace('UTC', '').replace('--', '-').replace('+', '')
            try:
                offset_hours = int(offset_str)
                harbor_tz = timezone(timedelta(hours=offset_hours))
            except ValueError:
                pass

    tables = soup.find_all('table')
    
    if not tables:
        raise HTTPException(status_code=502, detail="No tide data found in widget")

    tide_events = []
    
    for table in tables:
        # Extract Date
        th = table.select_one('thead > tr > th')
        if th:
            date_str = th.get_text(strip=True)
        else:
            # For the current day, the thead is commented out
            date_str = str(table)
            
        # Match a date format like DD/MM/YYYY or MM/DD/YYYY
        date_match = re.search(r"(\d{2}/\d{2}/\d{4})", date_str)
        if not date_match:
            continue
            
        date_val = date_match.group(1)
        try:
            if lang == "fr":
                base_date = datetime.strptime(date_val, "%d/%m/%Y")
            else:
                base_date = datetime.strptime(date_val, "%m/%d/%Y")
        except ValueError:
            continue

        # Iterate rows
        tbody = table.find('tbody')
        if not tbody:
            continue
            
        for tr in tbody.find_all('tr'):
            tds = tr.find_all('td')
            if len(tds) < 4:
                continue
                
            tide_type = sanitize_ical_text(tds[0].get_text(strip=True))
            time_str = tds[1].get_text(strip=True)
            height_str = sanitize_ical_text(tds[2].get_text(strip=True))
            coeff_str = sanitize_ical_text(tds[3].get_text(strip=True))
            
            # Parse time
            try:
                time_obj = datetime.strptime(time_str, "%H:%M").time()
            except ValueError:
                continue
                
            dt_aware = datetime.combine(base_date.date(), time_obj).replace(tzinfo=harbor_tz)
            
            tide_events.append({
                "type": tide_type,
                "datetime": dt_aware,
                "height": height_str,
                "coefficient": coeff_str
            })

    if not tide_events:
        raise HTTPException(status_code=502, detail="Failed to extract tide events")

    # Generate iCalendar
    cal = Calendar()
    cal.add('version', '2.0')
    if lang == 'fr':
        cal.add('prodid', '-//SHOM 7-Day Tide Calendar//FR')
        cal.add('X-WR-CALNAME', f'Marées {harbor_id}')
    else:
        cal.add('prodid', '-//SHOM 7-Day Tide Calendar//EN')
        cal.add('X-WR-CALNAME', f'Tides {harbor_id}')
    cal.add('X-PUBLISHED-TTL', 'PT12H')
    
    for event_data in tide_events:
        event = Event()
        dt = event_data['datetime']
        event.add('dtstart', dt)
        event.add('dtend', dt + timedelta(minutes=30))
        
        tide_type = event_data['type']
        coeff = event_data['coefficient']
        height = event_data['height']
        
        if tide_type.upper() in ['HW', 'PM']: # PM is Pleine Mer in French
            if lang == 'fr':
                summary = f"🔹 Pleine Mer (Coeff: {coeff})"
            else:
                summary = f"🔹 High Tide (Coeff: {coeff})"
        else:
            if lang == 'fr':
                summary = "🔻 Basse Mer"
            else:
                summary = "🔻 Low Tide"
            
        event.add('summary', summary)
        
        if lang == 'fr':
            event.add('description', f"Hauteur: {height}m")
        else:
            event.add('description', f"Height: {height}m")
            
        # Ensure a unique ID
        event.add('uid', f"{harbor_id}-{dt.strftime('%Y%m%dT%H%M%S')}@shom.webcal")
        
        cal.add_component(event)
        
    ics_string = cal.to_ical()
    
    # Save to cache
    cache[cache_key] = ics_string
    
    return Response(
        content=ics_string,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Cache-Control": "public, max-age=43200, s-maxage=43200"
        }
    )

if __name__ == "__main__":
    import uvicorn
    import os
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
