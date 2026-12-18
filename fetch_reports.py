#!/usr/bin/env python3
"""
Automotive Industry Research Report Crawler
============================================
Scrapes multiple sources for the latest automotive research reports,
focusing on China / NEV / Battery / Auto Export topics.

Runs in GitHub Actions daily. Merges new reports into reports.json
without overwriting manually-edited takeaways.

Usage:
    python fetch_reports.py
"""

import json
import os
import re
import time
from datetime import datetime, timedelta
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8",
}

REPORTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports.json")
DAYS_BACK = 45  # crawl reports from the last 45 days

# ---------------------------------------------------------------------------
# Authority whitelist + web search configuration
# ---------------------------------------------------------------------------
# Web search results are kept ONLY if the link belongs to one of these domains.
# Focus: top consulting firms, major international banks / investment banks,
# securities houses, plus the existing industry associations.
AUTHORITY_DOMAINS = {
    # --- Consulting ---
    "mckinsey.com": "McKinsey & Company",
    "bcg.com": "BCG",
    "bain.com": "Bain & Company",
    "deloitte.com": "Deloitte",
    "pwc.com": "PwC",
    "ey.com": "EY",
    "kpmg.com": "KPMG",
    "accenture.com": "Accenture",
    "rolandberger.com": "Roland Berger",
    "alixpartners.com": "AlixPartners",
    "oliverwyman.com": "Oliver Wyman",
    "adl.com": "Arthur D. Little",
    "lek.com": "LEK",
    # --- International banks / investment banks ---
    "goldmansachs.com": "Goldman Sachs",
    "jpmorgan.com": "JPMorgan Chase",
    "jpmorganchase.com": "JPMorgan Chase",
    "morganstanley.com": "Morgan Stanley",
    "ubs.com": "UBS",
    "hsbc.com": "HSBC",
    "citigroup.com": "Citi",
    "citi.com": "Citi",
    "bankofamerica.com": "Bank of America",
    "barclays.com": "Barclays",
    "db.com": "Deutsche Bank",
    "blackrock.com": "BlackRock",
    "jefferies.com": "Jefferies",
    "evercoreisi.com": "Evercore ISI",
    # --- Securities / brokerages (CN) ---
    "eastmoney.com": "东方财富",
    "cicc.com": "中金公司",
    "citics.com": "中信证券",
    "htsc.com.cn": "华泰证券",
    "gtja.com": "国泰君安",
    "cmschina.com.cn": "招商证券",
    "gf.com.cn": "广发证券",
    "swhysc.com": "申万宏源",
    "csc108.com": "中信建投",
    "guosen.com.cn": "国信证券",
    # --- Associations / research bodies ---
    "theicct.org": "ICCT",
    "acea.auto": "ACEA",
    "caam.org.cn": "中汽协",
    "iea.org": "IEA",
    "oica.org": "OICA",
    "cpcaauto.com": "乘联会",
    # --- China automotive research firms / think tanks ---
    "landroads.com": "杰兰路 (LandRoads)",
    "catarc.ac.cn": "中国汽车技术研究中心 (CATARC)",
    "gasgoo.com": "盖世汽车",
    "iyiou.com": "亿欧智库",
    "iresearch.com.cn": "艾瑞咨询",
    "leadleo.com": "头豹研究院",
    "qianzhan.com": "前瞻产业研究院",
    # --- Global market research / data providers ---
    "spglobal.com": "S&P Global Mobility",
    "marklines.com": "MarkLines",
    "jdpower.com": "J.D. Power",
    "jdpower.com.cn": "J.D. Power 中国",
    "lmc-automotive.com": "LMC Automotive",
    # --- OEM / battery maker white papers ---
    "catl.com": "宁德时代 (CATL)",
    "byd.com": "比亚迪 (BYD)",
    "tesla.com": "Tesla",
}

# ---------------------------------------------------------------------------
# Free AI provider configuration (OpenAI-compatible chat completions)
# ---------------------------------------------------------------------------
# No paid API key required. Pick a provider with the AI_PROVIDER env var;
# set the matching <PROVIDER>_API_KEY in GitHub Actions Secrets.
# Every provider here exposes an OpenAI-compatible /chat/completions endpoint,
# so a single code path powers bilingual Key-Findings generation.
AI_PROVIDERS = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "model": os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b"),
        "key_env": "GROQ_API_KEY",
        "key_url": "https://console.groq.com/keys",
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "model": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        "key_env": "GEMINI_API_KEY",
        "key_url": "https://aistudio.google.com/app/apikey",
    },
    "siliconflow": {
        "base_url": "https://api.siliconflow.cn/v1",
        "model": os.getenv("SILICONFLOW_MODEL", "deepseek-ai/DeepSeek-V4-Flash"),
        "key_env": "SILICONFLOW_API_KEY",
        "key_url": "https://cloud.siliconflow.cn/me/account/ak",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "model": os.getenv("OPENROUTER_MODEL", "qwen/qwen3-8b:free"),
        "key_env": "OPENROUTER_API_KEY",
        "key_url": "https://openrouter.ai/keys",
    },
}

# WeChat official account __biz IDs that count as authority sources.
# These are matched on the URL (not domain) so we don't whitelist ALL WeChat posts.
WECHAT_BIZ_AUTHORS = {
    "MzI0MjY1OTExNw==": "杰兰路 (LandRoads)",  # 杰兰路 / LandRoads 官方公众号
}

# Third-party reposts (e.g. Weibo accounts) that faithfully reproduce a
# LandRoads report are also acceptable. A Weibo link is ONLY accepted when its
# title/snippet clearly mentions 杰兰路 / LandRoads, so random Weibo posts are
# never swept in. Weibo titles rarely look like formal report titles, so these
# reposts are exempt from the strict looks_like_report() title heuristic.
REPOST_SOURCE_KEYWORDS = ["杰兰路", "landroads", "landroad"]
WEIBO_DOMAINS = ("weibo.com", "weibo.cn")
REPOST_SOURCE_NAME = "杰兰路 (LandRoads)"

# Keyword matrix for web-wide discovery (DuckDuckGo HTML, free, no API key).
SEARCH_QUERIES = [
    "automotive industry research report 2026 pdf",
    "\"automotive industry outlook\" 2026 report",
    "electric vehicle market report 2026 pdf",
    "\"electric vehicle outlook\" 2026 report",
    "battery industry report 2026 pdf",
    "China automotive industry report 2026 pdf",
    "China auto export report 2026",
    "autonomous driving industry report 2026 pdf",
    "汽车行业 研究报告 2026 pdf",
    "新能源汽车 研究报告 2026 pdf",
    "动力电池 行业研究报告 2026",
    "汽车出口 研究报告 2026",
    # --- 杰兰路 / LandRoads (auto market research, publishes on WeChat) ---
    "杰兰路 研究报告 2026",
    "杰兰路 新能源汽车 售后 研究",
    "杰兰路 LandRoads 汽车 研究",
    "site:weibo.com 杰兰路 报告 2026",
    "site:weibo.com 杰兰路 新能源汽车 研究",
    # --- Broader think tanks / research houses (diversify sources) ---
    "盖世汽车 研究院 报告 2026 新能源",
    "亿欧智库 汽车 研究报告 2026",
    "艾瑞咨询 新能源汽车 报告 2026",
    "头豹研究院 汽车 电池 报告 2026",
    "中国汽车技术研究中心 报告 2026",
    "SNE Research battery report 2026",
    "J.D. Power automotive study 2026",
    "CATARC China automotive report 2026",
    "SAE international automotive report 2026",
    "IEA global EV outlook 2026",
    "bloombergnef electric vehicle 2026 report",
    "Yole automotive semiconductor report 2026",
]

