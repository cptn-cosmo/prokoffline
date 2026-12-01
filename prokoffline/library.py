"""On-disk offline library.

Layout:
    <root>/<Course Title>/course.json         metadata (lessons, sections, files)
    <root>/<Course Title>/cover.jpg
    <root>/<Course Title>/<NN> - <Lesson>.mp4
    <root>/<Course Title>/Files/<NN> - <Lesson>/<attachment>
    <root>/<Course Title>/Files/Course/<attachment>
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .api import Attachment, Course, Lesson

_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def safe_name(name: str, limit: int = 90) -> str:
    name = _BAD.sub(" ", name).strip().strip(".")
    name = re.sub(r"\s+", " ", name)
    return (name[:limit].rstrip() or "untitled")


class Library:
    def __init__(self, root: Path):
        self.root = Path(root)

    def set_root(self, root: Path) -> None:
        self.root = Path(root)

    # ---- paths

    def course_dir(self, course: Course) -> Path:
        return self.root / safe_name(course.title)

    def video_path(self, course: Course, lesson: Lesson) -> Path:
        return self.course_dir(course) / f"{lesson.number:02d} - {safe_name(lesson.title)}.mp4"

    def attachment_path(self, course: Course, lesson: Lesson | None, att: Attachment) -> Path:
        folder = f"{lesson.number:02d} - {safe_name(lesson.title)}" if lesson else "Course"
        return self.course_dir(course) / "Files" / folder / safe_name(att.filename, 150)

    def cover_path(self, course: Course) -> Path:
        return self.course_dir(course) / "cover.jpg"

    # ---- state

    def has_video(self, course: Course, lesson: Lesson) -> bool:
        return self.video_path(course, lesson).is_file()

    def has_attachment(self, course: Course, lesson: Lesson | None, att: Attachment) -> bool:
        return self.attachment_path(course, lesson, att).is_file()

    def downloaded_count(self, course: Course) -> int:
        return sum(1 for l in course.lessons if l.vimeo_id and self.has_video(course, l))

    def video_lessons(self, course: Course) -> list[Lesson]:
        return [l for l in course.lessons if l.vimeo_id]

    # ---- manifests

    def save_course(self, course: Course) -> None:
        d = self.course_dir(course)
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / ".course.json.tmp"
        tmp.write_text(json.dumps(course.to_dict(), indent=1), encoding="utf-8")
        os.replace(tmp, d / "course.json")

    def load_courses(self) -> list[Course]:
        out: list[Course] = []
        if not self.root.is_dir():
            return out
        for manifest in sorted(self.root.glob("*/course.json")):
            try:
                out.append(Course.from_dict(json.loads(manifest.read_text(encoding="utf-8"))))
            except (ValueError, TypeError, KeyError, OSError):
                continue
        return out

    def load_course(self, course: Course) -> Course | None:
        p = self.course_dir(course) / "course.json"
        if not p.is_file():
            return None
        try:
            return Course.from_dict(json.loads(p.read_text(encoding="utf-8")))
        except (ValueError, TypeError, KeyError, OSError):
            return None

    def has_any_offline(self, course: Course) -> bool:
        d = self.course_dir(course)
        return d.is_dir() and any(d.glob("*.mp4"))
