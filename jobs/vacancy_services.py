"""
Vacancy services: fetch, parse, and normalize live job vacancies from employer feeds.
"""
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
from urllib.parse import urljoin, urlparse

import requests
import feedparser
from django.conf import settings
from django.utils import timezone

from jobs.models import Vacancy
from sponsors.models import CHCompany

logger = logging.getLogger(__name__)


@dataclass
class ParsedVacancy:
    """Parsed vacancy data from a feed."""
    external_id: str
    title: str
    company_name: str
    company_number: Optional[str]
    description: str
    location: str
    salary_min: Optional[int]  # annual, in pence
    salary_max: Optional[int]
    salary_currency: str
    employment_type: str  # full_time, part_time, contract, internship
    remote_type: str  # onsite, hybrid, remote
    posted_at: Optional[datetime]
    expires_at: Optional[datetime]
    apply_url: str
    source: str  # greenhouse, lever, ashby, workday, rss, manual
    raw_data: Dict[str, Any]


class BaseVacancySource:
    """Base class for vacancy sources."""

    def fetch(self) -> List[ParsedVacancy]:
        raise NotImplementedError

    def parse(self, raw_data: Dict[str, Any]) -> Optional[ParsedVacancy]:
        raise NotImplementedError


class GreenhouseSource(BaseVacancySource):
    """Fetch vacancies from Greenhouse job boards."""

    def __init__(self, company_name: str, greenhouse_token: str = None):
        self.company_name = company_name
        self.token = greenhouse_token
        self.base_url = f"https://boards-api.greenhouse.io/v1/boards/{company_name}/jobs"

    def fetch(self) -> List[ParsedVacancy]:
        headers = {}
        if self.token:
            headers["Authorization"] = f"Basic {self.token}"

        try:
            response = requests.get(self.base_url, headers=headers, timeout=30)
            response.raise_for_status()
            data = response.json()
            vacancies = []
            for job in data.get("jobs", []):
                parsed = self.parse(job)
                if parsed:
                    vacancies.append(parsed)
            return vacancies
        except Exception as e:
            logger.error(f"Failed to fetch Greenhouse jobs for {self.company_name}: {e}")
            return []

    def parse(self, job: Dict) -> Optional[ParsedVacancy]:
        try:
            # Extract location
            location_parts = []
            if job.get("location", {}).get("name"):
                location_parts.append(job["location"]["name"])
            location = ", ".join(location_parts)

            # Extract salary
            salary_min = None
            salary_max = None
            if job.get("salary_range"):
                # Format: "£40,000 - £60,000"
                salary_text = job["salary_range"]
                matches = re.findall(r"[\d,]+", salary_text)
                if len(matches) >= 2:
                    salary_min = int(matches[0].replace(",", "")) * 100
                    salary_max = int(matches[1].replace(",", "")) * 100
                elif len(matches) == 1:
                    salary_min = int(matches[0].replace(",", "")) * 100

            return ParsedVacancy(
                external_id=str(job.get("id", "")),
                title=job.get("title", ""),
                company_name=self.company_name,
                company_number=None,
                description=job.get("content", "") or job.get("description", ""),
                location=location,
                salary_min=salary_min,
                salary_max=salary_max,
                salary_currency="GBP",
                employment_type=job.get("employment_type", "full_time"),
                remote_type=self._parse_remote_type(job),
                posted_at=self._parse_date(job.get("created_at")),
                expires_at=self._parse_date(job.get("updated_at")),
                apply_url=job.get("absolute_url", ""),
                source="greenhouse",
                raw_data=job,
            )
        except Exception as e:
            logger.warning(f"Failed to parse Greenhouse job: {e}")
            return None

    def _parse_remote_type(self, job: Dict) -> str:
        location = job.get("location", {}).get("name", "").lower()
        if "remote" in location:
            return "remote"
        elif "hybrid" in location:
            return "hybrid"
        return "onsite"

    def _parse_date(self, date_str: Optional[str]) -> Optional[datetime]:
        if not date_str:
            return None
        try:
            return datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        except Exception:
            return None