# A result is kept only if its title/URL looks like a formal report.
REPORT_TITLE_KEYWORDS = [
    "report", "outlook", "insight", "research", "study", "forecast",
    "white paper", "analysis", "perspective", "review", "briefing",
    "报告", "研究", "展望", "白皮书", "策略", "洞察", "预测", "蓝皮书",
]
# Explicit non-report content to drop.
EXCLUDE_TITLE_KEYWORDS = [
    "newsletter", "press release", "monthly sales", "sales figures",
    "careers", "login", "privacy policy", "cookie",
    "简讯", "快讯", "销量快报", "月度销量", "新闻稿",
]

# ---------------------------------------------------------------------------
# Topic classification
# ---------------------------------------------------------------------------

def classify_topics(title, keywords=""):
    """Auto-classify report into topics based on title and keywords."""
    text = (title + " " + keywords).lower()
    topics = []
    if any(w in text for w in [
        "battery", "电池", "lithium", "锂电", "nev", "electric vehicle",
        "ev ", "新能源", "solid-state", "固态", "sodium", "钠", "储能",
        "charging", "充电", "power cell", "fuel cell", "氢能",
    ]):
        topics.append("NEV+Battery")
    if any(w in text for w in [
        "autonomous", "自动驾驶", "adas", "智能", "connected", "网联",
        "cockpit", "座舱", "in-vehicle", "车载", "driving", "robotaxi",
        "智能网联", "辅助驾驶", "ai ", "artificial intelligence",
    ]):
        topics.append("ICV+ADAS")
    if any(w in text for w in [
        "consumer", "customer", "消费者", "retail", "零售", "buyer",
        "sales service", "售后服务",
    ]):
        topics.append("Customers")
    if any(w in text for w in [
        "economy", "macro", "gdp", "经济", "宏观", "inflation",
    ]):
        topics.append("Macro Economy")
    if any(w in text for w in [
        "export", "出口", "overseas", "海外", "global", "vehicle",
        "汽车", "automotive", "oem", "supplier", "供应链", "trade",
        "localization", "本地化", "出海", "investment", "投资策略",
        "outlook", "展望", "strategy", "年度策略", "行业",
    ]):
        topics.append("Vehicle Industry")
    if not topics:
        topics.append("Vehicle Industry")
    return topics


def detect_lang(title):
    """Detect if a title is primarily Chinese or English."""
    chinese_chars = len(re.findall(r"[\u4e00-\u9fff]", title))
    return "CN" if chinese_chars > len(title) * 0.3 else "EN"


def normalize_date(date_str):
    """Try to parse various date formats into YYYY-MM-DD."""
    if not date_str:
        return None
    date_str = date_str.strip()
    formats = [
        "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y",
        "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y",
        "%Y年%m月%d日", "%Y.%m.%d",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    # Try ISO format
    if re.match(r"\d{4}-\d{2}-\d{2}", date_str):
        return date_str[:10]
    return None


# ---------------------------------------------------------------------------
# Data source crawlers
# ---------------------------------------------------------------------------

def crawl_eastmoney():
    """Crawl East Money (东方财富) industry research reports for auto-related titles.

    This is the most reliable discovery channel: a structured JSON API that
    returns freshly published Chinese securities/industry reports with the
    publishing brokerage and date. We pull several pages of industry reports
    (qType=1) and keep only automotive-relevant titles.

    Notes on the API (verified 2026-12):
      - qType is REQUIRED and primitive; 1 = industry reports, 0 = company reports.
      - Do NOT pass industryCode=370000: that code returns zero rows. Pull all
        industry reports and filter by title keywords instead.
      - pdfUrl is usually empty; infoCode builds a stable report-detail link.
    """
    reports = []
    today = datetime.now()
    begin = (today - timedelta(days=DAYS_BACK)).strftime("%Y-%m-%d")
    end = today.strftime("%Y-%m-%d")

    url = "https://reportapi.eastmoney.com/report/list"
    headers = {**HEADERS, "Referer": "https://data.eastmoney.com/report/"}
    # Core automotive signals — a title must contain at least one of these.
    auto_kw = ["汽车", "整车", "零部件", "车市", "乘用车", "商用车", "重卡",
               "智驾", "智能驾驶", "新能源车", "电动车", "锂电池", "动力电池",
               "auto", "vehicle", "automotive", "EV ", "battery"]
    # Context signals — raise confidence when combined with a weaker title.
    context_kw = ["新能源", "电池", "锂电", "出海", "出口", "储能"]
    # Hard excludes — these industries are not our focus even if a word matches.
    exclude_kw = ["煤炭", "医药", "CXO", "半导体", "算力", "芯片", "地产", "银行",
                  "光伏", "风电", "海风", "电力设备", "机器人产业链", "OpenAI",
                  "有色金属", "药品", "创新药", "化妆品", "食品", "农业"]

    MAX_AUTO_REPORTS = 15  # keep the feed high-quality, not flooded with weeklies
    seen = set()
    for page in range(1, 6):  # up to 5 pages x 100 = 500 recent industry reports
        params = {
            "pageSize": 100,
            "pageNo": page,
            "beginTime": begin,
            "endTime": end,
            "qType": 1,
            "pageNumber": page,
        }
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=30)
            resp.raise_for_status()
            items = resp.json().get("data") or []
        except Exception as e:
            print(f"  [East Money] page {page} error: {e}")
            break
        if not items:
            break

        page_auto = 0
        for item in items:
            title = item.get("title", "").replace("<b>", "").replace("</b>", "").strip()
            if not title:
                continue
            if any(x in title for x in exclude_kw):
                continue
            core = any(k in title for k in auto_kw)
            context = any(k in title for k in context_kw)
            if not (core or context):
                continue
            # Only skip weak "context-only" titles unless they are clearly auto.
            if not core and not any(k in title for k in ["汽车", "车", "电池", "新能源"]):
                continue
            info_code = item.get("infoCode", "")
            pdf_url = item.get("pdfUrl", "")
            # NOTE (verified 2026-12): the old zw_research.jshtml?infocode=
            # detail pages now return "抱歉，您访问的页面不存在" (404). The
            # WORKING detail URL format is /report/info/<infoCode>.html.
            # Prefer that stable detail page over a PDF link (some PDF URLs
            # return empty/404 bodies), and never emit the broken format.
            if info_code:
                link = f"https://data.eastmoney.com/report/info/{info_code}.html"
            elif pdf_url:
                link = pdf_url
            else:
                continue
            if link in seen:
                continue
            seen.add(link)
            publish_date = (item.get("publishDate", "") or "")[:10]
            # East Money titles are Chinese. Put them in the CHINESE field only;
            # leave the English `title` empty so the AI step translates it.
            # Never let raw Chinese leak into the English field (that caused the
            # "English page shows Chinese titles" bug).
            reports.append({
                "date": publish_date or today.strftime("%Y-%m-%d"),
                "topics": classify_topics(title),
                "title": "",
                "title_zh": title,
                "source": item.get("orgSName") or item.get("researcher") or "Unknown",
                "keywords": "",
                "keywords_zh": "",
                "takeaways": "",
                "takeaways_zh": "",
                "lang": "CN",
                "link": link,
            })
            page_auto += 1
        print(f"  [East Money] page {page}: {len(items)} industry reports, {page_auto} auto-related")
        if len(reports) >= MAX_AUTO_REPORTS:
            break
        time.sleep(1)

    reports = reports[:MAX_AUTO_REPORTS]
    print(f"  [East Money] Total auto reports (capped at {MAX_AUTO_REPORTS}): {len(reports)}")
    return reports


