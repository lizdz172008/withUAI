# -*- coding: utf-8 -*-
"""
Offline mirror crawler for https://qkffbubirjkz.mrrobot.co.il/

- BFS-crawls HTML pages on the target host only.
- Downloads every referenced resource (css/js/img/fonts/...), cross-host included,
  so the resulting copy is fully self-contained / local.
- Rewrites links in HTML/CSS to local relative paths (byte-level edits keep markup intact).
- Names pages after their URI:  /about.html -> about.html , /blog/ -> blog/main.html
- Foreign-host assets live under  _ext/<host>/<path...>
"""
import os, re, sys, time, hashlib, posixpath
from collections import Counter
from urllib.parse import urljoin, urlsplit, urlunsplit, unquote, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError

TARGET      = "https://qkffbubirjkz.mrrobot.co.il/"
TARGET_HOST = urlsplit(TARGET).netloc.lower()
OUT         = os.path.dirname(os.path.abspath(__file__))
LOG_PATH    = os.path.join(OUT, "_mirror_log.txt")
DELAY       = 0.06
MAX_FETCH   = 6000
MAX_DEPTH   = 15          # backstop against runaway nesting
MAX_SEG_REP = 3           # backstop: same path segment repeated this many times -> trap

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 SiteMirror/1.0",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "he,en;q=0.8",
    "Accept-Encoding": "identity",
}

SKIP_SCHEMES  = ("mailto:", "tel:", "javascript:", "data:", "blob:", "sms:", "about:", "#")
JUNK_QUERY    = ("replytocom", "add-to-cart", "share=", "like_comment", "unapprove=")
PAGE_TAGS     = {"a", "area", "iframe", "frame"}
RES_TAGS      = {"img", "script", "source", "track", "embed", "video", "audio"}
RES_LINK_REL  = {"stylesheet", "icon", "shortcut icon", "apple-touch-icon", "preload",
                 "mask-icon", "manifest", "apple-touch-startup-image", "modulepreload"}
PAGE_LINK_REL = {"alternate", "canonical", "next", "prev"}

TAG_RE  = re.compile(r"<([a-zA-Z][a-zA-Z0-9]*)\b([^>]*?)/?>", re.S)
ATTR_RE = re.compile(r"""([a-zA-Z_:][\w:.\-]*)\s*=\s*("(?P<dq>[^"]*)"|'(?P<sq>[^']*)')""", re.S)
CSS_URL_RE    = re.compile(r"""url\(\s*(['"]?)([^'")]+)\1\s*\)""", re.I)
CSS_IMPORT_RE = re.compile(r"""@import\s+(['"])([^'"]+)\1""", re.I)

queue        = []
seen_urls    = set()
done_local   = set()
errors       = []
saved_pages  = []
saved_assets = []
_logf        = None


def log(msg):
    if _logf:
        _logf.write(msg + "\n")
        _logf.flush()
    try:
        print(msg)
    except Exception:
        pass


def norm(u):
    s = urlsplit(u)
    return urlunsplit((s.scheme, s.netloc, s.path, s.query, ""))


def is_http(u):
    return u.startswith("http://") or u.startswith("https://")


def sanitize(seg):
    seg = unquote(seg)
    seg = re.sub(r'[<>:"\\|?*\x00-\x1f]', "_", seg)
    seg = seg.strip().rstrip(". ")
    return seg or "_"


def collapse(segs):
    """Drop consecutive duplicate path segments: blog/blog/blog -> blog (kills self-loops)."""
    out = []
    for s in segs:
        if not out or out[-1] != s:
            out.append(s)
    return out


def is_trap(abs_url):
    s = urlsplit(abs_url)
    raw = [p for p in s.path.split("/") if p]
    if len(raw) > MAX_DEPTH:
        return True
    if raw and max(Counter(raw).values()) > MAX_SEG_REP:
        return True
    q = s.query.lower()
    return any(j in q for j in JUNK_QUERY)


