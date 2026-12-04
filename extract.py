"""Local, evidence-oriented extraction from the opening pages of a paper."""
import io
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

bundled_pypdf = Path(__file__).with_name("pypdf.zip")
if bundled_pypdf.is_file():
    sys.path.insert(0, str(bundled_pypdf))
from pypdf import PdfReader

logging.getLogger("pypdf").setLevel(logging.ERROR)
ABS = r"^\s*(?:a\s*b\s*s\s*t\s*r\s*a\s*c\s*t\b|摘\s*要)\s*[.:：—–-]?\s*"
KEY = r"^\s*(?:key\s*words?\b|index\s+terms\b|关\s*键\s*词)\s*[.:：—–-]?\s*"
INTRO = r"^\s*(?:(?:1|I)[.、]?\s*)?(?:I\s*ntroduction\b|引言|绪论)"
NUMBERED_SECTION = r"^[ \t]*(?:\d+(?:\.\d+)*[.、][ \t]*|[IVXLCDM]+\.[ \t]+)[A-Z\u3400-\u9fff]"
REFERENCES = r"^[ \t]*(?:(?:\d+|[IVXLCDM]+)[.、][ \t]*)?(?:references|bibliography|参考文献)[ \t]*$"
FLAGS = re.I | re.M
MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
DATE = rf"(?:\d{{1,2}}\s+{MONTH}\s+\d{{4}}|{MONTH}\s+\d{{1,2}},?\s+\d{{4}}|\d{{4}}[-年./]\d{{1,2}}(?:[-月./]\d{{1,2}}日?)?)"
CONFERENCE_NAME = r"\b(?:conference|symposium|workshop|congress)\b|研讨会|学术会议|国际会议"
CONFERENCE_HEADER = r"^(?:Proceedings of\b|(?:19|20)\d{2}\s+|IEEE\s+|ACM\s+)"


def clean(s):
    return " ".join(s.split()).strip()


def group(pattern, s, flags=FLAGS):
    m = re.search(pattern, s, flags)
    return clean(m[1]) if m else ""


def section(text, start, end):
    m = re.search(start, text, FLAGS)
    if not m:
        return ""
    return re.split(end, text[m.end():], maxsplit=1, flags=FLAGS)[0].strip()


def normalized(page):
    page = unicodedata.normalize("NFKC", page).replace("\u00ad", "")
    # Keep meaningful acronym hyphens, join ordinary words split by typesetting.
    page = re.sub(r"([a-z])-\s*\n\s*(?=[a-z])", r"\1", page)
    return re.sub(r"(?<=\w)-[ \t]*\n\s*(?=\w)", "-", page)


def iso_date(s):
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"):
        try:
            return datetime.strptime(s.replace(",", ""), fmt).date().isoformat()
        except ValueError:
            pass
    return s


def conference_venue(first, subject):
    head = re.split(ABS, first, maxsplit=1, flags=FLAGS)[0]
    explicit = group(r"^\s*(?:published in|conference name|会议名称)\s*[:：]\s*([^\n]+)", head)
    if explicit and re.search(CONFERENCE_NAME, explicit, re.I):
        return explicit
    candidates = [subject.partition(";")[0], *head.strip().splitlines()[:3]]
    for line in map(clean, candidates):
        if re.search(CONFERENCE_HEADER, line, re.I) and re.search(CONFERENCE_NAME, line, re.I):
            return line
    return ""


def paper_title(first, meta, fallback, venue):
    title = clean(str(meta.get("/Title") or ""))
    if title and title.casefold() not in {"untitled", "unknown", "document", "无标题"}:
        return title
    head = re.split(ABS, first, maxsplit=1, flags=FLAGS)[0]
    lines = [clean(line) for line in head.splitlines() if line.strip()]
    lines = [line for line in lines if not venue or venue.casefold() not in line.casefold()]
    if not lines:
        return fallback
    uppercase = []
    for line in lines[:4]:
        if not line.isupper() or not line[0].isalpha() or re.match(r"^(?:IEEE JOURNAL|CONTENTS LISTS)\b", line):
            break
        uppercase.append(line)
    if len(" ".join(uppercase).split()) >= 4:
        return " ".join(uppercase)
    if len(lines) >= 2 and re.search(r"\b(for|of|in|and|with|based on)$", lines[0], re.I):
        return " ".join(lines[:2])
    return fallback