def crawl_icct():
    """Crawl ICCT publications for vehicle/EV reports."""
    reports = []
    url = "https://theicct.org/publications/"

    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        # ICCT publications are typically in article/list items
        articles = soup.select("article, .publication-item, .post-item, .card")
        if not articles:
            articles = soup.find_all("div", class_=re.compile(r"publication|post|article|card", re.I))

        print(f"  [ICCT] Found {len(articles)} article elements")

        for art in articles[:20]:
            link_tag = art.find("a", href=True)
            if not link_tag:
                continue
            link = urljoin("https://theicct.org", link_tag["href"])
            title = link_tag.get_text(strip=True)
            if not title or len(title) < 10:
                continue

            # Try to find date
            date_text = ""
            time_tag = art.find("time")
            if time_tag:
                date_text = time_tag.get("datetime", time_tag.get_text(strip=True))
            else:
                date_match = re.search(r"(\d{4}[-/]\d{2}[-/]\d{2})", str(art))
                if date_match:
                    date_text = date_match.group(1)

            date = normalize_date(date_text) or datetime.now().strftime("%Y-%m-%d")

            # Filter for EV / automotive (passenger vehicle) relevance.
            # Exclude broad transport/climate/aviation/maritime and non-English
            # titles so the board stays focused on the auto industry.
            title_lower = title.lower()
            if not any(kw in title_lower for kw in ["ev", "electric vehicle", "vehicle", "battery",
                                                    "automotive", "car market", "light-duty",
                                                    "passenger car", "truck", "bus"]):
                continue
            if any(bad in title_lower for bad in [
                    "aviation", "maritime", "pollutant", "emissions and health",
                    "climate neutrality", "pathways to climate", "mexico", "méxico",
                    "evolución", "trayectoria"]):
                continue
            # Skip non-English titles (Spanish/Portuguese accents)
            if re.search(r"[áéíóúñü¿¡]", title_lower):
                continue

            # Try to extract meta description
            meta_desc = ""
            p_tag = art.find("p")
            if p_tag:
                meta_desc = p_tag.get_text(strip=True)[:300]

            reports.append({
                "date": date,
                "topics": classify_topics(title),
                "title": title,
                "source": "ICCT",
                "keywords": "",
                "takeaways": meta_desc,
                "lang": "EN",
                "link": link,
            })
    except Exception as e:
        print(f"  [ICCT] Error: {e}")

    return reports


def crawl_mckinsey():
    """Crawl McKinsey automotive insights (may fail due to JS rendering)."""
    reports = []
    url = "https://www.mckinsey.com/industries/automotive-and-assembly/our-insights/"

    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        # McKinsey uses various card layouts
        cards = soup.select("[class*='card'], [class*='insight'], article")
        print(f"  [McKinsey] Found {len(cards)} card elements")

        for card in cards[:15]:
            link_tag = card.find("a", href=True)
            if not link_tag:
                continue
            href = link_tag["href"]
            if "/our-insights/" not in href:
                continue
            link = urljoin("https://www.mckinsey.com", href)
            title = link_tag.get_text(strip=True)
            if not title or len(title) < 15:
                continue

            date_text = ""
            time_tag = card.find("time")
            if time_tag:
                date_text = time_tag.get("datetime", time_tag.get_text(strip=True))

            date = normalize_date(date_text) or datetime.now().strftime("%Y-%m-%d")

            reports.append({
                "date": date,
                "topics": classify_topics(title),
                "title": title,
                "source": "McKinsey & Company",
                "keywords": "",
                "takeaways": "",
                "lang": "EN",
                "link": link,
            })
    except Exception as e:
        print(f"  [McKinsey] Error: {e}")

    return reports


def crawl_roland_berger():
    """Crawl Roland Berger press/publications page."""
    reports = []
    url = "https://www.rolandberger.com/en/Press/"

    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        items = soup.select("[class*='press'], [class*='release'], article, .item")
        print(f"  [Roland Berger] Found {len(items)} items")

        for item in items[:15]:
            link_tag = item.find("a", href=True)
            if not link_tag:
                continue
            link = urljoin("https://www.rolandberger.com", link_tag["href"])
            title = link_tag.get_text(strip=True)
            if not title or len(title) < 10:
                continue

            # Filter for automotive relevance
            if not any(kw in title.lower() for kw in ["auto", "vehicle", "ev", "electric",
                                                        "battery", "mobility", "automotive"]):
                continue

            date_text = ""
            date_match = re.search(r"(\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2})", str(item))
            if date_match:
                date_text = date_match.group(1)

            date = normalize_date(date_text) or datetime.now().strftime("%Y-%m-%d")

            reports.append({
                "date": date,
                "topics": classify_topics(title),
                "title": title,
                "source": "Roland Berger",
                "keywords": "",
                "takeaways": "",
                "lang": "EN",
                "link": link,
            })
    except Exception as e:
        print(f"  [Roland Berger] Error: {e}")

    return reports


def crawl_acea():
    """Crawl ACEA press releases."""
    reports = []
    url = "https://www.acea.auto/news/"

    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        items = soup.select("article, .post, .news-item, .card")
        print(f"  [ACEA] Found {len(items)} items")

        for item in items[:15]:
            link_tag = item.find("a", href=True)
            if not link_tag:
                continue
            link = urljoin("https://www.acea.auto", link_tag["href"])
            title = link_tag.get_text(strip=True)
            if not title or len(title) < 10:
                continue

            date_text = ""
            time_tag = item.find("time")
            if time_tag:
                date_text = time_tag.get("datetime", time_tag.get_text(strip=True))
            else:
                date_match = re.search(r"(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})", str(item))
                if date_match:
                    date_text = date_match.group(1)

            date = normalize_date(date_text) or datetime.now().strftime("%Y-%m-%d")

            reports.append({
                "date": date,
                "topics": classify_topics(title),
                "title": title,
                "source": "ACEA",
                "keywords": "",
                "takeaways": "",
                "lang": "EN",
                "link": link,
            })
    except Exception as e:
        print(f"  [ACEA] Error: {e}")

    return reports


