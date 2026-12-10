#!/usr/bin/env python3
import argparse
from base64 import urlsafe_b64decode
import json
import re
import subprocess
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RAW = "https://raw.githubusercontent.com/"
FX = "https://api.fxtwitter.com/status/"
SISTER_PROMPTS_URL = RAW + "freebeatfit/awesome-flux-3-1-prompts/HEAD/data/prompts.json"
DEFAULT_FREEBEAT_FILMS_DIR = Path(
    "/Users/bruce/Bruce Coding/feedback-cli + cro/cro/benchmark/flux-3-1-video-20261210/films"
)
FREEBEAT_PAGE_URL = "https://freebeat.ai/flux-3-1-ai-video-generator"
FREEBEAT_VIDEO_BASE = "https://freebeat.ai/images/model-launch/flux-3-1-video/examples"
FLUX_3_STAND_IN = "Rendered with Flux 3 on Freebeat; FLUX 3.1 Video coming soon"
DEFAULT_FLUX_TERMS = (
    "FLUX 3.1 Video",
    "Flux 3.1 Video",
    "flux-3.1-video",
    '"FLUX 3.1" video',
)
MAX_PREVIEW_BYTES = 60_000
ID_RE = re.compile(r"^[a-z0-9-]{1,64}$")
POST_PATH = re.compile(r"/([A-Za-z0-9_]{1,15})/status/([0-9]+)(?:/.*)?")
EAST_ASIAN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
PROMPT_BLOCK = re.compile(r"===プロンプト開始===\s*(.*?)\s*===プロンプト終了===", re.S)
PROMPT_HEADER = re.compile(
    r"(?im)^[ \t]*(?:\*\*)?(?:[■※]?(?:(?:here(?:'s|’s| is) the |video |full )?prompts?(?:[ \t]+(?:below|here))?|提示[词詞]|(?:投入)?プロンプト(?:公開)?|프롬프트|---+[ \t]*prompt[ \t]*---+)(?:[（(][^）)\n]{1,30}[）)])?)"
    r"[ \t]*(?:\*\*)?(?:[!👇⬇↓️：:—–-]+[ \t]*(?:\*\*)?[ \t]*|$)"
)
LEADING_POINTER = re.compile(r"^[ \t]*[👇⬇↓️\ufe0f]+(?:[ \t]*\n)+")
REFS = re.compile(
    r"(?i)(?:@\s*(?:image|imagine|图|画像|video|audio|img)|[<\[{]+(?:image|img|video|audio|mixed)[ _]*\d"
    r"|\b(?:image|figure|video|audio|clip|photo|reference)[ _]*\d+\b"
    r"|\b(?:reference|uploaded|provided|character sheet|from the image|reference locks?|portrait reference|garment reference)\b|参考(?:图|视频|音频)|图\d|画像\d)"
)
IMAGE_START = re.compile(r"(?i)\b(?:start(?:ing)?|first|opening) frame\b|首帧|ファーストフレーム")
OTHER_REFERENCE = re.compile(r"(?i)@(?:video|audio)|\b(?:reference|uploaded) (?:video|audio)\b|参考(?:视频|音频)")
EDIT_RE = re.compile(
    r"(?i)\b(?:replace the .* in video|turn video \d|convert the .* scene to|edit video \d|extend video \d|continue (?:@?video ?\d)|change the .* in @?video ?\d|in @?video ?\d, change)\b"
    r"|视频编辑|替换原视频|删除<<<video"
)
WEB_LINK = re.compile(r"(?i)(?:https?://\S+|(?<![A-Za-z0-9_])www\.[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
PRODUCT_PROMO = re.compile(
    r"(?i)\b(?:higgsfield|beatapi|apimodels|apiko|pollo\.ai|wavespeed|runwayml|pika\.art|kie\.ai|openart|seaart|freepik|dreamina|topview|picsart|renoise|muapi|varg\.ai|atlascloud|evolink|youmind|goodcase|capcut|craftypeak|peakime)\b"
)
RIVAL_CREATORS = frozenset({
    "higgsfield_ai", "higgsfield", "wavespeed_ai", "kling_ai", "runwayml", "pika_labs",
    "pollo_ai", "dreamina_ai", "capcutapp", "capcutapp_jp", "atlascloud_ai", "evolink_ai",
    "youmind_ai", "openart_ai", "freepik", "kie_ai", "krea_ai", "luma_ai",
    "hailuo_ai", "minimax__ai", "flovaai", "dzine_ai", "lovart_ai", "newtake_kr",
    "socialsight", "byteplusglobal",
})
# Maps source category slugs to this gallery's categories.
CATEGORIES = {
    "music-videos": ("music-video", "music-videos", "music-dance", "dance"),
    "action": ("action", "action-vfx", "scifi", "fantasy-scifi", "gameplay", "blender-previs"),
    "short-films": (
        "short-films", "short-film", "cinematic", "drama", "long-form", "long-take",
        "multi-shot-storytelling", "stories-and-characters", "horror",
    ),
    "animation": ("animation", "anime", "cinematic-animation", "fantasy"),
    "ads-fashion": ("advertising", "ad", "fashion", "product", "product-ads", "product-commercials", "ads-and-commerce"),
    "dialogue-comedy": ("dialogue", "dialogue-lip-sync", "dialogue-comedy", "comedy"),
    "everyday-life": ("everyday", "documentary", "documentary-lifestyle", "vlog", "vlog-lifestyle", "sfx-ambience"),
    "camera-effects": (
        "visual", "reference", "reference-edit-extend", "omni-reference", "camera-and-editing",
        "reference-control", "craft-timelapse", "style-physics-and-audio", "showcase", "comparison",
        "model-comparisons", "simulation",
    ),
    "more": (),
}
CATEGORY_BY_SOURCE = {
    source: category
    for category, keys in CATEGORIES.items()
    for source in ((*keys, category) if category != "more" else ())
}
LANGUAGES = {"zh": "zh-CN", "zh-cn": "zh-CN"}
MODES = {"t2v": "t2v", "i2v": "i2v", "omni-ref": "reference", "reference": "reference", "r2v": "reference", "edit": "edit", "extend": "edit"}
RATIOS = {
    (21, 9): "21:9", (2, 1): "2:1", (16, 9): "16:9", (4, 3): "4:3",
    (1, 1): "1:1", (3, 4): "3:4", (9, 16): "9:16", (9, 21): "9:21",
}

FREEBEAT_FILMS = {
    "product-hero": ("Headphones on a cyan-lit turntable", "ads-fashion"),
    "two-shot-dialogue": ("Driver and passenger talk in a rain-soaked taxi", "dialogue-comedy"),
    "music-performance": ("A singer performs on a rooftop at blue hour", "music-videos"),
    "dance-crew": ("Dance crew performs in sync", "music-videos"),
    "anime-chase": ("Anime chase through a neon night market", "animation"),
}


@dataclass(frozen=True)
class Candidate:
    post_url: str
    creator: str
    title: str
    category: str
    prompt: str = ""
    mode: str = ""
    language: str = ""
    from_post_text: bool = False
    media_hint: str = ""


def compile_flux_matcher(terms=DEFAULT_FLUX_TERMS):
    patterns = []
    for term in terms:
        tokens = [re.escape(part) for part in re.split(r"[\s_-]+", term.strip().replace('"', "")) if part]
        if tokens:
            patterns.append(r"(?<![\w.])" + r"[\s_-]*".join(tokens) + r"(?!\w)")
    return re.compile(r"(?i)(?:" + "|".join(patterns) + r")") if patterns else re.compile(r"(?!)")


def mentions_flux(text, matcher):
    return bool(isinstance(text, str) and matcher.search(text))


def request_bytes(url, limit=10_000_000, retries=3):
    request = Request(url, headers={"User-Agent": "awesome-flux-3-1-video-prompts/1.0"})
    for attempt in range(retries):
        try:
            with urlopen(request, timeout=25) as response:
                return response.read(limit)
        except HTTPError as error:
            if 400 <= error.code < 500 or attempt == retries - 1:
                raise
            time.sleep(0.5 * (attempt + 1))
        except OSError:
            if attempt == retries - 1:
                raise
            time.sleep(0.5 * (attempt + 1))


def read_json(url):
    return json.loads(request_bytes(url))


def read_text(url):
    return request_bytes(url).decode("utf-8", errors="ignore")


def post_address(url):
    parts = urlsplit(url)
    match = POST_PATH.fullmatch(parts.path)
    if parts.scheme == "https" and parts.hostname in {"x.com", "twitter.com", "www.x.com", "www.twitter.com"} and match:
        return match.groups()
    return None


def media_path(url):
    return urlsplit(url).path.rsplit(".", 1)[0]


def full_prompt(text):
    return text.strip() if isinstance(text, str) and len(text.strip()) >= 80 else ""


def prompt_has_web_link(text):
    return bool(isinstance(text, str) and WEB_LINK.search(text))


def prompt_promotes_product(text):
    return bool(isinstance(text, str) and PRODUCT_PROMO.search(text))


def prompt_from_caption(text):
    if not isinstance(text, str):
        return ""
    fenced = PROMPT_BLOCK.search(text)
    if fenced:
        return full_prompt(fenced.group(1))
    marker = PROMPT_HEADER.search(text)
    if not marker:
        return ""
    extracted = re.sub(r"(?:\s+https://t\.co/\S+)+\s*$", "", text[marker.end():]).strip()
    extracted = LEADING_POINTER.sub("", extracted).strip()
    for open_q, close_q in (('"', '"'), ("“", "”")):
        if extracted.startswith(open_q):
            end_q = extracted.rfind(close_q)
            if end_q > 80:
                extracted = extracted[1:end_q].strip()
                break
    return full_prompt(extracted)


def read_x_search(html):
    seen = set()
    for href in re.findall(r'(?i)href="([^"]+)"', html):
        url = unescape(href)
        parts = urlsplit(url)
        if parts.hostname == "www.bing.com" and parts.path == "/ck/a":
            target = parse_qs(parts.query).get("u", [""])[0]
            if target.startswith("a1"):
                encoded = target[2:]
                try:
                    url = urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
                except ValueError:
                    continue
        if (address := post_address(url)) and address[1] not in seen:
            seen.add(address[1])
            yield Candidate(url, "", "", "", from_post_text=True)


def x_search_sources(terms):
    for term in terms:
        phrase = term if '"' in term else f'"{term}"'
        query = urlencode({"q": f"site:x.com {phrase}"})
        yield (f"https://www.bing.com/search?{query}", read_x_search, "html")


def load_excluded_ids(cache_path, sister_url=SISTER_PROMPTS_URL):
    excluded = set(read_local(cache_path, []))
    if sister_url:
        try:
            sister_entries = read_json(sister_url)
            if isinstance(sister_entries, list):
                for item in sister_entries:
                    if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].startswith("x-"):
                        excluded.add(item["id"])
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"Sister exclusion list unavailable ({sister_url}): {error}", flush=True)
    return excluded


