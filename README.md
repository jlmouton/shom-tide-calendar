# SHOM Tide Webcal Microservice

**Live App:** [https://shom-tide-webcal.ljmsite.com/](https://shom-tide-webcal.ljmsite.com/)

## What it Does
This microservice acts as a bridge between the official SHOM (French service hydrographique et océanographique de la Marine) tide forecasts and standard calendar applications like Google Calendar. It fetches the live 7-day tide forecast for various harbors, extracts the data, and generates a dynamic `.ics` (iCalendar) feed. 

It includes a responsive frontend that allows users to easily search through all available global tide stations and add the live forecasts directly to their personal calendars with a single click.

## How it Works
1. **Frontend Interface:** The root endpoint (`/`) serves a rich HTML/CSS interface built with modern web aesthetics (glassmorphism, smooth animations) so users can interact with the data easily.
2. **Station Discovery:** The backend fetches and parses the live master list of all SHOM stations via the `/tides` endpoint.
3. **Dynamic Web Scraping:** When a specific calendar feed is requested (`/tides/{harbor_id}.ics`), the backend securely requests the SHOM JavaScript widget, mimicking a real browser.
4. **Data Extraction:** It extracts the raw HTML embedded inside the JS payload and uses `BeautifulSoup` to parse the 7-day tide tables.
5. **iCalendar Generation:** It converts the high/low tide times into precise UTC-aware datetime objects and dynamically constructs a valid `.ics` feed using the `icalendar` library.
6. **Caching & Resiliency:** To prevent overloading SHOM's upstream servers (and avoid IP bans), the microservice uses a fast in-memory TTL cache (`cachetools`) and injects aggressive `Cache-Control` headers so downstream calendar clients and CDNs can safely cache the payloads.

## How to Run it Locally

### Prerequisites
Ensure you have Python 3.10+ installed on your machine.

### Setup
1. Navigate to the project directory in your terminal.
2. Install the required dependencies:
   ```bash
   pip install -r requirements.txt
   ```

### Running the Server
You can start the server locally in one of two ways:

**Option 1: Using Python Directly**
```bash
python main.py
```

**Option 2: Using Uvicorn (FastAPI Standard)**
```bash
uvicorn main:app --reload --port 8080
```

Once the server is running, open your web browser and navigate to **http://localhost:8080** to test the frontend and endpoints.

## How to Deploy (Google Cloud Run)

This application is designed to be highly concurrent and completely stateless, making it perfect for Google Cloud Run. A `Dockerfile` is included to easily containerize the app.

### Deployment Prerequisites
* You must have the [Google Cloud CLI (`gcloud`)](https://cloud.google.com/sdk/docs/install) installed and authenticated.
* You need an active Google Cloud Project.

### Deploying with the built-in script
We have included a streamlined shell script (`deploy.sh`) that automates the deployment process.

1. Ensure the script is executable:
   ```bash
   chmod +x deploy.sh
   ```
2. Execute the deployment:
   ```bash
   ./deploy.sh
   ```

The script will compile the Docker container, push it to your Google Cloud environment, and deploy it as a fully managed, publicly accessible Cloud Run service optimized with high concurrency. Upon success, the terminal will print the public URL of your new live application.