class LeverSource(BaseVacancySource):
    """Fetch vacancies from Lever job boards."""

    def __init__(self, company_name: str):
        self.company_name = company_name
        self.base_url = f"https://api.lever.co/v0/postings/{company_name}"

    def fetch(self) -> List[ParsedVacancy]:
        try:
            response = requests.get(self.base_url, timeout=30)
            response.raise_for_status()
            data = response.json()
            vacancies = []
            for job in data:
                parsed = self.parse(job)
                if parsed:
                    vacancies.append(parsed)
            return vacancies
        except Exception as e:
            logger.error(f"Failed to fetch Lever jobs for {self.company_name}: {e}")
            return []

    def parse(self, job: Dict) -> Optional[ParsedVacancy]:
        try:
            location_parts = []
            if job.get("categories", {}).get("location"):
                location_parts.append(job["categories"]["location"])
            if job.get("categories", {}).get("team"):
                location_parts.append(job["categories"]["team"])
            location = ", ".join(location_parts)

            salary_min = None
            salary_max = None
            if job.get("salary"):
                # Parse salary if present
                pass

            return ParsedVacancy(
                external_id=job.get("id", ""),
                title=job.get("text", ""),
                company_name=self.company_name,
                company_number=None,
                description=job.get("descriptionPlain", "") or job.get("description", ""),
                location=location,
                salary_min=None,
                salary_max=None,
                salary_currency="GBP",
                employment_type=job.get("categories", {}).get("commitment", "full_time"),
                remote_type=self._parse_remote_type(job),
                posted_at=self._parse_date(job.get("createdAt")),
                expires_at=None,
                apply_url=job.get("hostedUrl", ""),
                source="lever",
                raw_data=job,
            )
        except Exception as e:
            logger.warning(f"Failed to parse Lever job: {e}")
            return None

    def _parse_remote_type(self, job: Dict) -> str:
        location = (job.get("categories", {}).get("location", "") or "").lower()
        if "remote" in location:
            return "remote"
        return "onsite"

    def _parse_date(self, date_str: Optional[str]) -> Optional[datetime]:
        if not date_str:
            return None
        try:
            # Lever uses milliseconds since epoch
            if isinstance(date_str, (int, float)):
                return datetime.fromtimestamp(date_str / 1000)
            return datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        except Exception:
            return None


class AshbySource(BaseVacancySource):
    """Fetch vacancies from Ashby job boards."""

    def __init__(self, company_name: str):
        self.company_name = company_name
        self.base_url = f"https://api.ashbyhq.com/posting-api/job-board/{company_name}"

    def fetch(self) -> List[ParsedVacancy]:
        try:
            response = requests.get(self.base_url, timeout=30)
            response.raise_for_status()
            data = response.json()
            vacancies = []
            for job in data.get("jobs", []):
                parsed = self.parse(job)
                if parsed:
                    vacancies.append(parsed)
            return vacancies
        except Exception as e:
            logger.error(f"Failed to fetch Ashby jobs for {self.company_name}: {e}")
            return []

    def parse(self, job: Dict) -> Optional[ParsedVacancy]:
        try:
            location = job.get("location", "")
            salary_min = None
            salary_max = None
            if job.get("compensationTierSummary"):
                # Parse if available
                pass

            return ParsedVacancy(
                external_id=job.get("id", ""),
                title=job.get("title", ""),
                company_name=self.company_name,
                company_number=None,
                description=job.get("description", ""),
                location=location,
                salary_min=salary_min,
                salary_max=salary_max,
                salary_currency="GBP",
                employment_type=job.get("employmentType", "full_time"),
                remote_type=job.get("isRemote", False) and "remote" or "onsite",
                posted_at=self._parse_date(job.get("publishedDate")),
                expires_at=None,
                apply_url=job.get("jobUrl", ""),
                source="ashby",
                raw_data=job,
            )
        except Exception as e:
            logger.warning(f"Failed to parse Ashby job: {e}")
            return None

    def _parse_date(self, date_str: Optional[str]) -> Optional[datetime]:
        if not date_str:
            return None
        try:
            return datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        except Exception:
            return None


