"""
server.py  —  Movie Booking MCP Server
=======================================
Proper MCP structure using FastMCP with @mcp.tool() decorators.

Three tools:
  1. search_movies       – IMDb search via RapidAPI (real movie data)
  2. check_calendar      – Google Calendar conflict check via RapidAPI
  3. book_movie_ticket   – Confirms a booking (stores locally)

RapidAPI endpoints used:
  • IMDb8 API         → https://rapidapi.com/apidojo/api/imdb8
  • Google Calendar   → https://rapidapi.com/search/google+calendar

Set in .env:
  RAPIDAPI_KEY
  GOOGLE_CALENDAR_ID
"""

import os
import uuid
from datetime import datetime

import requests
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

load_dotenv()

RAPIDAPI_KEY       = os.getenv("RAPIDAPI_KEY", "")
GOOGLE_CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "primary")

# In-memory booking store
bookings: list[dict] = []

# ── Create the MCP server ────────────────────────────────────────────────────
mcp = FastMCP(
    name="movie-booking",
    instructions=(
        "Movie ticket booking assistant. "
        "Always check_calendar before calling book_movie_ticket."
    ),
)


# ════════════════════════════════════════════════════════════════════════════
# Tool 1 — Search Movies  (IMDb via RapidAPI)
# ════════════════════════════════════════════════════════════════════════════

@mcp.tool()
def search_movies(movie_name: str, city: str = "Mumbai") -> dict:
    """
    Search for movies currently in theaters using the IMDb API on RapidAPI.
    Returns title, rating, genre, year, and available show times.

    Args:
        movie_name: The name of the movie to search for.
        city: City to find local show times (default: Mumbai).
    """
    url = "https://imdb8.p.rapidapi.com/title/find"
    headers = {
        "x-rapidapi-key":  RAPIDAPI_KEY,
        "x-rapidapi-host": "imdb8.p.rapidapi.com",
    }
    params = {"q": movie_name}

    # Fall back to demo immediately if no API key configured
    if not RAPIDAPI_KEY:
        return _demo_movies(movie_name, city, reason="RAPIDAPI_KEY not set in .env")

    try:
        resp = requests.get(url, headers=headers, params=params, timeout=10)
        resp.raise_for_status()
        data    = resp.json()
        results = data.get("results", [])

        # Filter to movies only (exclude TV shows/episodes)
        movies = [r for r in results if r.get("titleType") == "movie"][:3]

        if not movies:
            return {
                "found":   False,
                "message": f"No movies found for '{movie_name}'. Try a different title.",
            }

        formatted = []
        for m in movies:
            title_text = m.get("title", "Unknown")
            year       = m.get("year", "")
            rating     = m.get("ratings", {}).get("rating", "N/A")
            genres     = m.get("genres", [])
            image      = m.get("image", {}).get("url", "")

            formatted.append({
                "title":      title_text,
                "year":       year,
                "imdb_id":    m.get("id", "").replace("/title/", "").strip("/"),
                "rating":     rating,
                "genres":     genres,
                "poster_url": image,
                # Show times are simulated — swap with a ticketing API for live data
                "show_times": ["10:30", "13:45", "17:00", "20:15", "23:00"],
                "theater":    f"PVR {city}",
                "price_inr":  {"standard": 200, "premium": 350, "recliner": 500},
            })

        return {
            "found":  True,
            "query":  movie_name,
            "city":   city,
            "movies": formatted,
        }

    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response else 0
        if status in (401, 403):
            return _demo_movies(movie_name, city, reason="Invalid RAPIDAPI_KEY")
        if status == 429:
            return _demo_movies(movie_name, city, reason="RapidAPI rate limit reached")
        return _demo_movies(movie_name, city, reason=f"HTTP {status}")

    except requests.exceptions.Timeout:
        return _demo_movies(movie_name, city, reason="IMDb API timed out")

    except Exception as exc:
        return _demo_movies(movie_name, city, reason=str(exc))


# ════════════════════════════════════════════════════════════════════════════
# Tool 2 — Check Calendar  (Google Calendar via RapidAPI)
# ════════════════════════════════════════════════════════════════════════════

@mcp.tool()
def check_calendar(date: str, start_time: str, end_time: str) -> dict:
    """
    Check Google Calendar for conflicts on a given date and time range.
    Always call this before booking to avoid double-booking.

    Args:
        date:       Date to check in YYYY-MM-DD format (e.g. '2025-06-15').
        start_time: Show start time in HH:MM 24-hour format (e.g. '18:00').
        end_time:   Show end time in HH:MM 24-hour format (e.g. '20:30').
    """
    url = "https://google-calendar3.p.rapidapi.com/calendars/calendarId/events"
    headers = {
        "x-rapidapi-key":  RAPIDAPI_KEY,
        "x-rapidapi-host": "google-calendar3.p.rapidapi.com",
    }
    params = {
        "calendarId":   GOOGLE_CALENDAR_ID,
        "timeMin":      f"{date}T{start_time}:00+05:30",
        "timeMax":      f"{date}T{end_time}:00+05:30",
        "singleEvents": "true",
        "orderBy":      "startTime",
    }

    if not RAPIDAPI_KEY:
        return _demo_calendar(date, start_time, end_time, reason="RAPIDAPI_KEY not set in .env")

    try:
        resp = requests.get(url, headers=headers, params=params, timeout=10)
        resp.raise_for_status()
        items = resp.json().get("items", [])

        if not items:
            return {
                "available": True,
                "slot":      f"{date} {start_time}–{end_time}",
                "message":   f"You are free on {date} from {start_time} to {end_time}.",
                "conflicts": [],
            }

        conflicts = [
            {
                "title": e.get("summary", "Busy"),
                "start": e.get("start", {}).get("dateTime", ""),
                "end":   e.get("end",   {}).get("dateTime", ""),
            }
            for e in items
        ]
        return {
            "available": False,
            "slot":      f"{date} {start_time}–{end_time}",
            "message":   f"{len(conflicts)} conflict(s) found on {date}.",
            "conflicts": conflicts,
        }

    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if e.response else 0
        if status in (401, 403):
            return _demo_calendar(date, start_time, end_time,
                                  reason="Invalid or missing RAPIDAPI_KEY / GOOGLE_CALENDAR_ID")
        return {"error": f"Calendar API error (HTTP {status})"}

    except Exception as exc:
        return _demo_calendar(date, start_time, end_time, reason=str(exc))


