"""Auto-update the gloomyOZ Naver blog archive hub.

Runs in GitHub Actions on a schedule:
1. Collect every post from the Naver blog (public title-list endpoint).
2. Rebuild the paginated hub pages + sitemap in the repo root.
3. Write changed hub URLs to /tmp/changed_urls.json for the ping step.

Safety: if collection fails or returns far fewer posts than the previous
state (posts.json), abort without touching the hub.
"""
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

BLOG_ID = "kwon2872"
BASE = "https://bestoj0321-web.github.io/naver-blog-index"
HOST = "bestoj0321-web.github.io"
INDEXNOW_KEY = "e5344d6c73144055af9d7baa05209797"
GOOGLE_VERIFICATION = "-Y_VBI6cmyYtzPrDhDm6xuDllWYRkW5Tws9h_zCZl6Y"
ROOT = os.path.dirname(os.path.abspath(__file__))
PER = 100
PAT = re.compile(
    r'"logNo":"(\d+)","title":"(.*?)","encodedTitle".*?"addDate":"(.*?)",'
    r'"openType":"(\d+)","searchYn":"(true|false)"',
    re.S,
)


def fetch(url):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
            "Referer": f"https://blog.naver.com/{BLOG_ID}",
        },
    )
    return urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")


def collect():
    posts, page, total = [], 1, None
    while page <= 200:
        url = (
            f"https://blog.naver.com/PostTitleListAsync.naver?blogId={BLOG_ID}"
            f"&viewdate=&currentPage={page}&categoryNo=0&parentCategoryNo=&countPerPage=30"
        )
        data = None
        for attempt in range(3):
            try:
                data = fetch(url)
                break
            except Exception as e:  # noqa: BLE001
                print(f"page {page} attempt {attempt + 1} failed: {e}")
                time.sleep(2 * (attempt + 1))
        if data is None:
            raise RuntimeError(f"collection failed at page {page}")
        if total is None:
            m = re.search(r'"totalCount":(\d+)', data)
            total = int(m.group(1)) if m else None
        found = PAT.findall(data)
        if not found:
            break
        for log_no, title, add_date, open_type, search_yn in found:
            posts.append(
                {
                    "logNo": log_no,
                    "title": urllib.parse.unquote_plus(title),
                    "addDate": add_date,
                    "openType": open_type,
                    "searchYn": search_yn,
                    "url": f"https://blog.naver.com/{BLOG_ID}/{log_no}",
                }
            )
        if total and len(posts) >= total:
            break
        page += 1
        time.sleep(0.25)
    seen = {}
    for p in posts:
        seen[p["logNo"]] = p
    return list(seen.values())


def lastmod(chunk):
    for p in chunk:
        m = re.match(r"(\d{4})\. (\d{1,2})\. (\d{1,2})\.", p["addDate"])
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return "2026-12-25"


def page_name(i):
    return "index.html" if i == 0 else f"page-{i + 1}.html"


def page_url(i):
    return f"{BASE}/" if i == 0 else f"{BASE}/{page_name(i)}"