class RSSSource(BaseVacancySource):
    """Generic RSS/Atom feed parser for job boards."""

    def __init__(self, feed_url: str, company_name: str):
        self.feed_url = feed_url
        self.company_name = company_name

    def fetch(self) -> List[ParsedVacancy]:
        try:
            feed = feedparser.parse(self.feed_url)
            vacancies = []
            for entry in feed.entries:
                parsed = self.parse(entry)
                if parsed:
                    vacancies.append(parsed)
            return vacancies
        except Exception as e:
            logger.error(f"Failed to fetch RSS feed {self.feed_url}: {e}")
            return []

    def parse(self, entry) -> Optional[ParsedVacancy]:
        try:
            return ParsedVacancy(
                external_id=entry.get("id", entry.get("link", "")),
                title=entry.get("title", ""),
                company_name=self.company_name,
                company_number=None,
                description=entry.get("description", "") or entry.get("summary", ""),
                location=entry.get("location", ""),
                salary_min=None,
                salary_max=None,
                salary_currency="GBP",
                employment_type="full_time",
                remote_type="onsite",
                posted_at=self._parse_date(entry.get("published")),
                expires_at=None,
                apply_url=entry.get("link", ""),
                source="rss",
                raw_data={},
            )
        except Exception as e:
            logger.warning(f"Failed to parse RSS entry: {e}")
            return None

    def _parse_date(self, date_str: Optional[str]) -> Optional[datetime]:
        if not date_str:
            return None
        try:
            return datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        except Exception:
            try:
                from email.utils import parsedate_to_datetime
                return parsedate_to_datetime(date_str)
            except Exception:
                return None


class VacancyIngestionService:
    """Orchestrate vacancy ingestion from multiple sources."""

    def __init__(self):
        self.sources: List[BaseVacancySource] = []

    def add_source(self, source: BaseVacancySource):
        self.sources.append(source)

    def add_greenhouse(self, company_name: str, token: str = None):
        self.add_source(GreenhouseSource(company_name, token))

    def add_lever(self, company_name: str):
        self.add_source(LeverSource(company_name))

    def add_ashby(self, company_name: str):
        self.add_source(AshbySource(company_name))

    def add_rss(self, feed_url: str, company_name: str):
        self.add_source(RSSSource(feed_url, company_name))

    def ingest_all(self, dry_run: bool = False) -> Dict[str, int]:
        """Ingest vacancies from all sources."""
        stats = {"total": 0, "created": 0, "updated": 0, "errors": 0}

        for source in self.sources:
            try:
                vacancies = source.fetch()
                for vacancy in vacancies:
                    stats["total"] += 1
                    result = self._upsert_vacancy(vacancy)
                    if result == "created":
                        stats["created"] += 1
                    elif result == "updated":
                        stats["updated"] += 1
            except Exception as e:
                logger.error(f"Error ingesting from {source.__class__.__name__}: {e}")
                stats["errors"] += 1

        return stats

    def _upsert_vacancy(self, vacancy: ParsedVacancy) -> str:
        """Insert or update vacancy. Returns 'created', 'updated', or 'skipped'."""
        from jobs.models import Vacancy

        # Try to find existing vacancy
        vacancy_obj, created = Vacancy.objects.update_or_create(
            external_id=vacancy.external_id,
            source=vacancy.source,
            defaults={
                "title": vacancy.title,
                "company_name": vacancy.company_name,
                "company_number": vacancy.company_number,
                "description": vacancy.description,
                "location": vacancy.location,
                "salary_min": vacancy.salary_min,
                "salary_max": vacancy.salary_max,
                "salary_currency": vacancy.salary_currency,
                "employment_type": vacancy.employment_type,
                "remote_type": vacancy.remote_type,
                "posted_at": vacancy.posted_at,
                "expires_at": vacancy.expires_at,
                "apply_url": vacancy.apply_url,
                "source": vacancy.source,
                "raw_data": vacancy.raw_data,
            }
        )
        return "created" if created else "updated"