def crawl_caam():
    """Crawl China Association of Automobile Manufacturers (中汽协)."""
    reports = []
    url = "http://www.caam.org.cn/News/News.html"

    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        # CAAM uses GBK encoding sometimes
        if resp.encoding and resp.encoding.lower() != "utf-8":
            resp.encoding = "utf-8"
        soup = BeautifulSoup(resp.text, "lxml")

        items = soup.select("li a, .list a, .news-list a")
        print(f"  [CAAM] Found {len(items)} links")

        for item in items[:20]:
            href = item.get("href", "")
            title = item.get_text(strip=True)
            if not title or len(title) < 8:
                continue
            if not any(kw in title for kw in ["汽车", "新能源", "出口", "产销", "电池"]):
                continue

            link = urljoin("http://www.caam.org.cn", href)

            reports.append({
                "date": datetime.now().strftime("%Y-%m-%d"),
                "topics": classify_topics(title),
                "title": "",  # Chinese title -> ZH field; AI will translate to English
                "title_zh": title,
                "source": "CAAM (中汽协)",
                "keywords": "",
                "keywords_zh": "",
                "takeaways": "",
                "takeaways_zh": "",
                "lang": "CN",
                "link": link,
            })
    except Exception as e:
        print(f"  [CAAM] Error: {e}")

    return reports


def crawl_deloitte():
    """Crawl Deloitte automotive insights."""
    reports = []
    url = "https://www2.deloitte.com/cn/en/Industries/automotive/perspectives.html"

    try:
        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        items = soup.select("article, .card, .insight-item, .content-item")
        print(f"  [Deloitte] Found {len(items)} items")

        for item in items[:15]:
            link_tag = item.find("a", href=True)
            if not link_tag:
                continue
            href = link_tag["href"]
            link = urljoin("https://www2.deloitte.com", href)
            title = link_tag.get_text(strip=True)
            if not title or len(title) < 10:
                continue

            date_text = ""
            time_tag = item.find("time")
            if time_tag:
                date_text = time_tag.get("datetime", time_tag.get_text(strip=True))

            date = normalize_date(date_text) or datetime.now().strftime("%Y-%m-%d")

            reports.append({
                "date": date,
                "topics": classify_topics(title),
                "title": title,
                "source": "Deloitte",
                "keywords": "",
                "takeaways": "",
                "lang": detect_lang(title),
                "link": link,
            })
    except Exception as e:
        print(f"  [Deloitte] Error: {e}")

    return reports


# ---------------------------------------------------------------------------
# Authority-domain helpers + web-wide discovery
# ---------------------------------------------------------------------------

def _domain_of(url):
    """Extract the registrable host from a URL."""
    from urllib.parse import urlparse
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return ""
    return host[4:] if host.startswith("www.") else host


def authority_name(url):
    """Return the authority display name if URL is on the whitelist, else None."""
    host = _domain_of(url)
    if not host:
        return None
    # WeChat official accounts are identified by their unique __biz parameter,
    # so we can accept e.g. 杰兰路 posts without whitelisting every WeChat URL.
    if host.endswith("weixin.qq.com"):
        for biz, name in WECHAT_BIZ_AUTHORS.items():
            if biz in url:
                return name
        return None
    for domain, name in AUTHORITY_DOMAINS.items():
        if host == domain or host.endswith("." + domain):
            return name
    return None


def authority_for_report(url, title="", snippet=""):
    """Resolve a search result's source, including third-party reposts.

    Extends authority_name() with one targeted rule: a Weibo post whose
    title/snippet clearly references 杰兰路/LandRoads counts as a LandRoads
    report repost. Unrelated Weibo posts are still rejected.
    """
    org = authority_name(url)
    if org:
        return org
    host = _domain_of(url)
    if not host:
        return None
    if any(host == d or host.endswith("." + d) for d in WEIBO_DOMAINS):
        ctx = (title + " " + snippet).lower()
        if any(k.lower() in ctx for k in REPOST_SOURCE_KEYWORDS):
            return REPOST_SOURCE_NAME
    return None


def is_repost_source(org):
    return org == REPOST_SOURCE_NAME


# ---------------------------------------------------------------------------
# Source quality scoring (quality-based judgement instead of a hard whitelist)
# ---------------------------------------------------------------------------
# Reports from NEW / unlisted but credible sources are now accepted if they
# score high enough. The 45-day recency window is unchanged and applied by
# callers — we still only want the most recent reports.
MIN_QUALITY_SCORE = 4

# domain fragments that suggest a research / publication source
RESEARCH_URL_HINTS = (
    "research", "insight", "report", "publication", "pdf",
    "whitepaper", "white-paper", "study", "outlook", "academy",
)

# readable name overrides for common platforms that are not formal institutes
SOURCE_NAME_OVERRIDES = {
    "mp.weixin.qq.com": "WeChat Article",
    "weibo.com": "Weibo Repost",
    "weibo.cn": "Weibo Repost",
    "zhihu.com": "Zhihu",
    "36kr.com": "36Kr",
    "yicai.com": "第一财经",
    "eeo.com.cn": "经济观察报",
    "stcn.com": "证券时报",
    "cnstock.com": "上海证券报",
    "cs.com.cn": "中国证券报",
    "jiemian.com": "界面新闻",
    "caixin.com": "财新",
    "seekingalpha.com": "Seeking Alpha",
    "morningstar.com": "Morningstar",
}


def infer_source(url):
    """Infer a readable institution name from a URL when not on the whitelist."""
    host = _domain_of(url)
    if not host:
        return ""
    for domain, name in SOURCE_NAME_OVERRIDES.items():
        if host == domain or host.endswith("." + domain):
            return name
    labels = [p for p in host.split(".") if p not in ("www", "com", "co", "org", "net", "edu", "gov", "cn")]
    if not labels:
        return host
    name = labels[0]
    return name[0].upper() + name[1:] if name else host


def report_quality_score(title, url, snippet="", org=None):
    """Score how likely a search hit is a high-quality formal report.

    Higher is better. Callers keep only score >= MIN_QUALITY_SCORE and still
    enforce the 45-day recency window. This replaces the old "whitelist only"
    rule so credible reports from new sources are not missed.
    """
    text = (title + " " + snippet).lower()
    url_l = (url or "").lower()
    score = 0
    if org:                                                   # authoritative source
        score += 4
    if looks_like_report(title, url):                         # formal-report title / PDF
        score += 3
    if ".pdf" in url_l:                                       # direct PDF link
        score += 2
    host = _domain_of(url) or ""
    if any(h in host for h in RESEARCH_URL_HINTS):            # research-y domain
        score += 1
    if re.search(r"20\d{2}", title or ""):                    # dated report
        score += 1
    if snippet and len(snippet.strip()) >= 60:                # substantive excerpt
        score += 1
    if any(x in text for x in EXCLUDE_TITLE_KEYWORDS):        # obvious non-report
        score -= 100
    return score


def looks_like_report(title, url=""):
    """Heuristic: formal research report rather than a news item."""
    text = (title + " " + url).lower()
    if any(x in text for x in EXCLUDE_TITLE_KEYWORDS):
        return False
    if ".pdf" in text:
        return True
    return any(x in text for x in REPORT_TITLE_KEYWORDS)