def discover(sources):
    candidates = []
    loaded = 0
    for item in sources:
        url, read = item[0], item[1]
        kind = item[2] if len(item) > 2 else "json"
        try:
            payload = read_text(url) if kind == "html" else read_json(url)
            if kind == "json" and not isinstance(payload, (list, dict)):
                raise ValueError("expected a JSON list or object")
            found = list(read(payload))
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"Source skipped {url}: {error}", flush=True)
            continue
        loaded += 1
        candidates.extend(found)
        if kind == "html":
            size = len(found)
        elif isinstance(payload, dict):
            size = len(payload.get("cards") or payload.get("cases") or payload)
        else:
            size = len(payload)
        print(f"Source loaded {url}: {size} rows, {len(found)} candidates", flush=True)
    return loaded, candidates


def group_posts(candidates):
    posts = defaultdict(list)
    invalid = 0
    for candidate in candidates:
        address = post_address(candidate.post_url)
        if not address:
            invalid += 1
            continue
        handle, post_id = address
        if candidate.creator and handle.lower() != "i" and handle.lower() != candidate.creator.lower():
            invalid += 1
            continue
        posts[post_id].append(candidate)
    return posts, invalid


def verify_post(post_id):
    try:
        result = read_json(FX + post_id)
    except HTTPError as error:
        if error.code in {404, 410}:
            return {"status": "missing post"}
        raise
    if result.get("code") in {404, 410}:
        return {"status": "missing post"}
    tweet = result["tweet"]
    if str(tweet["id"]) != post_id:
        raise ValueError(f"FxTwitter returned a different post for {post_id}")
    videos = []
    for video in (tweet.get("media") or {}).get("videos", []):
        thumbnail = urlsplit(video.get("thumbnail_url") or "")
        url = urlsplit(video.get("url") or "")
        if (thumbnail.scheme, thumbnail.hostname, url.scheme, url.hostname) != (
            "https", "pbs.twimg.com", "https", "video.twimg.com",
        ) or video.get("type") != "video":
            continue
        videos.append({
            "thumbnail": video["thumbnail_url"], "url": video["url"],
            "duration": video.get("duration"), "width": video.get("width"), "height": video.get("height"),
        })
    text = tweet.get("text") or ""
    return {
        "status": "found", "creator": tweet["author"]["screen_name"],
        "text": text,
        "videos": videos, "language": tweet.get("lang") or "und",
        "prompt": prompt_from_caption(text),
        "likes": tweet.get("likes") or 0,
    }