# ════════════════════════════════════════════════════════════════════════════
# Tool 3 — Book Movie Ticket
# ════════════════════════════════════════════════════════════════════════════

@mcp.tool()
def book_movie_ticket(
    movie_name: str,
    date:       str,
    show_time:  str,
    seats:      int,
    theater:    str = "PVR Cinemas",
    seat_type:  str = "standard",
) -> dict:
    """
    Book movie tickets after confirming the calendar slot is free.
    Returns a confirmed booking with ID, seat details, and total cost in INR.

    Args:
        movie_name: Name of the movie to book.
        date:       Show date in YYYY-MM-DD format.
        show_time:  Show time in HH:MM 24-hour format (e.g. '18:00').
        seats:      Number of seats to book (1–10).
        theater:    Theater name (default: PVR Cinemas).
        seat_type:  Seat category — 'standard' (₹200), 'premium' (₹350), or 'recliner' (₹500).
    """
    if seats < 1 or seats > 10:
        return {"error": "seats must be between 1 and 10"}

    if seat_type not in ("standard", "premium", "recliner"):
        return {"error": f"Invalid seat_type '{seat_type}'. Choose: standard, premium, recliner"}

    price_map      = {"standard": 200, "premium": 350, "recliner": 500}
    price_per_seat = price_map[seat_type]

    # Calculate end time (average movie = 2 hr 30 min)
    h, m       = map(int, show_time.split(":"))
    total_mins = h * 60 + m + 150
    end_time   = f"{(total_mins // 60) % 24:02d}:{total_mins % 60:02d}"

    booking = {
        "booking_id":     f"BK-{uuid.uuid4().hex[:8].upper()}",
        "status":         "CONFIRMED",
        "movie":          movie_name,
        "date":           date,
        "show_time":      show_time,
        "end_time":       end_time,
        "theater":        theater,
        "seat_type":      seat_type,
        "seats":          seats,
        "price_per_seat": price_per_seat,
        "total_amount":   seats * price_per_seat,
        "currency":       "INR",
        "booked_at":      datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "instructions":   "Arrive 15 min early. Carry a valid photo ID.",
    }

    bookings.append(booking)
    return booking


# ════════════════════════════════════════════════════════════════════════════
# Demo fallbacks  (used when API key is missing or rate-limited)
# ════════════════════════════════════════════════════════════════════════════

def _demo_movies(query: str, city: str, reason: str = "") -> dict:
    note = f"Demo data ({reason})" if reason else "Demo data — set RAPIDAPI_KEY in .env"
    return {
        "found":  True,
        "query":  query,
        "city":   city,
        "note":   note,
        "movies": [
            {
                "title":      f"{query.title()}",
                "year":       "2025",
                "imdb_id":    "tt9999001",
                "rating":     "7.8",
                "genres":     ["Action", "Adventure"],
                "poster_url": "",
                "show_times": ["10:30", "13:45", "17:00", "20:15", "23:00"],
                "theater":    f"PVR {city}",
                "price_inr":  {"standard": 200, "premium": 350, "recliner": 500},
            }
        ],
    }


def _demo_calendar(date: str, start_time: str, end_time: str, reason: str = "") -> dict:
    note = f"Demo data ({reason})" if reason else "Demo data — set RAPIDAPI_KEY in .env"
    # Simulate Tuesday evenings 18:00–20:00 as busy
    try:
        dt           = datetime.strptime(date, "%Y-%m-%d")
        has_conflict = dt.weekday() == 1 and start_time < "20:00" and end_time > "18:00"
    except ValueError:
        has_conflict = False

    if has_conflict:
        return {
            "available": False,
            "slot":      f"{date} {start_time}–{end_time}",
            "message":   "Conflict found on that slot.",
            "conflicts": [{"title": "Weekly team standup",
                           "start": f"{date}T18:00:00+05:30",
                           "end":   f"{date}T19:30:00+05:30"}],
            "note":      note,
        }
    return {
        "available": True,
        "slot":      f"{date} {start_time}–{end_time}",
        "message":   f"You are free on {date} from {start_time} to {end_time}.",
        "conflicts": [],
        "note":      note,
    }


# ════════════════════════════════════════════════════════════════════════════
# Entry point
# ════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    mcp.run(transport="stdio")