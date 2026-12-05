"""Offline household water storage planning from CDC guidance."""

from typing import TypedDict

MAX_PEOPLE = 1000
MAX_DAYS = 365
SOURCE = "cdc_emergency_water_supply.md"
URL = "https://www.cdc.gov/water-emergency/about/how-to-create-and-store-an-emergency-water-supply.html"
ASSUMPTIONS = (
    "Plan for at least three days and aim for two weeks when possible. "
    "Consider additional water for pregnancy, illness, pets, or hot climates."
)


class WaterSupply(TypedDict):
    people: int
    days: int
    baseline_us_gallons: int
    us_gallons_per_person_per_day: int
    assumptions: str
    source_filename: str
    source_url: str


def calculate_water_supply(people: int, days: int) -> WaterSupply:
    for value, upper in ((people, MAX_PEOPLE), (days, MAX_DAYS)):
        if type(value) is not int or not 1 <= value <= upper:
            raise ValueError("People and days must be whole numbers within the supported bounds.")
    return {
        "people": people,
        "days": days,
        "baseline_us_gallons": people * days,
        "us_gallons_per_person_per_day": 1,
        "assumptions": ASSUMPTIONS,
        "source_filename": SOURCE,
        "source_url": URL,
    }