def download_preview(thumbnail):
    parts = urlsplit(thumbnail)
    path = media_path(thumbnail)
    for size in ("small", "360x360", "240x240"):
        url = urlunsplit((parts.scheme, parts.netloc, path, urlencode({"format": "jpg", "name": size}), ""))
        try:
            image = request_bytes(url, MAX_PREVIEW_BYTES)
        except HTTPError as error:
            if error.code != 404:
                raise
            continue
        if len(image) < MAX_PREVIEW_BYTES and image.startswith(b"\xff\xd8") and image.endswith(b"\xff\xd9"):
            return image
    return None


def prompt_language(prompt, declared, post_language):
    if declared:
        return LANGUAGES.get(declared.lower(), declared)
    east_asian = EAST_ASIAN.findall(prompt)
    if len(east_asian) >= sum(c.isascii() and c.isalpha() for c in prompt) / 3 and east_asian:
        return "ja" if re.search(r"[\u3040-\u30ff]", prompt) else "zh-CN"
    normalized = LANGUAGES.get(post_language.lower(), post_language)
    return normalized if normalized not in {"zh-CN", "ja", "und", "qme", "zxx"} else "en"


def video_ratio(video):
    width, height = video["width"], video["height"]
    if width and height:
        nearest = min(RATIOS, key=lambda ratio: abs(width / height - ratio[0] / ratio[1]))
        if abs(width / height - nearest[0] / nearest[1]) < 0.07:
            return RATIOS[nearest]
    return None


