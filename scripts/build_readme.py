#!/usr/bin/env python3
import argparse
import re
from collections import Counter
from dataclasses import dataclass
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

try:
    from .sync import CATEGORIES, FREEBEAT_PAGE_URL, ROOT, read_local, write_if_changed
except ImportError:
    from sync import CATEGORIES, FREEBEAT_PAGE_URL, ROOT, read_local, write_if_changed

PAGE_URL = FREEBEAT_PAGE_URL
REPO = "https://github.com/freebeatfit/awesome-flux-3-1-video-prompts"
SISTER_FLUX = "https://github.com/freebeatfit/awesome-flux-3-1-prompts"
BFL_DOCS = "https://docs.bfl.ml/flux_3_1/flux31_video_overview.md"
RATIOS = "21:9 · 2:1 · 16:9 · 4:3 · 1:1 · 3:4 · 9:16 · 9:21 · auto"
RESOLUTIONS = "720p · 1080p · 1440p · 4K"
README_LIMIT = 512_000
X_HOSTS = frozenset({"x.com", "twitter.com", "www.x.com", "www.twitter.com"})



@dataclass(frozen=True)
class Labels:
    language: str
    counts: str
    intro: str
    sister: str
    settings: str
    columns: tuple
    rows: tuple
    contents: str
    categories: tuple
    prompt: str
    full_prompt: str
    try_it: str
    watch: str
    source: str
    skill: str
    skill_text: str
    add: str
    issue: str
    pull_request: str
    star: str
    credits: str
    credit_text: str