def build(posts):
    posts = [p for p in posts if p.get("searchYn") == "true"]
    for p in posts:
        p["title"] = html.unescape(p["title"])
    pages = [posts[i : i + PER] for i in range(0, len(posts), PER)]
    for idx, chunk in enumerate(pages):
        items = "\n".join(
            f'<li><a href="{p["url"]}">{html.escape(p["title"])}</a> '
            f"<time>{html.escape(p['addDate'])}</time></li>"
            for p in chunk
        )
        nav = " ".join(
            f'<a href="{page_name(i)}">{i + 1}</a>' if i != idx else f"<strong>{i + 1}</strong>"
            for i in range(len(pages))
        )
        ld = {
            "@context": "https://schema.org",
            "@type": "ItemList",
            "name": f"gloomyOZ 네이버 블로그 글 목록 {idx + 1}",
            "numberOfItems": len(chunk),
            "itemListElement": [
                {"@type": "ListItem", "position": j + 1, "name": p["title"], "url": p["url"]}
                for j, p in enumerate(chunk)
            ],
        }
        first = html.escape(chunk[0]["title"][:40])
        verify = (
            f'<meta name="google-site-verification" content="{GOOGLE_VERIFICATION}" />\n'
            if idx == 0
            else ""
        )
        doc = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
{verify}<meta name="viewport" content="width=device-width, initial-scale=1">
<title>gloomyOZ 네이버 블로그 전체 글 목록 {idx + 1}/{len(pages)} | 연예·여행·리빙·테크 총정리</title>
<meta name="description" content="네이버 블로그 gloomyOZ(kwon2872) 전체 {len(posts)}편 중 {idx * PER + 1}–{idx * PER + len(chunk)}편 목록. 최신 글: {first} 등 연예 이슈, 여행, 리빙, 테크, 자동차 정보를 정리합니다.">
<link rel="canonical" href="{page_url(idx)}">
<link rel="alternate" type="application/rss+xml" title="gloomyOZ RSS" href="https://rss.blog.naver.com/kwon2872.xml">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
<style>body{{font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;line-height:1.7}}li{{margin:.35rem 0}}time{{color:#777;font-size:.85em}}nav a{{margin:0 .25rem}}</style>
</head><body>
<h1>gloomyOZ 네이버 블로그 전체 글 목록</h1>
<p>연예 이슈부터 여행·리빙·인테리어·테크·자동차·축구까지, 네이버 블로그 <a href="https://blog.naver.com/kwon2872">gloomyOZ</a>에 발행한 글 {len(posts)}편의 아카이브입니다. 제목을 누르면 원본 글로 이동합니다. 새 글은 <a href="https://rss.blog.naver.com/kwon2872.xml">RSS</a>로도 받아볼 수 있습니다.</p>
<p>{idx + 1}페이지 · {idx * PER + 1}–{idx * PER + len(chunk)}편</p>
<ul>
{items}
</ul>
<nav>{nav}</nav>
</body></html>
"""
        with open(os.path.join(ROOT, page_name(idx)), "w", encoding="utf-8") as f:
            f.write(doc)
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(
            f"<url><loc>{page_url(i)}</loc><lastmod>{lastmod(c)}</lastmod></url>"
            for i, c in enumerate(pages)
        )
        + "\n</urlset>\n"
    )
    with open(os.path.join(ROOT, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write(sitemap)
    with open(os.path.join(ROOT, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n")
    with open(os.path.join(ROOT, f"{INDEXNOW_KEY}.txt"), "w", encoding="utf-8") as f:
        f.write(INDEXNOW_KEY)
    return len(posts), len(pages)


def ping():
    """Notify IndexNow (Bing/Naver/Yandex/...) and the WebSub hub."""
    try:
        urls = json.load(open("/tmp/changed_urls.json"))
    except Exception:
        urls = []
    if urls:
        payload = {
            "host": HOST,
            "key": INDEXNOW_KEY,
            "keyLocation": f"{BASE}/{INDEXNOW_KEY}.txt",
            "urlList": urls,
        }
        req = urllib.request.Request(
            "https://api.indexnow.org/indexnow",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        try:
            r = urllib.request.urlopen(req, timeout=30)
            print("IndexNow", r.status, f"{len(urls)} urls")
        except Exception as e:  # noqa: BLE001
            print("IndexNow failed:", e)
    # WebSub: push the Naver RSS feed update to subscribers (incl. Google).
    data = urllib.parse.urlencode(
        {"hub.mode": "publish", "hub.url": f"https://rss.blog.naver.com/{BLOG_ID}.xml"}
    ).encode()
    try:
        r = urllib.request.urlopen(
            "https://pubsubhubbub.appspot.com/", data=data, timeout=30
        )
        print("WebSub ping", r.status)
    except Exception as e:  # noqa: BLE001
        print("WebSub ping failed:", e)


def main():
    if "--ping" in sys.argv:
        ping()
        return
    state_path = os.path.join(ROOT, "posts.json")
    prev = []
    if os.path.exists(state_path):
        prev = json.load(open(state_path, encoding="utf-8"))
    prev_ids = {p["logNo"] for p in prev}
    posts = collect()
    print(f"collected={len(posts)} prev={len(prev)}")
    if prev and len(posts) < len(prev) * 0.9:
        raise SystemExit("collected far fewer posts than before; aborting")
    new_posts = [p for p in posts if p["logNo"] not in prev_ids]
    print(f"new_posts={len(new_posts)}")
    for p in new_posts[:20]:
        print(" new:", p["title"][:60])
    count, npages = build(posts)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(posts, f, ensure_ascii=False, indent=1)
    changed = [page_url(i) for i in range(npages)] if new_posts else []
    with open("/tmp/changed_urls.json", "w") as f:
        json.dump(changed, f)
    print(f"built posts={count} pages={npages} changed_urls={len(changed)}")


if __name__ == "__main__":
    main()