def prompt_mode(candidates, prompt):
    declared = next((MODES[entry.mode] for entry in candidates if entry.mode in MODES), "")
    if declared == "edit" or EDIT_RE.search(prompt):
        return "edit"
    if IMAGE_START.search(prompt) and not OTHER_REFERENCE.search(prompt):
        return "i2v"
    if declared in {"i2v", "reference"}:
        return declared
    if not REFS.search(prompt):
        return "t2v"
    return "reference"


def prompt_category(candidates):
    mapped = [
        CATEGORY_BY_SOURCE[key]
        for entry in candidates
        if (key := re.sub(r"^[^a-z0-9]+|[^a-z0-9]+$", "", entry.category.lower())) in CATEGORY_BY_SOURCE
    ]
    for preferred in ("music-videos", "ads-fashion", "dialogue-comedy", "animation"):
        if preferred in mapped:
            return preferred
    return mapped[0] if mapped else "more"


def choose_entry(post_id, candidates, verified, titles, added, excluded_ids=frozenset(), flux_matcher=None):
    matcher = flux_matcher or compile_flux_matcher()
    entry_id = f"x-{post_id}"
    if verified["status"] != "found":
        return verified["status"], None
    if entry_id in excluded_ids:
        return "in sister repo", None
    creator = verified["creator"]
    if creator.lower() in RIVAL_CREATORS:
        return "rival platform account", None
    matched = [entry for entry in candidates if not entry.creator or entry.creator.lower() == creator.lower()]
    if not matched:
        return "author mismatch", None
    if not mentions_flux(verified.get("text") or "", matcher):
        return "not FLUX 3.1 Video", None
    videos = verified["videos"]
    if not videos:
        return "no creator video and thumbnail", None
    selected = next((entry for entry in matched if entry.prompt), None)
    verified_prompt = verified.get("prompt") or prompt_from_caption(verified.get("text") or "")
    if all(entry.from_post_text for entry in matched):
        prompt = verified_prompt
    elif verified_prompt and (not selected or len(verified_prompt) >= len(selected.prompt)):
        prompt = verified_prompt
    else:
        prompt = selected.prompt if selected else ""
    if not prompt:
        return "no full prompt", None
    if any(prompt_has_web_link(text) for text in (verified_prompt, *(entry.prompt for entry in matched))):
        return "prompt contains web link", None
    if prompt_promotes_product(prompt):
        return "prompt promotes another product", None
    title = titles.get(post_id) or next(
        (entry.title for entry in matched if entry.title and not EAST_ASIAN.search(entry.title)), ""
    )
    if not title and (header := PROMPT_HEADER.search(verified["text"])):
        headline = next(iter(verified["text"][:header.start()].strip().splitlines()), "")
        if (
            10 <= len(headline) <= 110 and headline.isascii()
            and not mentions_flux(headline, matcher)
            and not prompt_has_web_link(headline) and not prompt_promotes_product(headline)
        ):
            title = headline
    if not title:
        return "no English title", None
    if selected and selected.media_hint:
        video = next((v for v in videos if media_path(v["thumbnail"]) == media_path(selected.media_hint)), None)
        if video is None:
            return "prompt and creator video differ", None
    elif len(videos) == 1:
        video = videos[0]
    else:
        return "ambiguous creator video", None

    return "ready", {
        "id": entry_id, "title": title, "category": prompt_category(matched),
        "mode": prompt_mode(matched, prompt),
        "duration": video["duration"], "aspect_ratio": video_ratio(video),
        "language": prompt_language(prompt, selected.language if selected else "", verified["language"]),
        "prompt": prompt, "creator": creator, "post_url": f"https://x.com/{creator}/status/{post_id}",
        "thumbnail": video["thumbnail"], "video_url": video["url"], "date_added": added,
        "likes": verified["likes"],
    }


