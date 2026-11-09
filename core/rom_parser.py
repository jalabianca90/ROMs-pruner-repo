import re
from typing import Dict, List, Optional, Tuple, Set

class RomParser:
    """
    Parses ROM filenames following No-Intro, Redump, GoodTools, and TOSEC conventions.
    Extracts canonical title, regions, revisions, disc numbers, and status tags.
    """

    KNOWN_REGIONS = {
        "USA": ["USA", "US", "U"],
        "Europe": ["Europe", "EUR", "EU", "E"],
        "Japan": ["Japan", "JAP", "JP", "J"],
        "World": ["World", "W"],
        "Asia": ["Asia", "AS"],
        "Australia": ["Australia", "AUS", "AU"],
        "Brazil": ["Brazil", "BR"],
        "Canada": ["Canada", "CA"],
        "China": ["China", "CN"],
        "Korea": ["Korea", "KOR", "KR"],
        "Germany": ["Germany", "GER", "DE"],
        "France": ["France", "FRA", "FR"],
        "Spain": ["Spain", "SPA", "ES"],
        "Italy": ["Italy", "ITA", "IT"],
        "Netherlands": ["Netherlands", "NL"],
        "Sweden": ["Sweden", "SE"],
        "Russia": ["Russia", "RU"],
        "United Kingdom": ["UK"]
    }

    REGION_LOOKUP = {}
    for standard, aliases in KNOWN_REGIONS.items():
        for alias in aliases:
            REGION_LOOKUP[alias.upper()] = standard

    REVISION_PATTERN = re.compile(
        r'\b(?:Rev(?:ision)?\s*([0-9A-Za-z]+)|v(?:er(?:sion)?)?\s*([0-9]+(?:\.[0-9]+)*)|PRG\s*([0-9]+))\b',
        re.IGNORECASE
    )

    DISC_PATTERN = re.compile(
        r'\b(?:Disc|Disk|CD|Side)\s*([0-9A-Za-z]+)\b',
        re.IGNORECASE
    )

    TAG_PATTERNS = {
        "beta": re.compile(r'\b(?:Beta|Beta\s*\d*)\b', re.IGNORECASE),
        "prototype": re.compile(r'\b(?:Proto(?:type)?(?:\s*\d*)?)\b', re.IGNORECASE),
        "demo": re.compile(r'\b(?:Demo|Sample|Kiosk|Teaser|Promo(?:tion)?)\b', re.IGNORECASE),
        "unlicensed": re.compile(r'\b(?:Unl(?:icensed)?)\b', re.IGNORECASE),
        "hack": re.compile(r'(\[h\d*\]|\(Hack\))', re.IGNORECASE),
        "translation": re.compile(r'(\[t\d*\]|\(Trans(?:lation)?\))', re.IGNORECASE),
        "bad_dump": re.compile(r'(\[b\d*\]|\(Bad\s*Dump\))', re.IGNORECASE),
        "verified": re.compile(r'\[\!\]')
    }

    @classmethod
    def parse_filename(cls, filename: str) -> Dict[str, any]:
        """
        Parses a ROM filename into structured metadata.
        """
        # Remove extension
        stem = filename
        if '.' in filename:
            stem = filename[:filename.rfind('.')]

        raw_tags = re.findall(r'\((.*?)\)|\[(.*?)\]', stem)
        tags_flat = [t[0] or t[1] for t in raw_tags]

        # Extract regions
        detected_regions: List[str] = []
        for tag in tags_flat:
            parts = [p.strip() for p in re.split(r'[,/]', tag)]
            for part in parts:
                norm_part = part.upper()
                if norm_part in cls.REGION_LOOKUP:
                    standard_reg = cls.REGION_LOOKUP[norm_part]
                    if standard_reg not in detected_regions:
                        detected_regions.append(standard_reg)

        # Extract revision
        revision = None
        rev_match = cls.REVISION_PATTERN.search(stem)
        if rev_match:
            revision = next((g for g in rev_match.groups() if g is not None), None)

        # Extract disc
        disc = None
        disc_match = cls.DISC_PATTERN.search(stem)
        if disc_match:
            disc = disc_match.group(0).strip()

        # Categorize tags
        detected_tags: List[str] = []
        for tag_name, pattern in cls.TAG_PATTERNS.items():
            if pattern.search(stem):
                detected_tags.append(tag_name)

        # Extract canonical title by stripping bracketed/parenthesized tags
        clean_title = re.sub(r'\(.*?\)|\[.*?\]', '', stem)
        clean_title = re.sub(r'\s+', ' ', clean_title).strip(' -_')

        # Normalize trailing/mid-title articles: "Legend of Zelda, The" -> "The Legend of Zelda"
        clean_title = re.sub(r'\b([^,-]+?),\s*(The|A|An)\b', r'\2 \1', clean_title, flags=re.IGNORECASE)
        clean_title = re.sub(r'\s+', ' ', clean_title).strip()

        # Create standardized slug for deduplication matching
        title_slug = re.sub(r'[^a-zA-Z0-9]', '', clean_title).lower()

        return {
            'canonical_title': clean_title,
            'title_slug': title_slug,
            'regions': detected_regions,
            'revision': revision,
            'disc': disc,
            'tags': detected_tags
        }
