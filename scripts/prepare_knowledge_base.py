#!/usr/bin/env python3
"""Build a small renamed knowledge base for the RAG project."""

from __future__ import annotations

import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE_BASE = ROOT / "knowledge_base"
TERMS_MAP = ROOT / "terms_map.json"
SOURCE_MANIFEST = ROOT / "knowledge_base_sources.json"

PAGES = [
    "Zeus",
    "Hera",
    "Poseidon",
    "Athena",
    "Apollo",
    "Artemis",
    "Ares",
    "Aphrodite",
    "Hermes",
    "Demeter",
    "Dionysus",
    "Hades",
    "Hephaestus",
    "Persephone",
    "Heracles",
    "Achilles",
    "Odysseus",
    "Jason",
    "Argonauts",
    "Minotaur",
    "Theseus",
    "Medusa",
    "Pegasus",
    "Cyclopes",
    "Titans",
    "Cronus",
    "Rhea (mythology)",
    "Prometheus",
    "Pandora",
    "Trojan War",
    "Iliad",
    "Odyssey",
    "Mount Olympus",
]

TERM_REPLACEMENTS = {
    "Zeus": "Aurelion",
    "Hera": "Serapha",
    "Poseidon": "Marethon",
    "Athena": "Veylora",
    "Apollo": "Solvaris",
    "Artemis": "Nyxara",
    "Ares": "Dravok",
    "Aphrodite": "Elyndra",
    "Hermes": "Rhyven",
    "Demeter": "Thalessa",
    "Dionysus": "Varion",
    "Hades": "Morvane",
    "Hephaestus": "Kardun",
    "Persephone": "Liora",
    "Heracles": "Brennor",
    "Hercules": "Brennor",
    "Achilles": "Kaelor",
    "Achilleus": "Kaelor",
    "Odysseus": "Orinth",
    "Ulysses": "Orinth",
    "Jason": "Jareth",
    "Argonauts": "Starforged",
    "Argonaut": "Starforged voyager",
    "Argo": "Starwake",
    "Argus": "Arveth",
    "Minotaur": "Gloomhorn",
    "Theseus": "Theron",
    "Medusa": "Veyssra",
    "Pegasus": "Skyreaver",
    "Cyclopes": "One-Eyed Forgers",
    "Cyclops": "One-Eyed Forger",
    "Titans": "Eldertides",
    "Titan": "Eldertide",
    "Cronus": "Kronivar",
    "Rhea": "Raelith",
    "Prometheus": "Emberon",
    "Pandora": "Pavara",
    "Trojan War": "Siege of Vaeloria",
    "Troy": "Vaeloria",
    "Iliad": "The Iron Lay",
    "Odyssey": "The Sea-Road Chronicle",
    "Mount Olympus": "Highspire",
    "Olympus": "Highspire",
    "Olympians": "Highspireans",
    "Olympian": "Highspirean",
    "Homer": "Maeron",
    "Hesiod": "Hesivar",
    "Theogony": "Origin Canticle",
    "Penelope": "Renelith",
    "Telemachus": "Teleron",
    "Thetis": "Nerysa",
    "Peleus": "Pelorian",
    "Phthia": "Velanth",
    "Patroclus": "Patren",
    "Chiron": "Kairon",
    "Myrmidons": "Ashguard",
    "Achaeans": "Asterians",
    "Ithaca": "Ithoron",
    "Colchis": "Caldros",
    "Golden Fleece": "Sunthread",
    "Nereid": "Tideborn",
    "Minyans": "Mirelings",
    "Latin": "Valtian",
    "Greeks": "Elyrians",
    "Greek": "Elyrian",
    "Greece": "Elyria",
    "Paris": "Parion",
    "Helen": "Helara",
    "Menelaus": "Menelion",
    "Sparta": "Sparion",
    "Virgil": "Virelon",
    "Ovid": "Ovaren",
    "Roman": "Rovian",
    "Aegean Sea": "Azure Divide",
    "Thessaly": "Thessara",
    "Macedonia": "Makedor",
    "Larissa": "Lariven",
    "Pieria": "Pieroth",
    "Thessaloniki": "Thessalon",
    "Europe": "Eurane",
}