def compact_jpeg_bytes(source_path):
    raw = source_path.read_bytes()
    if len(raw) < MAX_PREVIEW_BYTES and raw.startswith(b"\xff\xd8") and raw.endswith(b"\xff\xd9"):
        return raw
    for scale, quality in (("600", "5"), ("540", "7"), ("480", "9")):
        data = subprocess.check_output(
            [
                "ffmpeg", "-v", "error", "-i", str(source_path), "-frames:v", "1",
                "-vf", f"scale='min({scale},iw)':-2", "-q:v", quality, "-f", "mjpeg", "pipe:1",
            ],
            timeout=20,
        )
        if len(data) < MAX_PREVIEW_BYTES and data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"):
            return data
    return None


def ingest_freebeat_films(entries, root=ROOT, films_dir=DEFAULT_FREEBEAT_FILMS_DIR, added=None):
    films_path = Path(films_dir)
    tasks = read_local(films_path / "scripts/tasks.json", {})
    if tasks.get("model") != "flux-3" or tasks.get("modelId") != 160:
        return entries, 0
    web_dir = films_path / "web"
    added = added or datetime.now(timezone.utc).date().isoformat()
    by_id = {entry["id"]: index for index, entry in enumerate(entries)}
    updated = list(entries)
    ingested = 0
    for row in tasks.get("runs", ()):
        film_key = row["id"]
        if film_key not in FREEBEAT_FILMS or row.get("take") != 1 or row.get("status") != 100:
            continue
        title, category = FREEBEAT_FILMS[film_key]
        fb_id = f"fb-{film_key}"
        poster = web_dir / f"{film_key}.jpg"
        video = web_dir / f"{film_key}.mp4"
        if not full_prompt(row.get("prompt")) or not poster.is_file() or not video.is_file() or not video.stat().st_size:
            continue
        if not (preview_bytes := compact_jpeg_bytes(poster)):
            continue
        write_if_changed(root / "previews" / f"{fb_id}.jpg", preview_bytes)
        entry = {
            "id": fb_id,
            "title": title,
            "category": category,
            "mode": "t2v",
            "duration": row["duration"],
            "aspect_ratio": row["aspectRatio"],
            "language": "en",
            "prompt": row["prompt"],
            "creator": "Freebeat",
            "post_url": FREEBEAT_PAGE_URL,
            "thumbnail": f"previews/{fb_id}.jpg",
            "video_url": f"{FREEBEAT_VIDEO_BASE}/{film_key}.mp4",
            "date_added": added,
            "likes": 0,
            "credit_note": FLUX_3_STAND_IN,
        }
        if fb_id in by_id:
            entry["date_added"] = updated[by_id[fb_id]].get("date_added", added)
            updated[by_id[fb_id]] = entry
        else:
            updated.append(entry)
            by_id[fb_id] = len(updated) - 1
            ingested += 1
    return updated, ingested


def read_local(path, empty):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else empty


