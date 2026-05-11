from os import getenv

import requests
from dotenv import load_dotenv


load_dotenv()

API_KEY = getenv("EPA_API_KEY")
API_EMAIL = getenv("EPA_EMAIL")

if not API_KEY or not API_EMAIL:
    raise ValueError("Set EPA_API_KEY and EPA_EMAIL in your .env file")


def epa_get(endpoint: str, *, params: dict | None = None, timeout: int = 30):
    """Send a GET request with required EPA auth params."""
    final_params = {"email": API_EMAIL, "key": API_KEY, **(params or {})}
    base_url = "https://aqs.epa.gov/data/api/"
    response = requests.get(base_url + endpoint.lstrip("/"), params=final_params, timeout=timeout)

    if not response.ok:
        raise requests.HTTPError(
            f"{response.status_code} {response.reason}\nURL: {response.url}\nBody: {response.text}",
            response=response,
        )

    return response