def slugify(title: str) -> str:
    slug = title.lower()
    slug = re.sub(r"\s*\([^)]*\)", "", slug)
    slug = re.sub(r"[^a-z0-9]+", "_", slug).strip("_")
    return slug


def fetch_summary(title: str) -> dict:
    encoded_title = urllib.parse.quote(title.replace(" ", "_"), safe="")
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{encoded_title}"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "architecture-rag-course-project/1.0",
        },
    )
    context = ssl.create_default_context()
    fallback_context = ssl._create_unverified_context()
    last_error: Exception | None = None
    for attempt in range(5):
        try:
            try:
                response = urllib.request.urlopen(request, timeout=20, context=context)
            except urllib.error.URLError as error:
                if "CERTIFICATE_VERIFY_FAILED" not in str(error):
                    raise
                response = urllib.request.urlopen(request, timeout=20, context=fallback_context)

            with response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code != 429:
                raise
            retry_after = int(error.headers.get("Retry-After", "0") or "0")
            time.sleep(max(retry_after, 2 + attempt * 2))
        except urllib.error.URLError as error:
            last_error = error
            time.sleep(2 + attempt * 2)

    raise RuntimeError(f"Failed to fetch {title!r}") from last_error


def clean_text(text: str) -> str:
    text = text.replace("\u2013", "-").replace("\u2014", "-")
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"\s+", " ", text).strip()
    return text


def replace_terms(text: str) -> str:
    result = text
    placeholders: dict[str, str] = {}
    for index, (source, target) in enumerate(
        sorted(TERM_REPLACEMENTS.items(), key=lambda item: len(item[0]), reverse=True)
    ):
        placeholder = f"__TERM_{index:03d}__"
        placeholders[placeholder] = target
        result = re.sub(rf"\b{re.escape(source)}\b", placeholder, result)

    for placeholder, target in placeholders.items():
        result = result.replace(placeholder, target)

    result = re.sub(r"\bThe The\b", "The", result)
    result = re.sub(r"\bthe The\b", "the", result)
    result = re.sub(r"\b([A-Z][A-Za-z-]+) or \1\b", r"\1", result)
    result = re.sub(r", also known by the [^,]+ variant ([A-Z][A-Za-z-]+),", r",", result)

    return result


def make_document(page: dict, source_title: str) -> str:
    original_title = page.get("title") or source_title
    renamed_title = replace_terms(clean_text(original_title))
    extract = clean_text(page.get("extract") or "")
    renamed_extract = replace_terms(extract)
    source_url = page.get("content_urls", {}).get("desktop", {}).get("page", "")

    return "\n".join(
        [
            f"# {renamed_title}",
            "",
            "Domain: renamed Elyrian mythology knowledge base",
            "",
            renamed_extract,
            "",
        ]
    )


def main() -> None:
    KNOWLEDGE_BASE.mkdir(exist_ok=True)
    for old_document in KNOWLEDGE_BASE.glob("*.md"):
        old_document.unlink()

    manifest = []
    for index, title in enumerate(PAGES, start=1):
        page = fetch_summary(title)
        document = make_document(page, title)
        renamed_title = replace_terms(clean_text(page.get("title") or title))
        file_name = f"{index:02d}_{slugify(renamed_title)}.md"
        output_path = KNOWLEDGE_BASE / file_name
        output_path.write_text(document, encoding="utf-8")
        manifest.append(
            {
                "file": f"knowledge_base/{file_name}",
                "source_title": page.get("title") or title,
                "source_url": page.get("content_urls", {}).get("desktop", {}).get("page", ""),
            }
        )
        time.sleep(0.7)

    TERMS_MAP.write_text(
        json.dumps(TERM_REPLACEMENTS, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    SOURCE_MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Created {len(manifest)} documents in {KNOWLEDGE_BASE}")
    print(f"Wrote {TERMS_MAP}")
    print(f"Wrote {SOURCE_MANIFEST}")


if __name__ == "__main__":
    main()
