# Technical Specification: SHOM Tide to Webcal Microservice

## 1. Overview
Build a lightweight Python microservice that acts as a bridge between the SHOM Tide "Grande" JS widget and Google Calendar. The service will fetch the 7-day forecast widget, extract the injected HTML, parse the tide tables, and dynamically generate an `.ics` (iCalendar) feed. 

The service must implement anti-bot evasion by mimicking a real browser and aggressively utilize HTTP caching headers to minimize load on the upstream SHOM servers. It will be deployed to Google Cloud Run.

## 2. Technology Stack
*   **Language:** Python 3.10+
*   **Web Framework:** `FastAPI` (with `uvicorn`)
*   **HTTP Client:** `httpx` (Standard async HTTP requests)
*   **HTML Parser:** `beautifulsoup4`
*   **Calendar Generator:** `icalendar`
*   **Internal Caching:** `cachetools` (In-memory TTL caching as a fallback safety measure)
*   **Deployment:** Google Cloud Run (Containerized via Docker)

## 3. Core Modules & Implementation Logic

### Module A: Data Fetcher & JS-to-HTML Extractor
**Objective:** Retrieve the 7-day widget securely without triggering bot protections, then convert the JS payload into parseable HTML.
1.  **Endpoint to target:** `https://services.data.shom.fr/hdm/vignette/grande/{harbor_id}?locale=en`
2.  **Request Headers:** Configure the `httpx` client to mimic a standard desktop web browser. You MUST include headers such as:
    *   `User-Agent`: (e.g., `Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36`)
    *   `Accept`: `text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8`
    *   `Accept-Language`: `en-US,en;q=0.5`
    *   `Sec-Fetch-Dest`: `document`
    *   `Sec-Fetch-Mode`: `navigate`
3.  **Extraction Logic:**
    *   The SHOM server returns a JavaScript file consisting of lines like: `ifrm.document.write('...HTML data...');`
    *   Read the HTTP response as plain text.
    *   Use a Regular Expression to extract everything inside the `document.write` single quotes. Example regex: `r"ifrm\.document\.write\('(.*?)'\);"`
    *   Concatenate all matched groups into a single standard HTML string.

### Module B: HTML Parser (BeautifulSoup)
**Objective:** Extract structured data from the concatenated HTML string.
1.  Load the HTML string into BeautifulSoup.
2.  Find all `<table>` elements on the page (representing a 1-week forecast).
3.  **Iterate through tables:**
    *   **Extract Date:** Target `thead > tr > th`. The text will be in the format `MM/DD/YYYY`.
    *   **Iterate through rows:** Target `tbody > tr`.
    *   **Extract Data Points:** 
        *   Column 1: Type (`HW` for High Water or `LW` for Low Water).
        *   Column 2: Time (Format `HH:MM`).
        *   Column 3: Height (Float, e.g., `2.53`).
        *   Column 4: Coefficient (Integer, e.g., `48`, or `---` for low tides).
4.  **Data Normalization:** Create a standardized Python dictionary for each tide event containing: `type`, `datetime` (parsed as a timezone-aware UTC datetime object, since the widget uses Standard/UTC time), `height`, and `coefficient`.

### Module C: iCalendar Generator
**Objective:** Convert the structured tide data into a strictly valid `.ics` feed.
1.  Initialize an `icalendar.Calendar` object.
2.  Set calendar headers: 
    *   `prodid`: `-//SHOM 7-Day Tide Calendar//EN`
    *   `version`: `2.0`
    *   `X-WR-CALNAME`: `Tides {harbor_id}`
    *   `X-PUBLISHED-TTL`: `PT12H` (Instructs Google Calendar to refresh every 12 hours).
3.  **Event Generation:** For each tide dictionary:
    *   Create an `icalendar.Event`.
    *   **Time Block:** Set `dtstart` to `peak_time` and `dtend` to `peak_time + 30 minutes`.
    *   **Summary (Title):** High Tide: `🔺 High Tide (Coeff: {coeff})` | Low Tide: `🔻 Low Tide`
    *   **Description:** `Height: {height}m`
    *   Add the event to the Calendar.
4.  Return the calendar payload using `cal.to_ical()`.

### Module D: API Routing & Caching (FastAPI)
**Objective:** Serve the ICS file with strict caching directives to allow Google Calendar (and intermediate CDNs) to cache the payload, preventing excess load on SHOM.
1.  Initialize the FastAPI app.
2.  Configure internal `cachetools.TTLCache` (e.g., `maxsize=100`, `ttl=43200` for a 12-hour internal cache) to protect against traffic spikes bypassing the CDN.
3.  Create a single GET route: `GET /tides/{harbor_id}.ics`
4.  **Route Logic:**
    *   Check internal cache. If missing, execute Modules A, B, and C, then store the `.ics` string in the cache.
    *   Construct the FastAPI `Response`.
    *   **Crucial step - Set Response Headers:** 
        *   `Cache-Control`: `public, max-age=43200, s-maxage=43200` (Flags data as public and tells requesting services to cache it for 12 hours).
        *   `Content-Type`: `text/calendar; charset=utf-8`
    *   Return the Response.

## 4. Deployment Requirements (Google Cloud Run)
*   **Dependencies:** Create a `requirements.txt` containing `fastapi`, `uvicorn`, `httpx`, `beautifulsoup4`, `icalendar`, `cachetools`.
*   **Dockerization:** Write a `Dockerfile` utilizing the official `python:3.11-slim` image. Ensure it sets the `PORT` environment variable (Cloud Run defaults to 8080) and uses `uvicorn main:app --host 0.0.0.0 --port $PORT`.
*   **Cloud Run Configuration:**
    *   Deploy as a fully managed Cloud Run service.
    *   Allow unauthenticated invocations (so Google Calendar can reach it).
    *   Concurrency can be set high (e.g., 80) as this is a heavily cached, lightweight async application.
