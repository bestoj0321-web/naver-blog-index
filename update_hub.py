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


TOPICS = [
    ("entertainment", "연예 이슈", r"결혼|이혼|배우|가수|아이돌|드라마|영화|예능|열애|결별|컴백|앨범|콘서트|시청률|재혼|임신|출산",
     "연예인 결혼·이혼·열애 소식부터 드라마·예능 화제까지, 국내 연예 이슈를 매일 정리합니다."),
    ("travel", "국내 여행", r"여행|코스|명소|축제|해변|온천|전망대|둘레길|가볼만한|숙소|호텔|펜션",
     "계절별 국내 여행 코스, 축제, 가볼만한 명소를 지역별로 정리합니다."),
    ("living", "리빙·인테리어", r"인테리어|가구|수납|청소|주방|욕실|침구|조명|커튼|바닥재|싱크대|보일러|난방|곰팡이|냄새|필터|살림",
     "집 청소·수납·인테리어부터 보일러 난방비 절감까지, 생활에 바로 쓰는 리빙 정보를 정리합니다."),
    ("tech", "테크·IT", r"아이폰|갤럭시|스마트폰|노트북|인공지능|유튜브|인스타|배터리|업데이트|설정법|어플|앱 ",
     "아이폰·갤럭시 설정 팁부터 AI 도구까지, 테크 정보를 쉽게 정리합니다."),
    ("car", "자동차", r"자동차|차량|타이어|엔진|전기차|하이브리드|SUV|세단|주유|충전|히터|에어컨",
     "자동차 관리·점검 요령과 신차 소식을 정리합니다."),
    ("sports", "축구·스포츠", r"vs|경기|리그|이적|우승|감독|선수|NBA|야구|축구|골키퍼|스트라이커",
     "유럽 빅리그 축구 경기 리뷰와 예측, 스포츠 소식을 정리합니다."),
    ("money", "경제·생활정보", r"세금|지원금|수당|연금|보험|대출|금리|환율|물가|청약|부동산|아파트|세액공제|소득공제|장학금",
     "지원금·세금·연금 등 돈과 직결되는 생활 경제 정보를 정리합니다."),
]


def topic_nav(current=None):
    links = [f'<a href="index.html">전체 글</a>']
    for slug, name, _pat, _intro in TOPICS:
        if slug == current:
            links.append(f"<strong>{name}</strong>")
        else:
            links.append(f'<a href="topic-{slug}.html">{name}</a>')
    return " · ".join(links)


