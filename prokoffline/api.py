"""Client for the Proko web API (https://www.proko.com/api).

This module has no Qt dependency so it can be tested and reused on its own.

Endpoints were mapped from the proko.com web app:
  POST session/password             {"session": {"uid", "password"}} -> sets jwt cookies
  POST two_factor_auth/verify       {"otp", "uid", "client", "access-token"}
  POST session/refresh              refreshes the jwt cookie using jwt-refresh
  GET  current_user
  GET  users/{id}/course_students   enrolled courses
  GET  courses/{id}
  GET  course_parts?filter[course_id_eq]=
  GET  lesson_groups?filter[course_part_id_eq]=
  GET  lessons?filter[lesson_group_id_eq]=
  GET  videos/{id}                   -> video_type ("vimeo") + video_id
  GET  attached_files?resource_type=lesson|course_part&resource_ids[]=
  GET  attached_files/downloads/{id}?course_id=  -> meta.url (signed)
"""

from __future__ import annotations

import http.cookiejar
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

import requests

BASE = "https://www.proko.com/api"
WEB = "https://www.proko.com"
IMG = "https://img-resizer.proko.com/resize"
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/140.0 Safari/537.36"
)


class ProkoError(Exception):
    pass


class AuthRequired(ProkoError):
    pass


class OfflineError(ProkoError):
    pass


class MfaRequired(ProkoError):
    def __init__(self, data: dict):
        super().__init__("Two-factor authentication required")
        self.data = data


# --------------------------------------------------------------------------- models


@dataclass
class Attachment:
    id: str
    filename: str
    size: int
    content_type: str
    resource_type: str  # "lesson" | "course_part"
    resource_id: str


@dataclass
class Lesson:
    id: str
    slug: str
    title: str
    number: int  # 1-based position in the whole course
    section: str
    description: str = ""
    video_id: str | None = None  # proko video id
    vimeo_id: str | None = None
    duration: float = 0.0
    playable: bool = False
    cover: str | None = None  # img-resizer signature
    attachments: list[Attachment] = field(default_factory=list)


@dataclass
class Course:
    id: str
    slug: str
    title: str
    short_description: str = ""
    description: str = ""
    duration: float = 0.0
    lessons_count: int = 0
    cover: str | None = None
    lessons: list[Lesson] = field(default_factory=list)
    attachments: list[Attachment] = field(default_factory=list)  # course-level files
    fetched_at: float = 0.0

    @property
    def has_content(self) -> bool:
        return bool(self.lessons)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Course":
        d = dict(d)
        lessons = []
        for ld in d.pop("lessons", []):
            ld = dict(ld)
            atts = [Attachment(**a) for a in ld.pop("attachments", [])]
            lessons.append(Lesson(**ld, attachments=atts))
        atts = [Attachment(**a) for a in d.pop("attachments", [])]
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known, lessons=lessons, attachments=atts)


@dataclass
class User:
    id: str
    name: str
    username: str
    avatar: str | None = None


def image_url(kind: str, signature: str | None, size: str) -> str | None:
    """kind: 'course/cover_image' | 'lesson/cover_image' | 'user/avatar'.

    The resizer only serves whitelisted sizes, e.g. course 800x450x1,
    lesson 264x148x2, avatar 164x164x2.
    """
    if not signature:
        return None
    return f"{IMG}/{kind}/{size}/{signature}"


# --------------------------------------------------------------------------- client