def url_to_local(abs_url):
    s = urlsplit(abs_url)
    host, path, query = s.netloc.lower(), (s.path or "/"), s.query
    raw = collapse([p for p in path.split("/") if p])
    if path.endswith("/") or not raw:
        dir_segs, last, has_ext = raw, "", False
    else:
        last, dir_segs = raw[-1], raw[:-1]
        has_ext = "." in unquote(last)
    if has_ext:
        fname = last
    else:
        if last:
            dir_segs = dir_segs + [last]
        if query:
            fname = "index.%s.html" % hashlib.md5(query.encode("utf-8")).hexdigest()[:8]
        else:
            fname = "main.html"
    segs = [sanitize(x) for x in dir_segs + [fname]]
    if host != TARGET_HOST:
        segs = ["_ext", sanitize(host)] + segs
    return "/".join(segs)


def local_href(target_local, page_local):
    page_dir = posixpath.dirname(page_local)
    rel = posixpath.relpath(target_local, page_dir if page_dir else ".")
    return "/".join(quote(p) for p in rel.split("/"))


def enqueue(abs_url, recurse):
    n = norm(abs_url)
    if not is_http(n) or n in seen_urls:
        return
    if is_trap(n):
        return
    seen_urls.add(n)
    queue.append((n, recurse))


def fetch(u):
    req = Request(u, headers=HEADERS)
    with urlopen(req, timeout=40) as r:
        return r.read(), r.headers.get_content_type(), r.geturl()


def write_file(local, data):
    fp = os.path.join(OUT, *local.split("/"))
    d = os.path.dirname(fp)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(fp, "wb") as f:
        f.write(data)


def rewrite_css_text(css, base, owner_local):
    found = []

    def repl_url(m):
        q, u = m.group(1), m.group(2).strip()
        if not u or u.startswith(SKIP_SCHEMES) or u.startswith("#"):
            return m.group(0)
        abs_u = urljoin(base, u)
        if not is_http(abs_u):
            return m.group(0)
        found.append(abs_u)
        return "url(%s%s%s)" % (q, local_href(url_to_local(abs_u), owner_local), q)

    def repl_import(m):
        q, u = m.group(1), m.group(2).strip()
        if not u or u.startswith(SKIP_SCHEMES):
            return m.group(0)
        abs_u = urljoin(base, u)
        if not is_http(abs_u):
            return m.group(0)
        found.append(abs_u)
        return "@import %s%s%s" % (q, local_href(url_to_local(abs_u), owner_local), q)

    out = CSS_IMPORT_RE.sub(repl_import, css)
    out = CSS_URL_RE.sub(repl_url, out)
    return out, found


def rewrite_srcset(ss, base, page_local):
    found, parts = [], []
    for part in ss.split(","):
        part = part.strip()
        if not part:
            continue
        bits = part.split()
        u, rest = bits[0], " ".join(bits[1:])
        if u.startswith(SKIP_SCHEMES) or u.startswith("#"):
            parts.append(part)
            continue
        abs_u = urljoin(base, u)
        if is_http(abs_u):
            found.append(abs_u)
            nu = local_href(url_to_local(abs_u), page_local)
        else:
            nu = u
        parts.append(nu + (" " + rest if rest else ""))
    return ", ".join(parts), found