def build(posts):
    posts = [p for p in posts if p.get("searchYn") == "true"]
    for p in posts:
        p["title"] = html.unescape(p["title"])
    pages = [posts[i : i + PER] for i in range(0, len(posts), PER)]
    topic_pages = []
    for slug, name, pat, intro in TOPICS:
        rx = re.compile(pat)
        matched = [p for p in posts if rx.search(p["title"])][:200]
        if len(matched) < 10:
            continue
        topic_pages.append((slug, name, intro, matched))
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
<p>주제별로 보기: {topic_nav()}</p>
<p>{idx + 1}페이지 · {idx * PER + 1}–{idx * PER + len(chunk)}편</p>
<ul>
{items}
</ul>
<nav>{nav}</nav>
</body></html>
"""
        with open(os.path.join(ROOT, page_name(idx)), "w", encoding="utf-8") as f:
            f.write(doc)
    for slug, name, intro, matched in topic_pages:
        items = "\n".join(
            f'<li><a href="{p["url"]}">{html.escape(p["title"])}</a> '
            f"<time>{html.escape(p['addDate'])}</time></li>"
            for p in matched
        )
        ld = {
            "@context": "https://schema.org",
            "@type": "CollectionPage",
            "name": f"gloomyOZ {name} 글 모음",
            "description": intro,
            "url": f"{BASE}/topic-{slug}.html",
        }
        doc = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} 글 모음 | gloomyOZ 네이버 블로그</title>
<meta name="description" content="{intro} 최신 {len(matched)}편 목록.">
<link rel="canonical" href="{BASE}/topic-{slug}.html">
<link rel="alternate" type="application/rss+xml" title="gloomyOZ RSS" href="https://rss.blog.naver.com/kwon2872.xml">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
<style>body{{font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;line-height:1.7}}li{{margin:.35rem 0}}time{{color:#777;font-size:.85em}}nav a{{margin:0 .25rem}}</style>
</head><body>
<h1>{name} 글 모음</h1>
<p>{intro} 네이버 블로그 <a href="https://blog.naver.com/kwon2872">gloomyOZ</a>의 {name} 글 {len(matched)}편을 모았습니다. 제목을 누르면 원본 글로 이동합니다.</p>
<p>주제별로 보기: {topic_nav(slug)}</p>
<ul>
{items}
</ul>
</body></html>
"""
        with open(os.path.join(ROOT, f"topic-{slug}.html"), "w", encoding="utf-8") as f:
            f.write(doc)
    # Own RSS feed of the latest posts (for feed readers / aggregators).
    feed_items = "\n".join(
        f"<item><title>{html.escape(p['title'])}</title><link>{p['url']}</link>"
        f"<guid>{p['url']}</guid></item>"
        for p in posts[:50]
    )
    feed = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0"><channel>'
        "<title>gloomyOZ 네이버 블로그 최신 글</title>"
        f"<link>{BASE}/</link>"
        "<description>연예·여행·리빙·테크·자동차·축구 최신 글 목록</description>"
        f"{feed_items}</channel></rss>\n"
    )
    with open(os.path.join(ROOT, "feed.xml"), "w", encoding="utf-8") as f:
        f.write(feed)
    llms = (
        "# gloomyOZ 네이버 블로그 아카이브\n\n"
        f"> 네이버 블로그 gloomyOZ(kwon2872) 전체 {len(posts)}편의 글 목록 아카이브. "
        "연예 이슈, 국내 여행, 리빙·인테리어, 테크, 자동차, 축구, 경제·생활정보를 다룹니다.\n\n"
        "## 주제별 글 모음\n"
        + "\n".join(
            f"- [{name}]({BASE}/topic-{slug}.html): {intro}"
            for slug, name, intro, _m in topic_pages
        )
        + f"\n\n## 전체 목록\n- [전체 글 목록]({BASE}/)\n- [RSS](https://rss.blog.naver.com/kwon2872.xml)\n"
    )
    with open(os.path.join(ROOT, "llms.txt"), "w", encoding="utf-8") as f:
        f.write(llms)
    sitemap_entries = [
        f"<url><loc>{page_url(i)}</loc><lastmod>{lastmod(c)}</lastmod></url>"
        for i, c in enumerate(pages)
    ] + [
        f"<url><loc>{BASE}/topic-{slug}.html</loc><lastmod>{lastmod(matched)}</lastmod></url>"
        for slug, _name, _intro, matched in topic_pages
    ]
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(sitemap_entries)
        + "\n</urlset>\n"
    )
    with open(os.path.join(ROOT, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write(sitemap)
    with open(os.path.join(ROOT, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n")
    with open(os.path.join(ROOT, f"{INDEXNOW_KEY}.txt"), "w", encoding="utf-8") as f:
        f.write(INDEXNOW_KEY)
    urls = [page_url(i) for i in range(len(pages))] + [
        f"{BASE}/topic-{slug}.html" for slug, _n, _i, _m in topic_pages
    ]
    return len(posts), urls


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
    count, urls = build(posts)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(posts, f, ensure_ascii=False, indent=1)
    changed = urls if new_posts else []
    with open("/tmp/changed_urls.json", "w") as f:
        json.dump(changed, f)
    print(f"built posts={count} hub_urls={len(urls)} changed_urls={len(changed)}")


if __name__ == "__main__":
    main()