class ProkoClient:
    def __init__(self, cookie_path: Path):
        self.cookie_path = Path(cookie_path)
        self.jar = http.cookiejar.MozillaCookieJar(str(self.cookie_path))
        if self.cookie_path.exists():
            try:
                self.jar.load(ignore_discard=True, ignore_expires=True)
            except (OSError, http.cookiejar.LoadError):
                pass
        self.http = requests.Session()
        self.http.cookies = self.jar  # type: ignore[assignment]
        self.http.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Origin": WEB,
                "Referer": WEB + "/",
            }
        )
        self._refresh_lock = threading.Lock()
        self._user: User | None = None

    # ---- cookies / session persistence

    def save(self) -> None:
        self.cookie_path.parent.mkdir(parents=True, exist_ok=True)
        self.jar.save(ignore_discard=True, ignore_expires=True)
        os.chmod(self.cookie_path, 0o600)

    def has_session(self) -> bool:
        return any(c.name == "jwt" or c.name == "jwt-refresh" for c in self.jar)

    def set_cookie(
        self,
        name: str,
        value: str,
        domain: str = ".proko.com",
        path: str = "/",
        expires: int | None = None,
        secure: bool = True,
    ) -> None:
        c = http.cookiejar.Cookie(
            version=0, name=name, value=value, port=None, port_specified=False,
            domain=domain, domain_specified=True,
            domain_initial_dot=domain.startswith("."), path=path,
            path_specified=True, secure=secure, expires=expires, discard=expires is None,
            comment=None, comment_url=None, rest={}, rfc2109=False,
        )
        self.jar.set_cookie(c)

    def import_cookies_file(self, path: str | Path) -> int:
        """Import proko.com cookies from a Netscape/Mozilla cookies.txt export."""
        src = http.cookiejar.MozillaCookieJar(str(path))
        src.load(ignore_discard=True, ignore_expires=True)
        n = 0
        for c in src:
            if c.domain.lstrip(".").endswith("proko.com"):
                self.jar.set_cookie(c)
                n += 1
        if not n:
            raise ProkoError("No proko.com cookies found in that file.")
        self.save()
        return n

    def logout(self) -> None:
        try:
            self.http.delete(f"{BASE}/session", timeout=10)
        except requests.RequestException:
            pass
        self.jar.clear()
        self._user = None
        self.save()

    # ---- low level

    def _request(self, method: str, path: str, *, retry_auth: bool = True, **kw) -> Any:
        url = path if path.startswith("http") else f"{BASE}/{path}"
        kw.setdefault("timeout", 30)
        try:
            r = self.http.request(method, url, **kw)
        except requests.ConnectionError as e:
            raise OfflineError("Can't reach proko.com — are you offline?") from e
        except requests.Timeout as e:
            raise OfflineError("proko.com timed out") from e
        if r.status_code == 401:
            if retry_auth and self._refresh():
                return self._request(method, path, retry_auth=False, **kw)
            raise AuthRequired("Your session has expired. Please sign in again.")
        if r.status_code >= 400:
            raise ProkoError(_error_text(r))
        if not r.content:
            return {}
        try:
            return r.json()
        except ValueError:
            raise ProkoError(f"Unexpected response from {url} ({r.status_code})")

    def _get(self, path: str, **params) -> Any:
        return self._request("GET", path, params=params or None)

    def _list(self, path: str, per_page: int = 100, **params) -> list[dict]:
        out: list[dict] = []
        page = 1
        while True:
            d = self._get(path, page=page, per_page=per_page, **params)
            items = d.get("data") or []
            out.extend(items)
            total = (d.get("meta") or {}).get("paging", {}).get("total_count")
            if not items or total is None or len(out) >= total or len(items) < per_page:
                return out
            page += 1

    def _refresh(self) -> bool:
        if not any(c.name == "jwt-refresh" for c in self.jar):
            return False
        with self._refresh_lock:
            try:
                r = self.http.post(f"{BASE}/session/refresh", json={}, timeout=20)
            except requests.RequestException:
                return False
            if r.ok:
                self.save()
                return True
            return False

    # ---- auth

    def login(self, email: str, password: str) -> User:
        r = self._post_login("session/password", {"session": {"uid": email, "password": password}})
        return r

    def verify_mfa(self, mfa: dict, otp: str) -> User:
        token = mfa.get("access-token") or mfa.get("access_token") or mfa.get("token")
        body = {"otp": otp, "uid": mfa.get("uid"), "client": mfa.get("client"), "access-token": token}
        return self._post_login("two_factor_auth/verify", body)

    def _post_login(self, path: str, body: dict) -> User:
        try:
            r = self.http.post(f"{BASE}/{path}", json=body, timeout=30)
        except requests.RequestException as e:
            raise OfflineError("Can't reach proko.com — are you offline?") from e
        if r.status_code >= 400:
            raise ProkoError(_error_text(r))
        data = {}
        try:
            data = (r.json() or {}).get("data") or {}
        except ValueError:
            pass
        if isinstance(data, dict) and data.get("mfa_required"):
            raise MfaRequired(data)
        self.save()
        return self.current_user(force=True)

    def current_user(self, force: bool = False) -> User:
        if self._user and not force:
            return self._user
        d = self._get("current_user")["data"]
        if d.get("is_guest"):
            raise AuthRequired("Not signed in")
        sig = (d.get("avatar") or {}).get("signature")
        self._user = User(
            id=d["id"],
            name=d.get("name") or d.get("username") or "",
            username=d.get("username") or "",
            avatar=image_url("user/avatar", sig, "164x164x2"),
        )
        self.save()  # persist any rotated cookies
        return self._user

    # ---- catalogue

    def my_courses(self) -> list[Course]:
        user = self.current_user()
        seats = self._list(f"users/{user.id}/course_students", sort="-viewed_at,-created_at")
        ids = list(dict.fromkeys(s["course_id"] for s in seats if s.get("course_id")))
        with ThreadPoolExecutor(8) as ex:
            courses = list(ex.map(self.course, ids))
        return courses

    def course(self, course_id: str) -> Course:
        d = self._get(f"courses/{course_id}")["data"]
        return Course(
            id=d["id"],
            slug=d.get("slug") or d["id"],
            title=d.get("title") or "Untitled course",
            short_description=d.get("short_description") or "",
            description=d.get("description") or "",
            duration=float(d.get("duration") or 0),
            lessons_count=int(d.get("published_lessons_count") or 0),
            cover=(d.get("cover_image") or {}).get("signature"),
        )

    def load_content(self, course: Course) -> Course:
        """Fill course.lessons / course.attachments (network heavy, run in a worker)."""
        parts = sorted(
            self._list("course_parts", **{"filter[course_id_eq]": course.id}),
            key=lambda p: p.get("position") or 0,
        )
        multi_part = len(parts) > 1

        with ThreadPoolExecutor(8) as ex:
            groups_per_part = list(
                ex.map(
                    lambda p: sorted(
                        self._list("lesson_groups", **{"filter[course_part_id_eq]": p["id"]}),
                        key=lambda g: g.get("position") or 0,
                    ),
                    parts,
                )
            )
            flat_groups = [(p, g) for p, gs in zip(parts, groups_per_part) for g in gs]
            lessons_per_group = list(
                ex.map(
                    lambda pg: sorted(
                        self._list("lessons", **{"filter[lesson_group_id_eq]": pg[1]["id"]}),
                        key=lambda l: l.get("position") or 0,
                    ),
                    flat_groups,
                )
            )

            lessons: list[Lesson] = []
            for (part, group), raw_lessons in zip(flat_groups, lessons_per_group):
                section = group.get("title") or ""
                if multi_part:
                    section = f"{part.get('title', '')} · {section}"
                for raw in raw_lessons:
                    if raw.get("hidden"):
                        continue
                    lessons.append(
                        Lesson(
                            id=raw["id"],
                            slug=raw.get("slug") or raw["id"],
                            title=raw.get("title") or "Untitled lesson",
                            number=len(lessons) + 1,
                            section=section,
                            description=raw.get("premium_description")
                            or raw.get("description")
                            or raw.get("short_description")
                            or "",
                            video_id=raw.get("premium_video_id") or raw.get("free_video_id"),
                            cover=(raw.get("cover_image") or {}).get("signature"),
                        )
                    )

            # Fallback: course has no parts/groups but has a playlist of slugs.
            if not lessons:
                slugs = self._get(f"courses/{course.id}/playlist").get("meta", {}).get("lessons", [])
                raws = list(ex.map(lambda s: self._get(f"lessons/{s}")["data"], slugs))
                for raw in raws:
                    lessons.append(
                        Lesson(
                            id=raw["id"], slug=raw.get("slug") or raw["id"],
                            title=raw.get("title") or "Untitled lesson",
                            number=len(lessons) + 1, section="",
                            description=raw.get("premium_description") or raw.get("description") or "",
                            video_id=raw.get("premium_video_id") or raw.get("free_video_id"),
                            cover=(raw.get("cover_image") or {}).get("signature"),
                        )
                    )

            # Video metadata (vimeo id, duration, access) — one call per video.
            def video(lesson: Lesson) -> None:
                if not lesson.video_id:
                    return
                try:
                    v = self._get(f"videos/{lesson.video_id}")["data"]
                except ProkoError:
                    return
                lesson.duration = float(v.get("duration") or 0)
                lesson.playable = bool(v.get("is_playable"))
                if v.get("video_type") == "vimeo" and v.get("video_id"):
                    lesson.vimeo_id = str(v["video_id"])

            list(ex.map(video, lessons))

        # Attachments, batched.
        by_lesson = {l.id: l for l in lessons}
        for chunk in _chunks(list(by_lesson), 40):
            for a in self._attachments("lesson", chunk):
                if a.resource_id in by_lesson:
                    by_lesson[a.resource_id].attachments.append(a)
        course.attachments = self._attachments("course_part", [p["id"] for p in parts]) if parts else []
        course.lessons = lessons
        course.lessons_count = len(lessons) or course.lessons_count
        course.fetched_at = time.time()
        return course

    def _attachments(self, resource_type: str, ids: list[str]) -> list[Attachment]:
        if not ids:
            return []
        raw = self._list(
            "attached_files", resource_type=resource_type, **{"resource_ids[]": ids}
        )
        out = []
        for a in sorted(raw, key=lambda a: a.get("position") or 0):
            f = a.get("file") or {}
            out.append(
                Attachment(
                    id=a["id"],
                    filename=f.get("filename") or a["id"],
                    size=int(f.get("byte_size") or 0),
                    content_type=f.get("content_type") or "",
                    resource_type=a.get("resource_type") or resource_type,
                    resource_id=a.get("resource_id") or "",
                )
            )
        return out

    def attachment_url(self, attachment: Attachment, course_id: str) -> str:
        d = self._get(f"attached_files/downloads/{attachment.id}", course_id=course_id)
        url = (d.get("meta") or {}).get("url")
        if not url:
            raise ProkoError("Proko did not return a download link for this file.")
        return url


