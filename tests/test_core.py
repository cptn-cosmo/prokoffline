"""Offline unit tests (no network, no display needed)."""

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from prokoffline.api import Attachment, Course, Lesson, format_duration, format_size, image_url  # noqa: E402
from prokoffline.library import Library, safe_name  # noqa: E402


def sample_course() -> Course:
    att = Attachment("a1", "notes.pdf", 1234, "application/pdf", "lesson", "l1")
    lessons = [
        Lesson("l1", "intro", "Intro: Getting/Started?", 1, "Chapter 1", vimeo_id="111",
               duration=65, playable=True, attachments=[att]),
        Lesson("l2", "reading", "Reading", 2, "Chapter 1"),
    ]
    return Course("c1", "course", "My Course", lessons=lessons,
                  attachments=[Attachment("a2", "brush.abr", 9, "", "course_part", "p1")])


class FormatTests(unittest.TestCase):
    def test_duration(self):
        self.assertEqual(format_duration(65), "1:05")
        self.assertEqual(format_duration(3725), "1:02:05")
        self.assertEqual(format_duration(3725, long=True), "1h 2m")
        self.assertEqual(format_duration(0, long=True), "0s")

    def test_size(self):
        self.assertEqual(format_size(500), "500 B")
        self.assertEqual(format_size(1536 * 1024), "1.5 MB")

    def test_image_url(self):
        self.assertIsNone(image_url("course/cover_image", None, "800x450x1"))
        self.assertTrue(image_url("course/cover_image", "sig", "800x450x1").endswith("/800x450x1/sig"))


class ModelTests(unittest.TestCase):
    def test_roundtrip(self):
        c = sample_course()
        back = Course.from_dict(c.to_dict())
        self.assertEqual(back, c)
        self.assertIsInstance(back.lessons[0].attachments[0], Attachment)


class LibraryTests(unittest.TestCase):
    def test_paths_and_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            lib = Library(Path(d))
            c = sample_course()
            v = lib.video_path(c, c.lessons[0])
            self.assertEqual(v.name, "01 - Intro Getting Started.mp4")
            self.assertFalse(lib.has_video(c, c.lessons[0]))
            v.parent.mkdir(parents=True)
            v.write_bytes(b"x")
            self.assertEqual(lib.downloaded_count(c), 1)
            self.assertEqual(len(lib.video_lessons(c)), 1)
            a = lib.attachment_path(c, None, c.attachments[0])
            self.assertEqual(a.parent.name, "Course")
            lib.save_course(c)
            loaded = lib.load_courses()
            self.assertEqual([x.id for x in loaded], ["c1"])

    def test_safe_name(self):
        self.assertEqual(safe_name('a/b:c*?"d'), "a b c d")
        self.assertEqual(safe_name("..."), "untitled")


class ImportTests(unittest.TestCase):
    def test_ui_modules_import(self):
        import prokoffline.ui.main_window  # noqa: F401


if __name__ == "__main__":
    unittest.main()
