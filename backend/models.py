"""Wspólny format rekordu wydarzenia/miejsca (patrz CLAUDE.md).

Zasada: pole, którego źródło nie podaje, ma wartość None ("brak danych").
Nigdy nie zgadujemy ceny, zniżki, godziny ani dostępności.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class Discount(BaseModel):
    type: Literal["student", "kmg", "senior", "dziecko", "rodzina", "inna"]
    price: Optional[float] = None
    source_text: str  # dosłowny fragment ze źródła, z którego wynika zniżka


class Accessibility(BaseModel):
    step_free: Optional[bool] = None
    elevator: Optional[bool] = None
    toilet: Optional[bool] = None
    induction_loop: Optional[bool] = None
    source_url: Optional[str] = None  # skąd pochodzi informacja o dostępności
    notes: list[str] = Field(default_factory=list)  # dosłowne cytaty ze źródła (np. PJM, pętla)


class Venue(BaseModel):
    id: str
    name: str
    address: str
    source_url: str
    lat: Optional[float] = None
    lon: Optional[float] = None
    district: Optional[str] = None
    geo_source: Optional[str] = None
    osm_url: Optional[str] = None
    accessibility: Accessibility = Field(default_factory=Accessibility)


class Event(BaseModel):
    id: str
    title: str
    description: Optional[str] = None

    # Czas. start/end tylko jeśli źródło podaje godzinę (ISO, Europe/Warsaw).
    start: Optional[str] = None
    end: Optional[str] = None
    # Daty (YYYY-MM-DD) – zawsze, gdy źródło podaje dzień; dla wystaw zakres.
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    time_text: Optional[str] = None  # surowy zapis godzin ze źródła, np. "09:15, 11:15"

    venue_id: Optional[str] = None
    venue_name: Optional[str] = None
    address: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    district: Optional[str] = None
    geo_source: Optional[str] = None  # np. "nominatim" – współrzędne z geokodowania adresu

    osm_url: Optional[str] = None

    price_normal: Optional[float] = None
    price_reduced: Optional[float] = None
    price_min: Optional[float] = None
    price_max: Optional[float] = None
    price_text: Optional[str] = None  # dosłowny zapis ceny ze źródła
    is_free: Optional[bool] = None
    currency: str = "PLN"
    discounts: list[Discount] = Field(default_factory=list)

    category: Optional[str] = None
    tags: list[str] = Field(default_factory=list)
    indoor: Optional[bool] = None
    indoor_source_url: Optional[str] = None
    age_min: Optional[int] = None
    audience: Optional[str] = None  # np. "Dorośli, Młodzież" – dosłownie ze źródła
    languages: list[str] = Field(default_factory=list)
    accessibility: Accessibility = Field(default_factory=Accessibility)

    image_url: Optional[str] = None
    other_sources: list[str] = Field(default_factory=list)  # to samo wydarzenie w innych źródłach
    source: str
    source_url: str
    fetched_at: str