def write_if_changed(path, content):
    if path.exists() and path.read_bytes() == content:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as staged:
        temp = Path(staged.name)
        try:
            staged.write(content)
            staged.close()
            temp.chmod(0o644)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def sync(root=ROOT, sources=None, flux_terms=DEFAULT_FLUX_TERMS, films_dir=DEFAULT_FREEBEAT_FILMS_DIR, sister_url=SISTER_PROMPTS_URL):
    loaded, candidates = discover(x_search_sources(flux_terms) if sources is None else sources)
    if not loaded:
        print("No source loaded. No files changed.")
        return 1

    data = root / "data"
    existing = read_local(data / "prompts.json", [])
    verification = read_local(data / "verification.json", {})
    titles = read_local(data / "english-titles.json", {})
    excluded_ids = load_excluded_ids(data / "excluded-ids.json", sister_url=sister_url)
    flux_matcher = compile_flux_matcher(flux_terms)
    published = {
        address[1]
        for entry in existing
        if (address := post_address(entry["post_url"])) is not None
    }
    posts, invalid = group_posts(candidates)
    duplicates = len(candidates) - invalid - len(posts)
    results = Counter()
    if invalid:
        results["invalid X URL or creator"] = invalid
    pending = {}
    for post_id, group in sorted(posts.items()):
        if f"x-{post_id}" in excluded_ids:
            results["in sister repo"] += 1
        elif post_id in published:
            results["already published"] += 1
        elif not any(entry.prompt or entry.from_post_text for entry in group):
            results["no full prompt"] += 1
        else:
            pending[post_id] = group

    unchecked = [post_id for post_id in pending if post_id not in verification]
    added = datetime.now(timezone.utc).date().isoformat()
    new_entries = []
    new_previews = {}
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            for post_id, result in zip(unchecked, pool.map(verify_post, unchecked)):
                verification[post_id] = result
            ready = {}
            for post_id, group in pending.items():
                status, entry = choose_entry(
                    post_id, group, verification[post_id], titles, added,
                    excluded_ids=excluded_ids, flux_matcher=flux_matcher,
                )
                if entry:
                    ready[post_id] = entry
                else:
                    results[status] += 1
            thumbs = (entry["thumbnail"] for entry in ready.values())
            for entry, preview in zip(ready.values(), pool.map(download_preview, thumbs)):
                if preview:
                    new_entries.append(entry)
                    new_previews[entry["id"]] = preview
                else:
                    results["no thumbnail under 60 KB"] += 1
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Verification stopped: {error}. No files changed.", flush=True)
        return 1

    entries = existing + new_entries
    entries, fb_ingested = ingest_freebeat_films(entries, root=root, films_dir=films_dir, added=added)
    for entry in entries:
        if entry["id"] in excluded_ids:
            raise ValueError(f"Sister repo prompt id reused: {entry['id']}")
        if not ID_RE.fullmatch(entry["id"]):
            raise ValueError(f"Invalid prompt id: {entry['id']}")
        write_if_changed(data / "prompts" / f"{entry['id']}.txt", entry["prompt"].encode("utf-8"))
    for entry_id, preview in new_previews.items():
        write_if_changed(root / "previews" / f"{entry_id}.jpg", preview)
    if excluded_ids:
        write_if_changed(data / "excluded-ids.json", json_bytes(sorted(excluded_ids)))
    write_if_changed(data / "verification.json", json_bytes(verification))
    write_if_changed(data / "prompts.json", json_bytes(entries))

    print(f"{len(candidates)} candidates; {len(posts)} unique X posts; {duplicates} duplicates")
    print(f"FxTwitter checks: {len(unchecked)} new, {len(pending) - len(unchecked)} cached")
    print(f"X posts verified: {sum(result.get('status') == 'found' for result in verification.values())} found, "
          f"{sum(result.get('status') == 'missing post' for result in verification.values())} missing in cache")
    print(f"Freebeat films ingested: {fb_ingested}")
    print(f"Published: {len(new_entries) + fb_ingested} new, {len(entries)} total, "
          f"{len({entry['creator'].lower() for entry in entries})} creators")
    for reason, count in sorted(results.items()):
        print(f"{reason}: {count}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Sync verified FLUX 3.1 Video prompts.")
    parser.add_argument("--terms", nargs="+", default=list(DEFAULT_FLUX_TERMS), help="Search terms required in verified FLUX 3.1 Video posts.")
    parser.add_argument("--films-dir", default=str(DEFAULT_FREEBEAT_FILMS_DIR), help="Optional directory containing Freebeat films and scripts/tasks.json.")
    args = parser.parse_args()
    return sync(flux_terms=tuple(args.terms), films_dir=Path(args.films_dir))


if __name__ == "__main__":
    raise SystemExit(main())