# --------------------------------------------------------------------------- video


VIMEO_REFERER = WEB + "/"
_stream_cache: dict[str, tuple[float, str]] = {}


def vimeo_url(vimeo_id: str) -> str:
    return f"https://player.vimeo.com/video/{vimeo_id}"


class _QuietLogger:
    def debug(self, msg):  # noqa: D401
        pass

    info = warning = debug

    def error(self, msg):
        pass


def resolve_stream(vimeo_id: str) -> str:
    """Return an HLS master playlist URL for a (domain-restricted) Vimeo video."""
    hit = _stream_cache.get(vimeo_id)
    if hit and time.time() - hit[0] < 45 * 60:
        return hit[1]
    import yt_dlp

    opts = {
        "quiet": True,
        "no_warnings": True,
        "logger": _QuietLogger(),
        "skip_download": True,
        "http_headers": {"Referer": VIMEO_REFERER},
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(vimeo_url(vimeo_id), download=False)
    formats = info.get("formats") or []
    manifests = [f["manifest_url"] for f in formats if f.get("manifest_url") and "m3u8" in (f.get("protocol") or "")]
    if manifests:
        url = manifests[0]
    else:  # progressive fallback
        progressive = [f for f in formats if f.get("vcodec") != "none" and f.get("acodec") != "none" and f.get("url")]
        if not progressive:
            raise ProkoError("No playable stream found for this lesson.")
        url = max(progressive, key=lambda f: f.get("height") or 0)["url"]
    _stream_cache[vimeo_id] = (time.time(), url)
    return url


# --------------------------------------------------------------------------- helpers


def _error_text(r: requests.Response) -> str:
    try:
        errs = r.json().get("errors") or []
        if errs:
            return "; ".join(e.get("title") or str(e) for e in errs)
    except ValueError:
        pass
    return f"Request failed ({r.status_code})"


def _chunks(items: list, n: int) -> Iterable[list]:
    for i in range(0, len(items), n):
        yield items[i : i + n]


def format_duration(seconds: float, long: bool = False) -> str:
    s = int(seconds or 0)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if long:
        if h:
            return f"{h}h {m}m"
        return f"{m}m" if m else f"{sec}s"
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def format_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"