LABELS = {
    "en": Labels(
        "English",
        "{prompts} prompts from {creators} creators",
        "FLUX 3.1 Video by Black Forest Labs turns images, clips and music into a film with synchronized "
        "sound. Start with text alone, a single opening image, or 1–8 images, clips and audio tracks in "
        "any combination. Use either an opening image or references. Number each reference type "
        "separately in the prompt, like `image 1`, `video 1` and `audio 1`. The model uses the first 20 "
        "seconds of each video or audio reference.",
        f"Sister gallery · [FLUX 3.1 Image]({SISTER_FLUX})",
        "Video settings",
        ("Setting", "Supported values"),
        (
            ("Length", "5–20 seconds in whole seconds, or auto"),
            ("Output", "MP4 at 24 fps with synchronized sound"),
            ("Resolution", f"{RESOLUTIONS} (upscaled above 720p)"),
            ("Aspect ratio", f"{RATIOS}"),
            ("Mode", "`quality` (default) or `fast`"),
        ),
        "Contents",
        ("Music Videos & Performance", "Action & Adventure", "Short Films", "Animation & Fantasy",
         "Ads & Fashion", "Dialogue & Comedy", "Everyday Life", "Camera Moves & Effects", "More"),
        "Prompt", "Read the full prompt", "Try on Freebeat", "Watch video", "Source",
        "Install as a skill", "Use these prompts in Claude Code or Codex.",
        "Add a prompt", "Submit an issue", "Open a pull request",
        "Star this repo to find it again.",
        "Credits", "Prompts and previews are credited on each entry.",
    ),
    "pt": Labels(
        "Português",
        "{prompts} prompts de {creators} criadores",
        "O FLUX 3.1 Video da Black Forest Labs transforma imagens, clipes e música em um filme com som "
        "sincronizado. Comece só com texto, uma imagem inicial ou qualquer combinação de 1 a 8 imagens, "
        "clipes e faixas de áudio. Use uma imagem inicial ou referências. Numere cada tipo de referência "
        "separadamente no prompt, como `image 1`, `video 1` e `audio 1`. O modelo usa os primeiros 20 "
        "segundos de cada referência de vídeo ou áudio.",
        f"Galeria irmã · [FLUX 3.1 Image]({SISTER_FLUX})",
        "Configurações de vídeo",
        ("Configuração", "Valores aceitos"),
        (
            ("Duração", "5 a 20 segundos inteiros, ou auto"),
            ("Saída", "MP4 a 24 fps com som sincronizado"),
            ("Resolução", f"{RESOLUTIONS} (ampliada acima de 720p)"),
            ("Proporção", f"{RATIOS}"),
            ("Modo", "`quality` (padrão) ou `fast`"),
        ),
        "Índice",
        ("Videoclipes e performances", "Ação e aventura", "Curtas-metragens", "Animação e fantasia",
         "Publicidade e moda", "Diálogo e comédia", "Cotidiano", "Movimentos de câmera e efeitos", "Mais"),
        "Prompt", "Leia o prompt completo", "Experimente no Freebeat", "Assista ao vídeo", "Fonte",
        "Instale como skill", "Use estes prompts no Claude Code ou no Codex.",
        "Adicione um prompt", "Abra uma issue", "Abra um pull request",
        "Dê uma estrela ao repositório para encontrá-lo de novo.",
        "Créditos", "Os créditos dos prompts e das prévias aparecem em cada item.",
    ),
    "es": Labels(
        "Español",
        "{prompts} prompts de {creators} creadores",
        "FLUX 3.1 Video de Black Forest Labs convierte imágenes, clips y música en una película con "
        "sonido sincronizado. Empieza solo con texto, con una imagen inicial o con cualquier combinación "
        "de 1 a 8 imágenes, clips y pistas de audio. Elige entre una imagen inicial y las referencias. "
        "Numera cada tipo de referencia por separado en el prompt, como `image 1`, `video 1` y `audio 1`. "
        "El modelo usa los primeros 20 segundos de cada referencia de vídeo o audio.",
        f"Galería hermana · [FLUX 3.1 Image]({SISTER_FLUX})",
        "Ajustes de vídeo",
        ("Ajuste", "Valores admitidos"),
        (
            ("Duración", "De 5 a 20 segundos enteros, o auto"),
            ("Salida", "MP4 a 24 fps con sonido sincronizado"),
            ("Resolución", f"{RESOLUTIONS} (reescalado por encima de 720p)"),
            ("Relación de aspecto", f"{RATIOS}"),
            ("Modo", "`quality` (predeterminado) o `fast`"),
        ),
        "Índice",
        ("Videoclips y actuaciones", "Acción y aventura", "Cortometrajes", "Animación y fantasía",
         "Publicidad y moda", "Diálogo y comedia", "Vida cotidiana", "Movimientos de cámara y efectos", "Más"),
        "Prompt", "Lee el prompt completo", "Pruébalo en Freebeat", "Ver el vídeo", "Fuente",
        "Instala la skill", "Usa estos prompts en Claude Code o Codex.",
        "Añade un prompt", "Abre una issue", "Abre un pull request",
        "Dale una estrella al repositorio para volver a encontrarlo.",
        "Créditos", "Cada entrada indica el origen del prompt y la vista previa.",
    ),
    "ja": Labels(
        "日本語",
        "{creators} 人のクリエイターによる {prompts} 件のプロンプト",
        "Black Forest Labs の FLUX 3.1 Video は、画像・映像・音楽から音声が同期した動画を生成します。入力はテキストのみ、先頭画像 1 "
        "枚、または画像・映像・音声を組み合わせた 1〜8 個の参照素材です。先頭画像と参照素材はいずれか一方を選びます。プロンプトでは種類ごとに `image 1`、`video 1`、`audio "
        "1` のように番号を振ります。動画・音声の参照はそれぞれ先頭 20 秒が使われます。",
        f"姉妹ギャラリー · [FLUX 3.1 Image]({SISTER_FLUX})",
        "動画設定",
        ("設定", "対応する値"),
        (
            ("長さ", "5〜20 秒の整数、または auto"),
            ("出力", "同期音声付き MP4、24 fps"),
            ("解像度", f"{RESOLUTIONS}（720p を超える場合はアップスケール）"),
            ("アスペクト比", f"{RATIOS}"),
            ("モード", "`quality`（既定）または `fast`"),
        ),
        "目次",
        ("ミュージックビデオ・パフォーマンス", "アクション・冒険", "短編映画", "アニメ・ファンタジー",
         "広告・ファッション", "会話・コメディ", "日常", "カメラワーク・エフェクト", "その他"),
        "プロンプト", "プロンプト全文を見る", "Freebeat で試す", "動画を見る", "出典",
        "スキルとしてインストール", "Claude Code や Codex でプロンプトを活用できます。",
        "プロンプトを追加", "Issue を作成", "プルリクエストを作成",
        "また見つけられるように、このリポジトリにスターを付けてください。",
        "クレジット", "プロンプトとプレビューの出典は各項目に記載しています。",
    ),
    "ko": Labels(
        "한국어",
        "크리에이터 {creators}명의 프롬프트 {prompts}개",
        "Black Forest Labs의 FLUX 3.1 Video는 이미지, 영상, 음악을 소리가 동기화된 영상으로 만듭니다. 텍스트만 입력하거나 시작 이미지 한 장, 또는 "
        "이미지·영상·오디오를 섞어 참조 자료 1~8개를 사용할 수 있습니다. 시작 이미지와 참조 자료 중 하나를 선택하세요. 프롬프트에서 `image 1`, `video 1`, "
        "`audio 1`처럼 종류별로 번호를 붙입니다. 영상과 오디오 참조 자료는 각각 처음 20초만 사용합니다.",
        f"관련 갤러리 · [FLUX 3.1 Image]({SISTER_FLUX})",
        "영상 설정",
        ("설정", "지원 값"),
        (
            ("길이", "정수 초 단위로 5~20초 또는 auto"),
            ("출력", "동기화된 사운드를 포함한 24 fps MP4"),
            ("해상도", f"{RESOLUTIONS} (720p 초과 시 업스케일)"),
            ("화면 비율", f"{RATIOS}"),
            ("모드", "`quality`(기본값) 또는 `fast`"),
        ),
        "목차",
        ("뮤직비디오와 공연", "액션과 모험", "단편 영화", "애니메이션과 판타지",
         "광고와 패션", "대화와 코미디", "일상", "카메라 움직임과 효과", "기타"),
        "프롬프트", "전체 프롬프트 보기", "Freebeat에서 사용해 보기", "영상 보기", "출처",
        "스킬 설치", "Claude Code나 Codex에서 이 프롬프트를 사용하세요.",
        "프롬프트 추가", "이슈 등록", "풀 리퀘스트 열기",
        "다시 찾을 수 있도록 저장소에 별을 남겨 주세요.",
        "크레딧", "각 항목에 프롬프트와 미리보기의 출처를 표시합니다.",
    ),
    "de": Labels(
        "Deutsch",
        "{prompts} Prompts von {creators} Kreativen",
        "FLUX 3.1 Video von Black Forest Labs macht aus Bildern, Clips und Musik einen Film mit "
        "synchronisiertem Ton. Starte mit reinem Text, einem Startbild oder 1 bis 8 frei kombinierten "
        "Bild-, Video- und Audioreferenzen. Wähle entweder ein Startbild oder Referenzen. Nummeriere jede "
        "Referenzart im Prompt separat, etwa `image 1`, `video 1` und `audio 1`. Von jeder Video- und "
        "Audioreferenz verwendet das Modell die ersten 20 Sekunden.",
        f"Verwandte Galerie · [FLUX 3.1 Image]({SISTER_FLUX})",
        "Videoeinstellungen",
        ("Einstellung", "Unterstützte Werte"),
        (
            ("Dauer", "5 bis 20 ganze Sekunden oder auto"),
            ("Ausgabe", "MP4 mit 24 fps und synchronisiertem Ton"),
            ("Auflösung", f"{RESOLUTIONS} (über 720p hochskaliert)"),
            ("Seitenverhältnis", f"{RATIOS}"),
            ("Modus", "`quality` (Standard) oder `fast`"),
        ),
        "Inhalt",
        ("Musikvideos und Auftritte", "Action und Abenteuer", "Kurzfilme", "Animation und Fantasy",
         "Werbung und Mode", "Dialog und Komödie", "Alltag", "Kamerafahrten und Effekte", "Mehr"),
        "Prompt", "Ganzen Prompt lesen", "In Freebeat ausprobieren", "Video ansehen", "Quelle",
        "Als Skill installieren", "Nutze diese Prompts in Claude Code oder Codex.",
        "Prompt hinzufügen", "Issue erstellen", "Pull Request öffnen",
        "Gib dem Repository einen Stern, damit du es wiederfindest.",
        "Danksagung", "Die Quellen für Prompts und Vorschaubilder stehen bei jedem Eintrag.",
    ),
    "fr": Labels(
        "Français",
        "{prompts} prompts de {creators} créateurs",
        "FLUX 3.1 Video de Black Forest Labs transforme images, clips et musique en un film au son "
        "synchronisé. Partez d’un texte seul, d’une image de départ ou de 1 à 8 références mêlant images, "
        "vidéos et pistes audio. Choisissez entre l’image de départ et les références. Numérotez chaque "
        "type de référence séparément dans le prompt, comme `image 1`, `video 1` et `audio 1`. Le modèle "
        "utilise les 20 premières secondes de chaque référence audio ou vidéo.",
        f"Galerie associée · [FLUX 3.1 Image]({SISTER_FLUX})",
        "Paramètres vidéo",
        ("Paramètre", "Valeurs prises en charge"),
        (
            ("Durée", "De 5 à 20 secondes entières, ou auto"),
            ("Sortie", "MP4 à 24 fps avec son synchronisé"),
            ("Résolution", f"{RESOLUTIONS} (mise à l’échelle au-delà de 720p)"),
            ("Format", f"{RATIOS}"),
            ("Mode", "`quality` (par défaut) ou `fast`"),
        ),
        "Sommaire",
        ("Clips musicaux et performances", "Action et aventure", "Courts métrages", "Animation et fantastique",
         "Publicité et mode", "Dialogue et comédie", "Vie quotidienne", "Mouvements de caméra et effets", "Autres"),
        "Prompt", "Lire le prompt complet", "Essayer sur Freebeat", "Voir la vidéo", "Source",
        "Installer comme skill", "Utilisez ces prompts dans Claude Code ou Codex.",
        "Ajouter un prompt", "Ouvrir une issue", "Ouvrir une pull request",
        "Ajoutez une étoile au dépôt pour le retrouver.",
        "Crédits", "Chaque entrée indique la provenance du prompt et de l’aperçu.",
    ),
    "zh-CN": Labels(
        "简体中文",
        "收录 {creators} 位创作者的 {prompts} 条提示词",
        "Black Forest Labs 的 FLUX 3.1 Video 可以把图片、视频片段和音乐做成一支带同步声音的影片。输入可以是纯文字、一张首帧图，或 1–8 "
        "份任意搭配的图片、视频和音频参考。首帧图与参考素材二选一。提示词里每种素材分别从 1 编号，例如 `image 1`、`video 1` 和 `audio 1`。视频和音频参考各取前 20 "
        "秒。",
        f"姐妹画廊 · [FLUX 3.1 Image]({SISTER_FLUX})",
        "视频设置",
        ("设置", "支持的选项"),
        (
            ("时长", "5–20 秒，按整秒指定，也可选择 auto"),
            ("输出", "带同步声音的 24 fps MP4"),
            ("分辨率", f"{RESOLUTIONS}（高于 720p 的档位通过放大获得）"),
            ("画面比例", f"{RATIOS}"),
            ("模式", "`quality`（默认）或 `fast`"),
        ),
        "目录",
        ("音乐视频与表演", "动作与冒险", "剧情短片", "动画与奇幻",
         "广告与时尚", "对白与喜剧", "日常生活", "运镜与特效", "更多"),
        "提示词", "阅读完整提示词", "在 Freebeat 试做", "观看视频", "来源",
        "安装为技能", "在 Claude Code 或 Codex 中使用这些提示词。",
        "提交提示词", "提交 Issue", "发起 Pull Request",
        "给仓库点个 Star，下次直接找到。",
        "鸣谢", "每条提示词和预览都注明了出处。",
    ),
}