def _ddg_real_url(href):
    """Turn a DuckDuckGo redirect link into the real target URL."""
    from urllib.parse import urlparse, parse_qs, unquote
    try:
        if "uddg=" in href:
            qs = parse_qs(urlparse(href).query)
            if "uddg" in qs:
                return unquote(qs["uddg"][0])
    except Exception:
        pass
    return "https:" + href if href.startswith("//") else href


def _bing_real_url(href):
    """Decode Bing's base64 redirect wrapper when present."""
    from urllib.parse import urlparse, parse_qs
    import base64
    try:
        qs = parse_qs(urlparse(href).query)
        if "u" in qs:
            raw = qs["u"][0]
            if raw.startswith("a1"):
                raw = raw[2:]
            raw += "=" * (-len(raw) % 4)
            return base64.b64decode(raw).decode("utf-8", "ignore")
    except Exception:
        pass
    return href


def _parse_search_page(html, engine, max_results):
    """Parse a search result page into (title, link, snippet) tuples."""
    soup = BeautifulSoup(html, "lxml")
    out = []
    if engine == "bing":
        for b in soup.select("li.b_algo")[:max_results]:
            a = b.select_one("h2 a")
            if not a:
                continue
            p = b.select_one(".b_caption p") or b.select_one("p")
            out.append((a.get_text(" ", strip=True), _bing_real_url(a.get("href", "")),
                        p.get_text(" ", strip=True) if p else ""))
    else:  # duckduckgo
        blocks = soup.select(".result") or soup.select(".web-result")
        for b in blocks[:max_results]:
            a = b.select_one(".result__a") or b.find("a", href=True)
            if not a:
                continue
            p = b.select_one(".result__snippet")
            out.append((a.get_text(" ", strip=True), _ddg_real_url(a.get("href", "")),
                        p.get_text(" ", strip=True) if p else ""))
    return out


def _search_once(keyword, engine, max_results=20):
    """Fetch one keyword from one engine; return raw (title, link, snippet) rows."""
    try:
        if engine == "bing":
            resp = requests.get("https://www.bing.com/search",
                                params={"q": keyword, "count": 20},
                                headers=HEADERS, timeout=30)
        else:
            resp = requests.post("https://html.duckduckgo.com/html/",
                                 data={"q": keyword}, headers=HEADERS, timeout=8)
        if resp.status_code != 200:
            print(f"  [{engine}] HTTP {resp.status_code} for '{keyword}'")
            return []
        return _parse_search_page(resp.text, engine, max_results)
    except Exception as e:
        print(f"  [{engine}] Error for '{keyword}': {e}")
        return []


def _search_date(text):
    """Extract a publish date from a search snippet or URL."""
    if not text:
        return None
    m = re.search(r"(20\d{2})[-/.年]\s*(\d{1,2})[-/.月]\s*(\d{1,2})", text)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2}),?\s+(20\d{2})\b",
                  text, re.I)
    if m:
        months = ["jan", "feb", "mar", "apr", "may", "jun",
                  "jul", "aug", "sep", "oct", "nov", "dec"]
        return f"{m.group(3)}-{months.index(m.group(1).lower()[:3]) + 1:02d}-{int(m.group(2)):02d}"
    m = re.search(r"(\d+)\s+(day|week|month)s?\s+ago", text, re.I)
    if m:
        unit = m.group(2).lower()
        mult = 30 if "month" in unit else 7 if "week" in unit else 1
        return (datetime.now() - timedelta(days=int(m.group(1)) * mult)).strftime("%Y-%m-%d")
    y = re.search(r"20\d{2}", text)
    if y and int(y.group()) >= 2025:
        return y.group() + "-01-01"  # year-only -> Jan 1 placeholder
    return None


def keyword_to_reports(keyword, max_results=20):
    """Search the web, keep only whitelisted authority reports with a date."""
    raw = _search_once(keyword, "duckduckgo", max_results)
    engine = "duckduckgo"
    if not raw:  # DDG blocked in some networks -> fall back to Bing
        raw = _search_once(keyword, "bing", max_results)
        engine = "bing"
    print(f"  [WebSearch:{engine}] '{keyword}' -> {len(raw)} raw results")

    reports, seen = [], set()
    for title, link, snippet in raw:
        if len(title) < 12 or not link:
            continue
        org = authority_for_report(link, title, snippet)
        # Quality-based judgement: whitelisted sources score high automatically,
        # but credible unlisted sources are accepted too if they look like a
        # formal report (see report_quality_score). Weibo reposts are exempt
        # from the formal-title heuristic (their titles are third-party written).
        quality = report_quality_score(title, link, snippet, org)
        if is_repost_source(org):
            quality = max(quality, MIN_QUALITY_SCORE)
        if quality < MIN_QUALITY_SCORE or link in seen:
            continue
        seen.add(link)
        date = _search_date(snippet + " " + link)
        if not date:
            continue
        # Keep only recent reports; stale items would pollute the timeline.
        # The 45-day window is unchanged — only the most recent reports.
        try:
            if (datetime.now() - datetime.strptime(date, "%Y-%m-%d")).days > DAYS_BACK:
                continue
        except ValueError:
            continue
        reports.append({
            "date": date,
            "topics": classify_topics(title, snippet),
            "title": title,
            "source": org or infer_source(link),
            "keywords": "",
            "takeaways": snippet[:300],
            "lang": detect_lang(title),
            "link": link,
        })
    return reports


def crawl_web_search_all():
    """Run every keyword through the web-search channel and flatten results."""
    found = []
    for kw in SEARCH_QUERIES:
        found.extend(keyword_to_reports(kw))
        time.sleep(2)  # be polite
    return found