def publication(first, meta):
    subject = str(meta.get("/Subject", ""))
    journal = group(r"^(.+?)(?:;\s*(?:\d{4}|;)|,\s*\d+\s*\(\d{4}\))", subject)
    if not journal:
        journal = group(r"^([^\n]+)\n\s*journal homepage", first)
    if not journal:
        journal = group(r"(?:accepted for publication in|期刊名称\s*[:：])\s*([^\n.]+)", first)
    conference = conference_venue(first, subject)
    issue = group(r"^[^;]+;(\d{4});", subject) or group(r",\s*\d+\s*\((\d{4})\)", subject)
    dates = []
    online = group(rf"^[ \t]*(?:available online|published online)\s*[:：]?\s*({DATE})", first)
    if online:
        dates.append("在线发表 " + iso_date(online))
    published = group(rf"(?:\bdate of publication|^[ \t]*published[ \t]*[:：]|出版日期|发表日期)\s*[:：]?\s*({DATE})", first)
    if not published:
        # Plain "published on" can occur at a wrap in article text; use it in the masthead only.
        head = re.split(ABS, first, maxsplit=1, flags=FLAGS)[0]
        published = group(rf"^[ \t]*published(?:[ \t]+on)?\s*({DATE})", head)
    if published:
        dates.append("发表 " + iso_date(published))
    if conference:
        year = issue or group(r"\b((?:19|20)\d{2})\b", conference)
        if year:
            dates.append("会议年份 " + year)
    elif issue:
        dates.append("卷期年份 " + issue)
    preprint = group(rf"arXiv:\s*\d+\.\d+(?:v\d+)?\s*\[[^\]]+\]\s*({DATE})", clean(first))
    if preprint:
        dates.append("预印本版本 " + iso_date(preprint))
    return conference or journal, " / ".join(dates), "conference" if conference else "journal"


CONTRIBUTION = re.compile(r"\b(?:we|this (?:paper|study|work))\s+(?:here\s+)?(?:propos|introduc|present|develop|design|establish)[a-z]*\b|(?:本文|本研究|我们).{0,8}(?:提出|设计|构建)", re.I)
GENERIC_CLAIM = re.compile(r"^\s*(?:(?:the|our|empirical|experimental|preliminary)\s+)*(?:results|findings|comparisons|evaluations|observations|that)\b", re.I)
METHOD_HEADING = r"^[ \t]*(?:\d+(?:\.\d+)*|[IVXLCDM]+)\.[ \t]+(?:proposed method(?:ology)?|methods?|our approach)[ \t]*$"
SENTENCE_BREAK = r"(?<!\bfig\.)(?<!\beq\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<=[.!?])\s+|(?<=。)"


def contribution(text, title):
    prefix = group(r"^([A-Za-z][\w-]{2,35})\s*[:：]", title)
    unnamed = ""
    body = re.sub(METHOD_HEADING, "", text, flags=FLAGS)
    for sentence in re.split(SENTENCE_BREAK, clean(body), flags=re.I):
        marker = CONTRIBUTION.search(sentence)
        if not marker:
            continue
        claim = re.split(r"\b(?:compared (?:to|with)|unlike|against|outperforms?)\b", sentence[marker.end():], flags=re.I)[0]
        if GENERIC_CLAIM.search(claim):
            continue
        name = prefix if prefix and prefix.casefold() in claim.casefold() else ""
        if not name:
            name = group(r"(?:called|named|termed|namely|称为|命名为)\s*[,，:：]?\s*([A-Z][\w-]+)(?=[,， .。]|$)", claim, 0)
        if not name:
            name = group(r"[（(]([A-Z][A-Za-z0-9-]{2,35})[)）]", claim, 0)
        if not name:
            name = group(r"^\s*([A-Z][\w-]*(?:[A-Z][\w-]*|-\w+))\b", claim, 0)
        if name:
            return name, sentence
        if not unnamed:
            unnamed = sentence
    return "", unnamed