def readme_path(language):
    return Path("README.md" if language == "en" else f"README.{language}.md")


def code_block(prompt):
    longest = max((len(run) for run in re.findall(r"`+", prompt)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{prompt}\n{fence}"


def image_link(entry, width, prefix="", href=None):
    url = escape(href or entry["video_url"], quote=True)
    title = escape(entry["title"], quote=True)
    path = f"{prefix}previews/{entry['id']}.jpg"
    return f'<a href="{url}"><img src="{path}" width="{width}" alt="{title}" title="{title}"></a>'


def hero(grouped):
    music, *other_groups = grouped.values()
    picks = music[:3]
    picks.extend(group[0] for group in other_groups if group)
    picked = {entry["id"] for entry in picks}
    extras = sorted(
        (entry for group in grouped.values() for entry in group if entry["id"] not in picked),
        key=rank,
    )
    return (picks + extras)[:9]


def rank(entry):
    return -entry.get("likes", 0), entry["id"]


def format_credit(entry):
    creator = entry["creator"]
    post_url = entry.get("post_url") or ""
    parts = urlsplit(post_url)
    if parts.scheme == "https" and (parts.hostname or "").lower() in X_HOSTS:
        return f"[@{creator}]({post_url})"
    return creator


def render_entry(entry, labels, compact, prefix=""):
    entry_id = entry["id"]
    text = entry["prompt"]
    links = [format_credit(entry)]
    if entry["creator"] == "Black Forest Labs":
        links.append(f"[{labels.source}]({entry['post_url']})")
    links.extend((f"[{labels.watch}]({entry['video_url']})", f"**[{labels.try_it} →]({PAGE_URL})**"))
    credit_note = [f"*{entry['credit_note']}*", ""] if entry.get("credit_note") else []
    lines = [
        f'<a id="{entry_id}"></a>',
        f"### {escape(entry['title'])}",
        "",
        image_link(entry, 260, prefix),
        "",
        " · ".join(links),
        "",
        *credit_note,
        "<details>",
        f"<summary>{labels.prompt}</summary>",
        "",
        code_block("\n".join(text.splitlines()[:3])[:250] + "…" if compact else text),
        "",
    ]
    if entry.get("inputs"):
        numbers = Counter()
        assets = []
        for asset in entry["inputs"]:
            kind = asset["type"]
            numbers[kind] += 1
            assets.append(f"[{kind} {numbers[kind]}]({asset['url']})")
        lines += [" · ".join(assets), ""]
    if compact:
        lines += [f"[{labels.full_prompt}](prompts/{entry['category']}.md#{entry_id})", ""]
    lines += ["</details>", ""]
    return "\n".join(lines)


def render_readme(language, grouped, compact):
    labels = LABELS[language]
    entries = [entry for group in grouped.values() for entry in group]
    names = dict(zip(CATEGORIES, labels.categories, strict=True))
    language_row = " | ".join(
        f"**{other.language}**" if code == language else f"[{other.language}]({readme_path(code)})"
        for code, other in LABELS.items()
    )
    counts = labels.counts.format(prompts=len(entries), creators=len({e["creator"].lower() for e in entries}))
    lines = [
        language_row, "", "# Awesome FLUX 3.1 Video Prompts", "",
        labels.intro, "",
        f"**[{labels.try_it} →]({PAGE_URL})** · [FLUX 3.1 Video]({BFL_DOCS})", "",
        labels.sister, "",
        f"## {labels.settings}", "",
        f"| {labels.columns[0]} | {labels.columns[1]} |",
        "| --- | --- |",
    ]
    lines.extend(f"| **{setting}** | {value} |" for setting, value in labels.rows)
    lines.append("")
    images = hero(grouped)
    for start in range(0, len(images), 3):
        cells = " ".join(image_link(entry, 240, href=f"#{entry['id']}") for entry in images[start:start + 3])
        lines.append(f'<p align="center">{cells}</p>')
    lines += ["", f"**{counts}**", "", f"## {labels.contents}", ""]
    lines.extend(f"- [{names[key]}](#{key}) ({len(group)})" for key, group in grouped.items() if group)
    lines += [f"- [{labels.skill}](#install-as-a-skill)", f"- [{labels.add}](#add-a-prompt)", ""]
    for key, group in grouped.items():
        if group:
            lines += [f'<a id="{key}"></a>', f"## {names[key]}", ""]
            lines.extend(render_entry(entry, labels, compact) for entry in group)
    lines += [
        '<a id="install-as-a-skill"></a>', f"## {labels.skill}", "",
        f"{labels.skill_text} [SKILL.md](SKILL.md)", "",
        '<a id="add-a-prompt"></a>', f"## {labels.add}", "",
        f"[{labels.issue}]({REPO}/issues/new?template=add-a-prompt.yml) · "
        f"[{labels.pull_request}]({REPO}/compare)", "",
        f"★ **{labels.star}**", "", f"## {labels.credits}", "",
        labels.credit_text, "", "[MIT](LICENSE)", "",
    ]
    return "\n".join(lines)


def render_category_pages(grouped):
    pages = {}
    for category, title in zip(CATEGORIES, LABELS["en"].categories, strict=True):
        if grouped[category]:
            body = "\n".join(render_entry(entry, LABELS["en"], False, "../") for entry in grouped[category])
            pages[Path("prompts") / f"{category}.md"] = f"# {title}\n\n[Back to the gallery](../README.md#{category})\n\n{body}"
    return pages


def render_all(entries):
    grouped = {category: [] for category in CATEGORIES}
    for entry in sorted(entries, key=rank):
        grouped[entry["category"]].append(entry)
    pages = {readme_path(lang): render_readme(lang, grouped, compact=False) for lang in LABELS}
    if any(len(page.encode("utf-8")) >= README_LIMIT for page in pages.values()):
        pages = {readme_path(lang): render_readme(lang, grouped, compact=True) for lang in LABELS}
        if any(len(page.encode("utf-8")) >= README_LIMIT for page in pages.values()):
            raise ValueError("README exceeds the 512 KB limit even with prompt excerpts")
    pages.update(render_category_pages(grouped))
    return pages


def main():
    parser = argparse.ArgumentParser(description="Generate the localized FLUX 3.1 Video galleries.")
    parser.add_argument("--check", action="store_true", help="Fail if generated Markdown is stale.")
    args = parser.parse_args()
    entries = read_local(ROOT / "data/prompts.json", None)
    if entries is None:
        parser.error("data/prompts.json is missing; run scripts/sync.py first")
    stale = []
    for name, page in render_all(entries).items():
        path = ROOT / name
        expected = page.encode("utf-8")
        if args.check:
            if not path.exists() or path.read_bytes() != expected:
                stale.append(str(name))
        else:
            write_if_changed(path, expected)
    if stale:
        print("Stale files: " + ", ".join(stale))
        return 1
    print("README and category pages are current." if args.check else "Generated README and category pages.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