def crawl_copilot_web_search():
    """Discover reports with Copilot CLI's built-in web_search / web_fetch.

    Uses the user's existing GitHub Copilot subscription — no third-party API key.
    Results are validated against the authority-domain whitelist and date window
    before being accepted, to guard against hallucinated links.
    """
    import subprocess
    import shutil

    if not shutil.which("copilot"):
        print("  [CopilotSearch] copilot CLI not installed, skipped")
        return []

    today = datetime.now().strftime("%Y-%m-%d")
    cutoff = (datetime.now() - timedelta(days=DAYS_BACK)).strftime("%Y-%m-%d")
    domains = ", ".join(sorted({d for d in AUTHORITY_DOMAINS}))
    wechat_sources = "; ".join(
        f"{name} (WeChat official account, URL contains __biz={biz})"
        for biz, name in WECHAT_BIZ_AUTHORS.items()
    )

    prompt = f"""You are an automotive industry research analyst. Today is {today}.

Use your web_search tool to find the LATEST automotive industry research reports published between {cutoff} and {today}.

Prioritise these authority sources (their official domains):
{domains}

IMPORTANT — source diversity: do NOT limit yourself to the list above. Accept high-quality formal research reports from ANY credible institution — think tanks, industry associations, banks, research houses, OEM/battery white papers, consultancies worldwide. Judge by report QUALITY: it must be a formal report (not news/press release/marketing), from an identifiable institution, with a real date and a REAL URL. Prefer authoritative sources but include credible new ones you discover.

Also accept reports from these WeChat official-account publishers (their article URLs contain the given __biz id):
{wechat_sources}
For 杰兰路/LandRoads, search terms include "杰兰路" and "LandRoads"; their reports cover NEV brand health, after-sales service capability, and critical-parts cost studies. Their article links are on mp.weixin.qq.com with __biz=MzI0MjY1OTExNw==.

Also accept detailed third-party reposts of 杰兰路/LandRoads reports on Weibo (weibo.com or weibo.cn) — articles by other accounts that faithfully reproduce a LandRoads report. Include them ONLY when the title or content clearly mentions "杰兰路" or "LandRoads"; ignore unrelated Weibo posts. Set their source to "杰兰路 (LandRoads)".

Focus topics: China automotive, new energy vehicles (NEV), batteries, auto exports/overseas, intelligent connected vehicles.

RULES:
- Only include reports you actually found via web_search with a REAL URL you have seen. Never invent or guess a URL.
- Only include reports published between {cutoff} and {today}. Drop older ones.
- Exclude news articles, press releases, monthly sales briefs and marketing content.
- Return at most 15 items, sorted by date descending.
- Output ONLY a strict JSON array, no markdown, no explanation. Each item:
{{"title":"...","source":"...","date":"YYYY-MM-DD","link":"https://...","takeaways":"<80 words, English: [Source] based on [data/method] finds [finding] and concludes [conclusion]>","takeaways_zh":"<中文摘要>","title_zh":"<中文标题>","keywords_zh":"<中文关键词;分号分隔>"}}"""

    try:
        result = subprocess.run(
            ["copilot", "-p", prompt, "-s", "--no-ask-user",
             "--allow-tool=web_search,web_fetch", "--output-format=json"],
            capture_output=True, text=True, timeout=300,
        )
    except Exception as e:
        print(f"  [CopilotSearch] Error: {e}")
        return []

    # Copilot CLI emits JSONL; take the last line that carries content.
    output = result.stdout.strip()
    content = ""
    for line in output.split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            candidate = obj.get("content") or obj.get("text") or ""
            if candidate:
                content = candidate
        except json.JSONDecodeError:
            content = line
    if not content:
        content = output

    content = content.strip()
    if content.startswith("```"):
        content = content.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    start, end = content.find("["), content.rfind("]") + 1
    if start < 0 or end <= start:
        print("  [CopilotSearch] No JSON array found in output")
        return []
    try:
        items = json.loads(content[start:end])
    except Exception as e:
        print(f"  [CopilotSearch] JSON parse failed: {e}")
        return []

    reports = []
    for it in items:
        if not isinstance(it, dict):
            continue
        link = str(it.get("link", "")).strip()
        title = str(it.get("title", "")).strip()
        # Quality-based check guards against hallucinated / low-quality URLs while
        # allowing credible sources beyond the whitelist. Source is resolved from
        # the whitelist, else inferred from the domain.
        ctx = str(it.get("takeaways", "")) + " " + str(it.get("title_zh", ""))
        org = authority_for_report(link, title, ctx)
        quality = report_quality_score(title, link, ctx, org)
        if is_repost_source(org):
            quality = max(quality, MIN_QUALITY_SCORE)
        if not link or not title or len(title) < 10 or quality < MIN_QUALITY_SCORE:
            continue
        if not org:
            org = infer_source(link)
        date = normalize_date(str(it.get("date", "")))
        if not date:
            continue
        try:
            if (datetime.now() - datetime.strptime(date, "%Y-%m-%d")).days > DAYS_BACK:
                continue
        except ValueError:
            continue
        reports.append({
            "date": date,
            "topics": classify_topics(title),
            "title": title,
            "title_zh": str(it.get("title_zh", "")),
            "source": str(it.get("source") or org),
            "keywords": "",
            "keywords_zh": str(it.get("keywords_zh", "")),
            "takeaways": str(it.get("takeaways", "")),
            "takeaways_zh": str(it.get("takeaways_zh", "")),
            "lang": detect_lang(title),
            "link": link,
        })
    return reports


# Authority institution publication pages, crawled as a stable supplement.
AUTHORITY_SEED_URLS = [
    ("BCG", "https://www.bcg.com/publications"),
    ("Bain & Company", "https://www.bain.com/insights/"),
    ("PwC", "https://www.pwc.com/gx/en/industries/automotive.html"),
    ("EY", "https://www.ey.com/en_gl/industries/automotive"),
    ("KPMG", "https://kpmg.com/xx/en/our-insights/automotive.html"),
    ("Accenture", "https://www.accenture.com/us-en/industries/automotive-index"),
    ("AlixPartners", "https://www.alixpartners.com/en/insights/"),
    ("Oliver Wyman", "https://www.oliverwyman.com/our-expertise/insights.html"),
    ("Goldman Sachs", "https://www.goldmansachs.com/insights/"),
    ("JPMorgan Chase", "https://www.jpmorgan.com/insights"),
    ("Morgan Stanley", "https://www.morganstanley.com/ideas"),
    ("UBS", "https://www.ubs.com/global/en/wealthmanagement/insights.html"),
    ("S&P Global Mobility", "https://www.spglobal.com/mobility/en/research-analysis.html"),
    ("J.D. Power", "https://www.jdpower.com/automotive/research"),
    ("SNE Research", "https://www.sneresearch.com/en/report/"),
    ("IEA", "https://www.iea.org/reports"),
]

AUTO_RELEVANCE = [
    "auto", "vehicle", "car", "ev", "electric", "battery", "mobility",
    "china", "automotive", "汽车", "新能源", "电池", "出行", "整车",
]


def crawl_authority_seed(name, seed_url):
    """Generic crawl of one authority institution's publications/insights page."""
    reports = []
    try:
        resp = requests.get(seed_url, headers=HEADERS, timeout=30)
        if resp.status_code != 200:
            print(f"  [{name}] HTTP {resp.status_code}")
            return reports
        soup = BeautifulSoup(resp.text, "lxml")
        cards = soup.select(
            "article, [class*='card'], [class*='insight'], "
            "[class*='publication'], [class*='result'], li"
        )
        seen = set()
        for card in cards[:40]:
            a = card.find("a", href=True)
            if not a:
                continue
            link = urljoin(seed_url, a["href"])
            if link in seen:
                continue
            seen.add(link)
            title = a.get_text(" ", strip=True)
            if len(title) < 15 or not looks_like_report(title, link):
                continue
            if not any(kw in title.lower() for kw in AUTO_RELEVANCE):
                continue

            date_text = ""
            t = card.find("time")
            if t:
                date_text = t.get("datetime", t.get_text(strip=True))
            if not date_text:
                m = re.search(r"(20\d{2}[-/]\d{2}[-/]\d{2})", str(card))
                if m:
                    date_text = m.group(1)
            date = normalize_date(date_text)
            if not date:
                continue

            reports.append({
                "date": date,
                "topics": classify_topics(title),
                "title": title,
                "source": name,
                "keywords": "",
                "takeaways": "",
                "lang": detect_lang(title),
                "link": link,
            })
    except Exception as e:
        print(f"  [{name}] Error: {e}")
    return reports


# ---------------------------------------------------------------------------
# Merge logic
# ---------------------------------------------------------------------------

