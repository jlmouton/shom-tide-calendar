import asyncio
import json
from pathlib import Path
import re
import urllib.parse

import httpx

OUTPUT_PATH = Path(__file__).resolve().parent.parent / "harbors_geo.json"


async def fetch_and_save():
    async with httpx.AsyncClient() as client:
        res = await client.get("https://maree.shom.fr/")
        match = re.search(
            r'<meta name="shom-horaires-des-marees/config/environment" content="(.*?)"',
            res.text,
        )
        if not match:
            print("No meta")
            return

        env_json = urllib.parse.unquote(match.group(1))
        env = json.loads(env_json)
        wfs_url = env.get("wfsHarborUrl")
        wfs_url_4326 = wfs_url.replace("EPSG:3857", "EPSG:4326")

        headers = {"Referer": "https://maree.shom.fr/"}
        res2 = await client.get(wfs_url_4326, headers=headers)
        data = res2.json()

        harbors = []
        for feature in data.get("features", []):
            props = feature.get("properties", {})
            geom = feature.get("geometry", {})
            cst = props.get("cst")
            name = props.get("toponyme")
            country = props.get("pays")

            coords = geom.get("coordinates", [None, None])
            lon = coords[0] if coords and len(coords) > 0 else None
            lat = coords[1] if coords and len(coords) > 1 else None

            if cst:
                harbors.append({
                    "id": cst,
                    "name": name,
                    "country": country,
                    "lat": lat,
                    "lon": lon,
                })

        with OUTPUT_PATH.open("w", encoding="utf-8") as f:
            json.dump(harbors, f, ensure_ascii=False, indent=2)

        print(f"Saved {len(harbors)} harbors to {OUTPUT_PATH}")


if __name__ == "__main__":
    asyncio.run(fetch_and_save())
