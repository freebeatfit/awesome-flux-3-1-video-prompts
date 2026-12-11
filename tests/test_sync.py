import contextlib
import io
import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import build_readme, sync

PROMPT = "Create a 10-second wide shot of a singer walking into a pool of blue stage light as the first chorus begins."
THUMBNAIL = "https://pbs.twimg.com/ext_tw_video_thumb/42/img/preview.jpg"
JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
FREEBEAT_STAND_IN_NOTE = "Rendered with Flux 3 on Freebeat; FLUX 3.1 Video coming soon"


def candidate(post_id="42", title="Singer in Blue Light"):
    return sync.Candidate(f"https://x.com/Singer/status/{post_id}", "Singer", title, "music-video", PROMPT)


def source_rows(rows):
    return rows


def verified(creator="Singer", text="Made with FLUX 3.1 Video\n\nPrompt 👇\n" + PROMPT, prompt=PROMPT):
    return {
        "status": "found", "creator": creator, "language": "en", "text": text, "prompt": prompt, "likes": 19,
        "videos": [{"thumbnail": THUMBNAIL, "url": "https://video.twimg.com/clip.mp4",
                    "width": 1280, "height": 720, "duration": 10}],
    }


class SyncTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))

    def run_sync(self, *sources, sister_url=None):
        return sync.sync(
            self.root,
            [(url, source_rows) for url in sources],
            sister_url=sister_url,
        )

    def entries(self):
        return json.loads((self.root / "data/prompts.json").read_bytes())

    @patch.object(sync, "download_preview", return_value=b"preview")
    @patch.object(sync, "verify_post", return_value=verified())
    @patch.object(sync, "read_json")
    def test_dedupes_post_ids_and_skips_failed_source(self, read, verify, download):
        read.side_effect = [OSError("unavailable"), [candidate(), candidate(title="Alternate title")]]
        self.assertEqual(self.run_sync("unavailable-url", "working-url"), 0)
        verify.assert_called_once_with("42")
        download.assert_called_once_with(THUMBNAIL)
        self.assertEqual([entry["id"] for entry in self.entries()], ["x-42"])
        self.assertEqual((self.root / "data/prompts/x-42.txt").read_text(), PROMPT)
        self.assertIn("Source skipped unavailable-url", self.output.getvalue())

    @patch.object(sync, "download_preview", return_value=b"preview")
    @patch.object(sync, "verify_post", return_value=verified())
    @patch.object(sync, "read_json")
    def test_published_ids_and_curated_entries_survive_refresh(self, read, verify, download):
        read.return_value = [candidate()]
        self.assertEqual(self.run_sync("working-url"), 0)
        path = self.root / "data/prompts.json"
        curated = self.entries() + [{
            "id": "fal-test-clip", "title": "Official Test Clip", "category": "short-films",
            "mode": "t2v", "duration": 10.0, "aspect_ratio": "16:9", "language": "en",
            "prompt": PROMPT, "creator": "fal", "post_url": "https://fal.ai/models/blackforestlabs/flux-3.1/text-to-video",
            "thumbnail": "previews/fal-test-clip.jpg", "video_url": "https://example.com/clip.mp4",
            "date_added": "2026-12-10", "likes": 0,
        }]
        path.write_text(json.dumps(curated, indent=2) + "\n")
        original = path.read_bytes(), path.stat().st_mtime_ns
        read.return_value = [candidate(title="Renamed upstream")]
        self.assertEqual(self.run_sync("working-url"), 0)
        read.return_value = []
        self.assertEqual(self.run_sync("working-url"), 0)
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), original)
        self.assertTrue((self.root / "data/prompts/fal-test-clip.txt").exists())
        verify.assert_called_once_with("42")
        download.assert_called_once_with(THUMBNAIL)

    @patch.object(sync, "read_json", side_effect=OSError("unavailable"))
    def test_all_sources_failing_keeps_files_untouched(self, read):
        path = self.root / "data/prompts.json"
        path.parent.mkdir()
        path.write_text("[]\n")
        original = path.read_bytes(), path.stat().st_mtime_ns
        self.assertEqual(self.run_sync("unavailable-url"), 1)
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), original)
        self.assertFalse((path.parent / "verification.json").exists())

    @patch.object(sync, "download_preview")
    @patch.object(sync, "verify_post", return_value=verified("SomebodyElse"))
    @patch.object(sync, "read_json", return_value=[candidate()])
    def test_wrong_author_is_not_published_and_is_cached(self, read, verify, download):
        self.assertEqual(self.run_sync("working-url"), 0)
        self.assertEqual(self.run_sync("working-url"), 0)
        self.assertEqual(self.entries(), [])
        verify.assert_called_once_with("42")
        download.assert_not_called()
        self.assertIn("author mismatch: 1", self.output.getvalue())

    @patch.object(sync, "download_preview")
    @patch.object(sync, "verify_post", return_value=verified(text="Made with FLUX 3 Video"))
    @patch.object(sync, "read_json", return_value=[candidate()])
    def test_non_flux_video_post_is_rejected(self, read, verify, download):
        self.assertEqual(self.run_sync("working-url"), 0)
        self.assertEqual(self.entries(), [])
        download.assert_not_called()
        self.assertIn("not FLUX 3.1 Video: 1", self.output.getvalue())

    @patch.object(sync, "download_preview")
    @patch.object(sync, "verify_post", return_value=verified())
    @patch.object(sync, "read_json")
    def test_sister_repo_ids_are_excluded(self, read, verify, download):
        read.side_effect = [[candidate(post_id="42")], [{"id": "x-42"}]]
        self.assertEqual(self.run_sync("working-url", sister_url="sister-url"), 0)
        self.assertEqual(self.entries(), [])
        verify.assert_not_called()
        download.assert_not_called()
        self.assertIn("in sister repo: 1", self.output.getvalue())

    def test_flux_term_matcher_covers_variants_and_rejects_other_models(self):
        matcher = sync.compile_flux_matcher()
        for good in (
            "Made with FLUX 3.1 Video 720p",
            "Testing FLUX3.1Video on 720p",
            "Generated on Flux 3.1 Video today",
            "model: flux-3.1-video",
            "Made a FLUX-3.1_video clip",
        ):
            self.assertTrue(sync.mentions_flux(good, matcher), good)
        for bad in (
            "Made with FLUX 3 Video at 1080p",
            "FLUX 3.1 Image test clip",
            "FLUX 3.10 Video comparison",
        ):
            self.assertFalse(sync.mentions_flux(bad, matcher), bad)

    def test_rival_creator_and_promo_prompt_are_rejected(self):
        rival = sync.Candidate("https://x.com/runwayml/status/99", "runwayml", "Launch clip", "action", PROMPT)
        self.assertEqual(
            sync.choose_entry("99", [rival], verified(creator="runwayml"), {}, "2026-12-10"),
            ("rival platform account", None),
        )
        no_caption_prompt = verified(text="Made with FLUX 3.1 Video", prompt="")
        www_candidate = sync.Candidate(
            "https://x.com/Singer/status/43", "Singer", "Singer in Blue Light", "music-video",
            PROMPT + " Visit www.example.com for more.",
        )
        self.assertEqual(
            sync.choose_entry("43", [www_candidate], no_caption_prompt, {}, "2026-12-10"),
            ("prompt contains web link", None),
        )
        promo_candidate = sync.Candidate(
            "https://x.com/Singer/status/44", "Singer", "Singer in Blue Light", "music-video",
            "Connect Higgsfield MCP and generate a 10-second music video with dramatic concert lighting and crowd cheers.",
        )
        self.assertEqual(
            sync.choose_entry("44", [promo_candidate], no_caption_prompt, {}, "2026-12-10"),
            ("prompt promotes another product", None),
        )
        clean_candidate = sync.Candidate(
            "https://x.com/Singer/status/45", "Singer", "Singer in Blue Light", "music-video",
            PROMPT + " Rendered in Three.js using stage.png.",
        )
        status, entry = sync.choose_entry("45", [clean_candidate], no_caption_prompt, {}, "2026-12-10")
        self.assertEqual(status, "ready")
        self.assertEqual(entry["id"], "x-45")

    def test_caption_prompt_extraction_supports_standard_and_fenced_formats(self):
        marketing = "Generate up to 30 seconds at 720p with native sound. Here is my first creation."
        self.assertEqual(sync.prompt_from_caption(marketing), "")
        self.assertEqual(sync.prompt_from_caption("Prompt 👇\n\n" + PROMPT + "\nhttps://t.co/clip"), PROMPT)
        quoted = f'Here is the prompt:\n"{PROMPT}"\n\nPretty wild right?'
        self.assertEqual(sync.prompt_from_caption(quoted), PROMPT)
        fenced = f"Intro text\n===プロンプト開始===\n{PROMPT}\n===プロンプト終了===\nOutro"
        self.assertEqual(sync.prompt_from_caption(fenced), PROMPT)
        compact = f"Video: FLUX 3.1 Video 720p\nPrompt:{PROMPT}"
        self.assertEqual(sync.prompt_from_caption(compact), PROMPT)

    def test_edit_and_reference_modes_are_detected(self):
        edit_prompt = "In @Video1, change the jacket and its pouch to the mustard yellow colourway shown in @Image1 while leaving the camera path untouched."
        self.assertEqual(sync.prompt_mode([], edit_prompt), "edit")
        extend_prompt = "Continue @Video1 from its final moment as the balloon climbs higher above the rock chimneys into early morning sunlight."
        self.assertEqual(sync.prompt_mode([], extend_prompt), "edit")
        ref_prompt = "A 10-second animated short starring the boy from @Image1 walking through a grey clay city and painting it in colour."
        self.assertEqual(sync.prompt_mode([], ref_prompt), "reference")
        self.assertEqual(sync.prompt_mode([], PROMPT), "t2v")

    def test_freebeat_film_ingestion_runs_when_present_and_skips_when_absent(self):
        entries, count = sync.ingest_freebeat_films([], root=self.root)
        self.assertEqual((entries, count), ([], 0))

        manifest = {
            "fb-two-shot-dialogue": {
                "title": "Driver and passenger talk in a rain-soaked taxi",
                "category": "dialogue-comedy",
                "duration": 8,
                "aspect_ratio": "16:9",
                "prompt": PROMPT,
                "preview_source": "films/two-shot-dialogue.jpg",
                "video_url": "https://example.com/two-shot-dialogue.mp4",
                "credit_note": FREEBEAT_STAND_IN_NOTE,
            },
        }
        sync.write_if_changed(self.root / "data/freebeat-films.json", sync.json_bytes(manifest))
        pending, count = sync.ingest_freebeat_films([], root=self.root)
        self.assertEqual((pending, count), ([], 0))
        sync.write_if_changed(self.root / "films/two-shot-dialogue.jpg", JPEG_BYTES)
        entries, count = sync.ingest_freebeat_films([], root=self.root, added="2026-12-10")
        self.assertEqual(count, 1)
        self.assertEqual(entries[0]["id"], "fb-two-shot-dialogue")
        self.assertEqual(entries[0]["category"], "dialogue-comedy")
        self.assertEqual(entries[0]["duration"], 8)
        self.assertEqual(entries[0]["aspect_ratio"], "16:9")
        self.assertEqual((self.root / "previews/fb-two-shot-dialogue.jpg").read_bytes(), JPEG_BYTES)

    @patch.object(sync, "compact_jpeg_bytes", return_value=JPEG_BYTES)
    @patch.object(sync, "read_json", return_value=[])
    def test_freebeat_current_film_and_stand_in_keep_their_own_urls_and_credits(self, read, preview):
        manifest = sync.read_local(sync.ROOT / "data/freebeat-films.json", {})
        product = manifest["fb-product-hero"]
        dialogue = manifest["fb-two-shot-dialogue"]
        product["preview_source"] = "films/product-hero.mp4"
        sync.write_if_changed(self.root / product["preview_source"], b"video")
        sync.write_if_changed(self.root / dialogue["preview_source"], JPEG_BYTES)
        sync.write_if_changed(self.root / "data/freebeat-films.json", sync.json_bytes({
            "fb-product-hero": product,
            "fb-two-shot-dialogue": dialogue,
        }))

        self.assertEqual(self.run_sync("working-url"), 0)

        current, stand_in = self.entries()
        self.assertEqual(current["credit_note"], "Rendered with FLUX 3.1 Video on Freebeat")
        self.assertEqual(
            current["video_url"],
            "https://static.freebeat.ai/model-launch/flux-3-1-video/examples/product-hero-1796985562869.mp4",
        )
        self.assertEqual(stand_in["credit_note"], FREEBEAT_STAND_IN_NOTE)
        self.assertEqual(
            stand_in["video_url"],
            "https://freebeat.ai/images/model-launch/flux-3-1-video/examples/two-shot-dialogue.mp4",
        )
        preview.assert_any_call(self.root / "films/product-hero.mp4")

    def test_every_readme_links_to_freebeat_video_and_sister_repo(self):
        _, entry = sync.choose_entry("42", [candidate()], verified(), {}, "2026-12-10")
        entry["credit_note"] = FREEBEAT_STAND_IN_NOTE
        for path, readme in build_readme.render_all([entry]).items():
            if not path.name.startswith("README"):
                continue
            with self.subTest(path=path):
                self.assertEqual(readme.count(sync.FREEBEAT_PAGE_URL), 2)
                self.assertIn(entry["video_url"], readme)
                self.assertIn(FREEBEAT_STAND_IN_NOTE, readme)
                self.assertIn("https://github.com/freebeatfit/awesome-flux-3-1-prompts", readme)

    def test_long_readmes_link_to_full_prompt(self):
        _, entry = sync.choose_entry("42", [candidate()], verified(), {}, "2026-12-10")
        entry["prompt"] = PROMPT * 7000
        pages = build_readme.render_all([entry])
        self.assertIn("(prompts/music-videos.md#x-42)", pages[Path("README.md")])
        self.assertIn(entry["prompt"], pages[Path("prompts/music-videos.md")])
        for path, readme in pages.items():
            if path.name.startswith("README"):
                self.assertLess(len(readme.encode()), build_readme.README_LIMIT)

    def test_categories_come_only_from_source_mapping_or_more(self):
        unmapped = sync.Candidate(
            "https://x.com/Singer/status/42", "Singer", "Music video action battle", "brand-new-source-cat",
            "Create a music video dance performance with comedy dialogue and anime action chase scenes.",
        )
        self.assertEqual(sync.prompt_category([unmapped]), "more")
        commercial = sync.Candidate(
            "https://x.com/Singer/status/43", "Singer", "Music video", "product-commercials",
            "Create a music video dance performance with neon lights and crowd applause.",
        )
        self.assertEqual(sync.prompt_category([commercial]), "ads-fashion")
        _, entry = sync.choose_entry("42", [unmapped], verified(), {}, "2026-12-10")
        self.assertEqual(entry["category"], "more")
        pages = build_readme.render_all([entry])
        self.assertIn("- [More](#more) (1)", pages[Path("README.md")])
        self.assertIn("## More\n", pages[Path("README.md")])
        self.assertIn("- [更多](#more) (1)", pages[Path("README.zh-CN.md")])

    def test_chinese_language_normalizes_to_zh_cn(self):
        zh_prompt = "制作一支15秒电影质感短片，镜头缓慢推进，雨夜霓虹反射在积水路面上，人物回眸微笑。"
        self.assertEqual(sync.prompt_language(zh_prompt, "", "zh"), "zh-CN")
        self.assertEqual(sync.prompt_language(PROMPT, "zh", "zh"), "zh-CN")
        self.assertEqual(sync.prompt_language(PROMPT, "zh-CN", "zh"), "zh-CN")
        self.assertEqual(sync.prompt_language(PROMPT, "", "zh"), "en")

    def test_video_settings_table_renders_five_rows_in_all_languages(self):
        _, entry = sync.choose_entry("42", [candidate()], verified(), {}, "2026-12-10")
        pages = build_readme.render_all([entry])
        en = pages[Path("README.md")]
        for expected in (
            "| **Length** | 5–20 seconds in whole seconds, or auto |",
            "| **Output** | MP4 at 24 fps with synchronized sound |",
            "| **Resolution** | 720p · 1080p · 1440p · 4K |",
            "| **Aspect ratio** | 21:9 · 2:1 · 16:9 · 4:3 · 1:1 · 3:4 · 9:16 · 9:21 · auto |",
            "| **Mode** | `quality` (default) or `fast` |",
        ):
            self.assertIn(expected, en)
        for lang, labels in build_readme.LABELS.items():
            page = pages[build_readme.readme_path(lang)]
            self.assertEqual(len(labels.rows), 5)
            for setting, value in labels.rows:
                self.assertIn(f"| **{setting}** | {value} |", page)

    def test_platform_credits_and_sources_render_as_plain_text_while_x_creators_keep_links(self):
        _, x_entry = sync.choose_entry("42", [candidate()], verified(), {}, "2026-12-10")
        platform_entry = {
            "id": "fal-test-clip", "title": "Official Test Clip", "category": "short-films",
            "mode": "t2v", "duration": 8, "aspect_ratio": "16:9", "language": "en",
            "prompt": PROMPT, "creator": "fal", "post_url": "https://fal.ai/models/blackforestlabs/flux-3.1/text-to-video",
            "thumbnail": "previews/fal-test-clip.jpg", "video_url": "https://example.com/clip.mp4",
            "date_added": "2026-12-10", "likes": 0,
        }
        pages = build_readme.render_all([x_entry, platform_entry])
        readme = pages[Path("README.md")]
        category_page = pages[Path("prompts/short-films.md")]
        self.assertIn("[@Singer](https://x.com/Singer/status/42) ·", readme)
        for page in (readme, category_page):
            self.assertIn("\nfal · [Watch video]", page)
            self.assertIn("**[Try on Freebeat →]", page)
            self.assertNotIn("fal.ai", page)

    def test_search_results_extract_unique_x_posts(self):
        html = (
            '<a href="https://www.bing.com/ck/a?u=a1aHR0cHM6Ly94LmNvbS9TaW5nZXIvc3RhdHVzLzQy">'
            '<a href="https://x.com/Singer/status/42?s=20">'
            '<a href="https://twitter.com/other/status/43">'
            '<a href="https://example.com/Other/status/44">'
        )
        self.assertEqual(
            [c.post_url for c in sync.read_x_search(html)],
            ["https://x.com/Singer/status/42", "https://twitter.com/other/status/43"],
        )


if __name__ == "__main__":
    unittest.main()