def fields(pages, meta, fallback):
    pages = [normalized(p) for p in pages] or [""]
    first = pages[0]
    journal, published, venue_kind = publication(first, meta)
    title = paper_title(first, meta, fallback, journal)
    opening = "\n".join(pages[:2])
    abstract = section(opening, ABS, "|".join((KEY, INTRO, r"^\s*\d+\.\s+[A-Z]")))
    # Some IEEE two-column PDFs interleave the author footnote into the abstract.
    abstract = re.sub(r"\nReceived \d.*?\nDigital Object Identifier\s+10\.\S+\s*\n", "\n", abstract, flags=re.S | re.I)
    abstract = clean(abstract[:12000])
    keywords = str(meta.get("/Keywords") or "").strip()
    if not keywords:
        keywords = section(opening, KEY, "|".join((ABS, INTRO, NUMBERED_SECTION, r"^\s*(?:Received\b|This work\b|收稿日期)")))
        if re.search(r"[,·;，；]", keywords):
            keywords = clean(keywords)
    terms = [re.sub(r"^and\s+", "", k.strip().strip(".。"), flags=re.I) for k in re.split(r"[,;·；，、\n]", keywords) if k.strip()]
    keyword_source = "作者关键词"
    if not terms:
        stop = set("that this with from were which their have such using results proposed paper study based these model abstract into than our".split())
        words = [w for w in re.findall(r"\b[a-z][a-z-]{3,}\b", (title+" "+abstract).lower()) if w not in stop]
        terms = [w for w, _ in Counter(words).most_common(6)]
        keyword_source = "自动关键词"
    model, evidence = contribution(abstract, title)
    evidence_page = next((i for i,p in enumerate(pages,1) if evidence and evidence in clean(p)), None)
    if not model:
        for i, page in enumerate(pages, 1):
            parts = re.split(REFERENCES, page, maxsplit=1, flags=FLAGS)
            candidate, sentence = contribution(parts[0], title)
            if candidate or (sentence and not evidence):
                model, evidence, evidence_page = candidate, sentence, i
            if candidate or len(parts) > 1:
                break
    return dict(title=title, abstract=abstract, keywords=" · ".join(dict.fromkeys(terms)),
                keyword_source=keyword_source, model=model, evidence=evidence, page=evidence_page,
                journal=journal, published=published, venue_kind=venue_kind,
                text_available=any(p.strip() for p in pages))


def extract(data, filename):
    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("PDF 有打开密码，请先导入可直接阅读的副本。")
    opening_pages = reader.pages[:4]
    if not opening_pages:
        raise ValueError("PDF 没有可阅读的页面。")
    pages = [page.extract_text() or "" for page in opening_pages]
    if not any(p.strip() for p in pages) and shutil.which("pdftoppm") and shutil.which("tesseract"):
        pages = scan_text(data) or pages
    return fields(pages, reader.metadata or {}, Path(filename).stem)


def scan_text(data):
    """Use optional offline OCR binaries when a scanned PDF has no text layer."""
    pages = []
    try:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.pdf"
            source.write_bytes(data)
            subprocess.run(["pdftoppm", "-f", "1", "-l", "4", "-scale-to", "2200", "-png",
                            str(source), str(root / "page")], capture_output=True, check=True, timeout=120)
            languages = subprocess.check_output(["tesseract", "--list-langs"], timeout=15).decode().splitlines()
            selected = "+".join(lang for lang in ("eng", "chi_sim") if lang in languages)
            for image in sorted(root.glob("page-*.png")):
                cmd = ["tesseract", str(image), "stdout"]
                if selected:
                    cmd.extend(["-l", selected])
                result = subprocess.run(cmd, capture_output=True, check=True, timeout=120)
                pages.append(result.stdout.decode("utf-8", errors="replace"))
    except (OSError, subprocess.SubprocessError):
        pass
    return pages
