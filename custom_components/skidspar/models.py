"""Internal data models for the Skidspår integration (no Home Assistant imports)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class ChangeType(StrEnum):
    """Kinds of changes detected between two refreshes."""

    GROOMED = "groomed"
    STATUS_CHANGED = "status_changed"
    NEW_REPORT = "new_report"


@dataclass(frozen=True, slots=True)
class SearchResult:
    """A facility found via the search page."""

    name: str
    path: str

    @property
    def county(self) -> str:
        """Return the county slug from the path."""
        return self.path.strip("/").split("/")[0]

    @property
    def municipality(self) -> str:
        """Return the municipality slug from the path."""
        return self.path.strip("/").split("/")[1]


@dataclass(frozen=True, slots=True)
class Trail:
    """One trail with its grooming status."""

    trail_id: int
    name: str
    length_km: float | None
    active: bool
    classic_quality: float | None
    skate_quality: float | None
    last_groomed_classic: datetime | None
    last_groomed_skate: datetime | None
    lit: bool | None = None
    artificial_snow: bool | None = None
    classic: bool | None = None
    skate: bool | None = None
    dogs_allowed: bool | None = None
    track_fee: bool | None = None

    @property
    def display_name(self) -> str:
        """Return the name with the length, so trails with similar names can be told apart."""
        if self.length_km is None:
            return self.name
        length = f"{self.length_km:g}".replace(".", ",")
        if length in self.name.replace(".", ","):
            return self.name
        return f"{self.name} ({length} km)"

    @property
    def last_groomed(self) -> datetime | None:
        """Return the latest grooming time for any style."""
        times = [t for t in (self.last_groomed_classic, self.last_groomed_skate) if t]
        return max(times) if times else None


@dataclass(frozen=True, slots=True)
class TrackReport:
    """A rating given for one trail in a report. 0 on the site means "no rating"."""

    trail_id: int
    classic_rating: float | None
    skate_rating: float | None
    classic_status: int | None = None
    skate_status: int | None = None


@dataclass(frozen=True, slots=True)
class Report:
    """A report (comment) on the facility. The author's name is not kept."""

    report_id: int
    created: datetime | None
    comment: str | None
    grade: int | None
    by_admin: bool
    likes: int | None
    track_reports: tuple[TrackReport, ...] = ()
    unverified: bool = False
    automated: bool = False


@dataclass(frozen=True, slots=True)
class Facility:
    """Parsed facility page."""

    facility_id: int | None
    path: str
    name: str
    trails: tuple[Trail, ...]
    groomed_trails: int | None
    news: str | None
    reports: tuple[Report, ...] = ()

    @property
    def latest_report(self) -> Report | None:
        """Return the newest report."""
        if not self.reports:
            return None
        dated = [r for r in self.reports if r.created is not None]
        undated = [r for r in self.reports if r.created is None]
        if not dated:
            return max(undated, key=lambda r: r.report_id)
        best = max(dated, key=lambda r: (r.created, r.report_id))
        # A report without a readable date still counts as newer when the site
        # gave it a higher id than the newest dated one.
        newer = [r for r in undated if r.report_id > best.report_id]
        return max(newer, key=lambda r: r.report_id) if newer else best


@dataclass(frozen=True, slots=True)
class ChangeEvent:
    """A detected change, exposed through event entities."""

    change: ChangeType
    trail_id: int | None
    attributes: dict[str, str | int | float | None] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SkidsparData:
    """Coordinator data for one facility."""

    facility: Facility
    fetched: datetime
    trails: dict[int, Trail]
    events: tuple[ChangeEvent, ...]
    generation: int