def process_html(data, base, page_local):
    text = data.decode("utf-8", "replace")
    repls, links = [], []

    def resolve(v):
        v = (v or "").strip()
        if not v or v.startswith(SKIP_SCHEMES) or v.startswith("#"):
            return None
        abs_u = urljoin(base, v)
        if not is_http(abs_u):
            return None
        return abs_u, local_href(url_to_local(abs_u), page_local)

    for m in TAG_RE.finditer(text):
        tag = m.group(1).lower()
        attrs = {}
        for am in ATTR_RE.finditer(m.group(2)):
            val = am.group("dq")
            if val is None:
                val = am.group("sq")
            attrs[am.group(1).lower()] = val
        rel = (attrs.get("rel") or "").lower()

        if attrs.get("style") and "url(" in attrs["style"].lower():
            new_style, found = rewrite_css_text(attrs["style"], base, page_local)
            if new_style != attrs["style"]:
                repls.append((attrs["style"], new_style))
            links += [(u, False) for u in found]

        for sattr in ("srcset", "imagesrcset"):
            if attrs.get(sattr):
                new_ss, found = rewrite_srcset(attrs[sattr], base, page_local)
                if new_ss != attrs[sattr]:
                    repls.append((attrs[sattr], new_ss))
                links += [(u, False) for u in found]

        url_attr = next((a for a in ("href", "src", "poster") if a in attrs), None)
        if url_attr:
            r = resolve(attrs[url_attr])
            if r:
                abs_u, href = r
                host = urlsplit(abs_u).netloc.lower()
                is_page = (tag in PAGE_TAGS) or (tag == "link" and rel in PAGE_LINK_REL)
                is_res  = (tag in RES_TAGS) or (tag == "link" and rel in RES_LINK_REL)
                if is_page and not is_res:
                    if host == TARGET_HOST:
                        links.append((abs_u, True))
                        repls.append((attrs[url_attr], href))
                    # external page links left untouched (not downloaded)
                else:
                    links.append((abs_u, False))
                    repls.append((attrs[url_attr], href))

        if tag == "meta":
            prop = (attrs.get("property") or attrs.get("name") or "").lower()
            if prop in ("og:image", "og:image:url", "og:image:secure_url", "twitter:image") and attrs.get("content"):
                r = resolve(attrs["content"])
                if r:
                    links.append((r[0], False))
                    repls.append((attrs["content"], r[1]))

    new_bytes = data
    uniq, seen = [], set()
    for o, n in repls:
        if o == n or (o, n) in seen:
            continue
        seen.add((o, n))
        uniq.append((o, n))
    uniq.sort(key=lambda x: len(x[0]), reverse=True)
    for o, n in uniq:
        ob, nb = o.encode("utf-8"), n.encode("utf-8")
        for q in (b'"', b"'"):
            new_bytes = new_bytes.replace(q + ob + q, q + nb + q)
    return new_bytes, links


def main():
    global _logf
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    _logf = open(LOG_PATH, "w", encoding="utf-8")

    enqueue(TARGET, True)
    enqueue(urljoin(TARGET, "sitemap.xml"), False)
    enqueue(urljoin(TARGET, "sitemap_index.xml"), False)
    enqueue(urljoin(TARGET, "robots.txt"), False)

    fetched = 0
    while queue and fetched < MAX_FETCH:
        url, recurse = queue.pop(0)
        local = url_to_local(url)
        if local in done_local:
            continue
        fetched += 1
        try:
            data, ctype, final = fetch(url)
        except HTTPError as e:
            errors.append("HTTP %s  %s" % (e.code, url))
            continue
        except Exception as e:
            errors.append("ERR  %s  ::  %r" % (url, e))
            continue
        done_local.add(local)

        try:
            ct = (ctype or "").lower()
            is_html = ct in ("text/html", "application/xhtml+xml") or (ct == "" and local.endswith((".html", ".htm")))
            is_css  = ct == "text/css" or (ct == "" and local.endswith(".css"))
            is_xml  = ("xml" in ct) or local.endswith(".xml")

            if is_html:
                new_bytes, links = process_html(data, final, local)
                write_file(local, new_bytes)
                saved_pages.append(local)
                if recurse:
                    for u, rec in links:
                        enqueue(u, rec)
                log("PAGE  [%d] %s" % (fetched, local))
            elif is_css:
                new_css, found = rewrite_css_text(data.decode("utf-8", "replace"), final, local)
                write_file(local, new_css.encode("utf-8"))
                saved_assets.append(local)
                for u in found:
                    enqueue(u, False)
                log("CSS   [%d] %s" % (fetched, local))
            elif is_xml:
                write_file(local, data)
                saved_assets.append(local)
                for loc in re.findall(rb"<loc>(.*?)</loc>", data, re.I | re.S):
                    enqueue(loc.decode("utf-8", "replace").strip(), True)
                log("XML   [%d] %s" % (fetched, local))
            else:
                write_file(local, data)
                saved_assets.append(local)
                if local.endswith("robots.txt"):
                    for sm in re.findall(r"(?im)^\s*Sitemap:\s*(\S+)", data.decode("utf-8", "replace")):
                        enqueue(sm.strip(), True)
                log("ASSET [%d] %s" % (fetched, local))
        except Exception as e:
            errors.append("PROC %s  ::  %r" % (url, e))
        time.sleep(DELAY)

    log("")
    log("==================== SUMMARY ====================")
    log("fetched attempts : %d" % fetched)
    log("pages saved      : %d" % len(saved_pages))
    log("assets saved     : %d" % len(saved_assets))
    log("errors           : %d" % len(errors))
    for e in errors:
        log("   ! " + e)
    log("DONE")
    _logf.close()


if __name__ == "__main__":
    main()