def load_existing():
    """Load existing reports.json if it exists."""
    if os.path.exists(REPORTS_FILE):
        try:
            with open(REPORTS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            pass
    return []


def merge_reports(existing, new_reports):
    """Merge new reports into existing data.
    
    - Deduplicates by link URL
    - Preserves manually-edited takeaways for existing reports
    - Only adds genuinely new reports
    """
    existing_links = {r.get("link", "") for r in existing}
    added = 0

    for nr in new_reports:
        link = nr.get("link", "")
        if not link or link in existing_links:
            continue
        existing.append(nr)
        existing_links.add(link)
        added += 1

    # Sort by date descending
    existing.sort(key=lambda r: r.get("date", ""), reverse=True)
    return existing, added


# ---------------------------------------------------------------------------
# AI Key Findings summarization (free OpenAI-compatible LLM API)
# ---------------------------------------------------------------------------

def _ai_provider_config():
    """Resolve the selected free AI provider from environment variables.

    Returns (provider_name, config_dict) or (None, None) if not configured /
    no API key present. Providers are OpenAI-compatible so one code path fits.
    """
    # Fall back to siliconflow when unset OR empty. GitHub injects an empty
    # string (not the default) when a repo Variable is left blank, so using
    # `or` here prevents an accidental "Unknown AI_PROVIDER" skip.
    provider = (os.getenv("AI_PROVIDER") or "siliconflow").strip().lower()
    cfg = AI_PROVIDERS.get(provider)
    if not cfg:
        print(f"  [AI] Unknown AI_PROVIDER '{provider}', skipping")
        return None, None
    key = os.getenv(cfg["key_env"], "").strip()
    if not key:
        print(f"  [AI] {cfg['key_env']} not set, skipping AI summarization")
        return None, None
    return provider, cfg


def ai_enabled():
    """Whether at least one free AI provider is configured with a key."""
    return _ai_provider_config()[0] is not None


def _call_llm(cfg, prompt, max_tokens=700, timeout=90):
    """Call an OpenAI-compatible chat completions endpoint. Returns text or None."""
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    key = os.getenv(cfg["key_env"], "").strip()
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": cfg["model"],
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
        "max_tokens": max_tokens,
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
    data = resp.json()
    return data["choices"][0]["message"]["content"]


# --- Bilingual purity helpers -------------------------------------------------
# These guard against the "mixed EN/ZH" bug at the SOURCE, so every future
# auto-update stays clean. English fields may not contain CJK; Chinese fields
# may not contain stray Latin sentences, emails or URLs (standard acronyms and
# product model names such as AI / BEV / GWh / FSD / GPT-6.3 are allowed).
_ALLOWED_LATIN_IN_ZH = {
    "AI", "BEV", "PHEV", "HEV", "EV", "GWh", "TWh", "kWh", "MW", "GW", "Wh", "G",
    "FSD", "ADAS", "OTA", "SUV", "MPV", "GPT-6.3", "GPT", "Astra", "Robotaxi",
    "BBU", "SW", "IAA", "SOP", "NSS", "MOT", "5G", "6G", "R&D", "ESG", "EHS",
    "OEM", "ICCT", "SNE", "Research", "LP", "Information", "CCS", "V2G",
}
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_EMAIL_URL_RE = re.compile(r"[\w.+-]+@[\w.-]+\.\w+|https?://\S+|www\.\S+")


def _clean_en(text):
    """Remove any CJK characters/emails from an English field."""
    s = str(text or "")
    s = _EMAIL_URL_RE.sub("", s)
    # Drop Chinese characters and surrounding punctuation fragments.
    s = _CJK_RE.sub("", s)
    s = re.sub(r"[，。；：、“”‘’（）《》]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _clean_zh(text):
    """Remove emails/URLs from a Chinese field; strip stray lone Latin words."""
    s = str(text or "")
    s = _EMAIL_URL_RE.sub("", s)
    # Remove Latin tokens that are not whitelisted acronyms/models.
    def keep(m):
        return m.group(0) if m.group(0) in _ALLOWED_LATIN_IN_ZH else ""
    s = re.sub(r"[A-Za-z][A-Za-z0-9.\-]*", keep, s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s.strip()


def sanitize_bilingual(report):
    """Enforce language purity on all bilingual fields of a report."""
    for en_field in ("title", "keywords", "takeaways"):
        if report.get(en_field):
            report[en_field] = _clean_en(report[en_field])
    for zh_field in ("title_zh", "keywords_zh", "takeaways_zh"):
        if report.get(zh_field):
            report[zh_field] = _clean_zh(report[zh_field])


def ai_generate_takeaways(report):
    """Generate bilingual Key Findings via a free LLM API.

    Picks the provider from AI_PROVIDER (groq / gemini / siliconflow /
    openrouter) and its matching API key. Generates a pure-English title (when
    missing), English takeaways, and pure-Chinese title_zh/takeaways_zh/
    keywords_zh. Enforces language purity before writing back. Returns True on
    success. No paid key / Copilot subscription needed.
    """
    provider, cfg = _ai_provider_config()
    if not cfg:
        return False

    title = report.get("title", "") or report.get("title_zh", "")
    source = report.get("source", "")
    keywords = report.get("keywords", "") or report.get("keywords_zh", "")
    link = report.get("link", "")
    need_en_title = not report.get("title", "").strip()

    # Try to fetch report page for more context (best effort, short timeout)
    page_text = ""
    try:
        if link and link.startswith("http"):
            resp = requests.get(link, headers=HEADERS, timeout=12)
            if resp.status_code == 200:
                soup = BeautifulSoup(resp.text, "lxml")
                meta_desc = soup.find("meta", attrs={"name": "description"})
                if meta_desc and meta_desc.get("content"):
                    page_text = meta_desc["content"][:600]
                if not page_text:
                    paragraphs = soup.find_all("p")[:6]
                    page_text = " ".join(p.get_text(strip=True) for p in paragraphs)[:600]
    except Exception:
        pass

    prompt = f"""You are a senior automotive industry research analyst. Write a concise Key Findings summary for the report below.

Title: {title}
Source / Institution: {source}
Keywords: {keywords}
Report page excerpt: {page_text}

STRICT BILINGUAL RULES (violating these is not acceptable):
- `title` MUST be pure English with ZERO Chinese characters. If the given title is Chinese, translate it into a natural English research-report title.
- `takeaways` MUST be pure English, under 80 words, ZERO Chinese characters. Structure: "[Institution] based on [data/methodology] finds that [specific finding] and concludes that [conclusion]." Focus on the CONCLUSION and concrete numbers.
- `title_zh` MUST be pure Simplified Chinese, ZERO English sentences.
- `takeaways_zh` MUST be natural Simplified Chinese, ZERO English sentences. Use Chinese institution names (ICCT→国际清洁交通委员会, SNE Research→韩国SNE Research, Roland Berger→罗兰贝格, Deloitte→德勤, McKinsey→麦肯锡). NEVER include any email address or URL.
- `keywords` MUST be pure English; `keywords_zh` MUST be pure Chinese. Well-known acronyms/model names (AI, BEV, GWh, FSD, ADAS, GPT-6.3) may be kept in Chinese text.
- No stock picks, no investment recommendations, no target prices, no fabricated data. If the excerpt is empty, infer conservatively from the title only.

Return ONLY a strict JSON object (no markdown, no explanation) with these keys:
{{"title":"<pure English title>", "takeaways":"<pure English, <80 words>", "takeaways_zh":"<纯中文摘要>", "title_zh":"<纯中文标题>", "keywords":"<English keywords; separated by ;>", "keywords_zh":"<中文关键词;分号分隔>"}}"""

    try:
        content = _call_llm(cfg, prompt)
        if not content:
            return False
        content = content.strip()
        if content.startswith("```"):
            content = content.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        json_start = content.find("{")
        if json_start < 0:
            print(f"    AI output had no JSON object: {content[:120]}")
            return False
        # raw_decode stops at the end of the FIRST complete JSON object and
        # ignores any trailing text/reasoning the model may append. Using
        # rfind('}') here instead would swallow that trailing text and raise
        # "Extra data", silently dropping the summary.
        parsed, _ = json.JSONDecoder().raw_decode(content[json_start:])
        got = False
        # English fields: write back via _clean_en so no CJK can ever leak in.
        for field in ("title", "takeaways", "keywords"):
            val = parsed.get(field)
            if val and str(val).strip():
                cleaned = _clean_en(val)
                if cleaned:
                    report[field] = cleaned
                    got = True
        # Chinese fields: write back via _clean_zh to strip emails/URLs/stray Latin.
        for field in ("takeaways_zh", "title_zh", "keywords_zh"):
            val = parsed.get(field)
            if val and str(val).strip():
                cleaned = _clean_zh(val)
                if cleaned:
                    report[field] = cleaned
                    got = True
        # Final safety sweep on every bilingual field.
        sanitize_bilingual(report)
        # If English title was requested but the model failed to produce one,
        # fall back to a plain transliteration-safe placeholder from source.
        if need_en_title and not report.get("title", "").strip():
            report["title"] = _clean_en(report.get("title_zh", "")) or source
        return got
    except Exception as e:
        print(f"    AI error ({provider}/{cfg.get('model')}): {e}")
        return False


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print("=" * 60)
    print("Automotive Report Crawler")
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    existing = load_existing()
    print(f"\nExisting reports: {len(existing)}")

    all_new = []
    sources = [
        ("East Money", crawl_eastmoney),
        ("ICCT", crawl_icct),
        ("McKinsey", crawl_mckinsey),
        ("Roland Berger", crawl_roland_berger),
        ("ACEA", crawl_acea),
        ("CAAM", crawl_caam),
        ("Deloitte", crawl_deloitte),
    ]

    print(f"\nCrawling {len(sources)} sources (last {DAYS_BACK} days)...\n")
    for name, crawler in sources:
        print(f"[{name}]")
        try:
            new_reports = crawler()
            all_new.extend(new_reports)
            print(f"  -> {len(new_reports)} reports found\n")
        except Exception as e:
            print(f"  -> Error: {e}\n")
        time.sleep(2)  # be polite between sources

    # Optional discovery: Copilot CLI web search, only if a subscription-backed
    # CLI is actually installed. Silently skipped otherwise (no CLI in Actions).
    import shutil as _shutil
    if _shutil.which("copilot"):
        print("\n[Copilot Web Search] Copilot CLI found, discovering authority reports...\n")
        copilot_found = crawl_copilot_web_search()
        print(f"  -> {len(copilot_found)} authority reports discovered by Copilot\n")
        all_new.extend(copilot_found)
    else:
        print("\n[Copilot Web Search] Skipped (CLI not installed) — East Money API is primary.\n")

    # Supplement: public search engines. These are best-effort only — Bing HTML
    # parsing and DuckDuckGo are frequently blocked/throttled, so failures here
    # do not affect the reliable East Money + authority-seed channels.
    print("\n[Web Search] Best-effort web search via DuckDuckGo / Bing...\n")
    web_found = crawl_web_search_all()
    print(f"  -> {len(web_found)} authority reports discovered\n")
    all_new.extend(web_found)

    # Authority institutions' own publication pages (stable supplement)
    print("\n[Authority Seeds] Crawling authority publication pages...\n")
    seed_count = 0
    for name, seed_url in AUTHORITY_SEED_URLS:
        found = crawl_authority_seed(name, seed_url)
        seed_count += len(found)
        all_new.extend(found)
        print(f"  [{name}] -> {len(found)} reports")
        time.sleep(2)
    print(f"  -> {seed_count} authority reports from publication pages\n")

    print(f"Total new reports found: {len(all_new)}")

    merged, added = merge_reports(existing, all_new)
    print(f"New reports added after dedup: {added}")
    print(f"Total reports after merge: {len(merged)}")

    # AI generate bilingual Key Findings via a free OpenAI-compatible LLM API.
    # Provider + key come from env vars (AI_PROVIDER, <PROVIDER>_API_KEY).
    provider, cfg = _ai_provider_config()
    if cfg:
        print(f"\n[AI] Using free API provider '{provider}' ({cfg['model']}) to fill Key Findings...")
        ai_count = 0
        for r in merged:
            # Fill reports missing English fields OR Chinese fields OR a pure-English
            # title (Chinese-source reports are stored with empty `title` on purpose).
            needs_bilingual = (
                not r.get("takeaways", "").strip()
                or not r.get("takeaways_zh", "").strip()
                or not r.get("title", "").strip()
            )
            if needs_bilingual:
                label = r.get("title", "") or r.get("title_zh", "?")
                print(f"  AI: {str(label)[:50]}...")
                if ai_generate_takeaways(r):
                    ai_count += 1
                    print(f"    -> OK")
                time.sleep(1)
        # Always run the purity sweep, even for reports that skip the AI call.
        for r in merged:
            sanitize_bilingual(r)
        print(f"[AI] Generated takeaways for {ai_count} reports")
    else:
        print("\n[AI] No free AI provider configured. New reports will have empty Key Findings.")
        print("     Set AI_PROVIDER and one of GROQ_API_KEY / GEMINI_API_KEY /")
        print("     SILICONFLOW_API_KEY / OPENROUTER_API_KEY in GitHub Secrets to enable.")

    with open(REPORTS_FILE, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    print(f"\nSaved to {REPORTS_FILE}")

    # Write a small metadata file so the front-end can show data freshness:
    # last_checked updates on every run; last_updated only when new reports land.
    meta_file = os.path.join(os.path.dirname(REPORTS_FILE), "meta.json")
    meta = {}
    if os.path.exists(meta_file):
        try:
            with open(meta_file, "r", encoding="utf-8") as mf:
                meta = json.load(mf)
        except (json.JSONDecodeError, IOError):
            meta = {}
    now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    meta["last_checked"] = now_iso
    if added > 0:
        meta["last_updated"] = now_iso
    meta.setdefault("last_updated", now_iso)
    meta["report_count"] = len(merged)
    with open(meta_file, "w", encoding="utf-8") as mf:
        json.dump(meta, mf, ensure_ascii=False, indent=2)
    print(f"Saved metadata to {meta_file} (last_checked={now_iso}, added={added})")
    print("Done.")


if __name__ == "__main__":
    main()
