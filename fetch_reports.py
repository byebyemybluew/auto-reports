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
    """Crawl East Money (东方财富) for Chinese securities auto industry reports."""
    reports = []
    today = datetime.now()
    begin = (today - timedelta(days=DAYS_BACK)).strftime("%Y-%m-%d")
    end = today.strftime("%Y-%m-%d")

    # East Money report API - auto industry (industryCode=370000)
    url = "https://reportapi.eastmoney.com/report/list"
    params = {
        "industryCode": "370000",
        "pageSize": 50,
        "pageNo": 1,
        "beginTime": begin,
        "endTime": end,
        "sortTypes": -1,
        "sortFields": "publishDate",
        "fields": "",
        "p": 1,
        "pageNum": 1,
    }

    try:
        resp = requests.get(url, params=params, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        items = data.get("data") or []
        print(f"  [East Money] Found {len(items)} reports")

        for item in items:
            title = item.get("title", "").replace("<b>", "").replace("</b>", "")
            if not title:
                continue
            org_name = item.get("orgSName", item.get("researcher", "Unknown"))
            publish_date = item.get("publishDate", "")
            if publish_date:
                publish_date = publish_date[:10]
            info_code = item.get("infoCode", "")
            pdf_url = item.get("pdfUrl", "")
            if pdf_url:
                link = pdf_url
            elif info_code:
                link = f"https://data.eastmoney.com/report/zw_research.jshtml?infocode={info_code}"
            else:
                continue

            # Filter for automotive relevance
            if not any(kw in title for kw in ["汽车", "新能源", "电池", "锂电", "智驾",
                                               "智能", "出海", "出口", "整车", "零部件",
                                               "auto", "vehicle", "EV", "battery"]):
                continue

            reports.append({
                "date": publish_date or today.strftime("%Y-%m-%d"),
                "topics": classify_topics(title),
                "title": title,
                "source": org_name,
                "keywords": "",
                "takeaways": "",
                "lang": "CN",
                "link": link,
            })
    except Exception as e:
        print(f"  [East Money] Error: {e}")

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

            # Filter for EV/automotive relevance
            if not any(kw in title.lower() for kw in ["ev", "electric", "vehicle", "battery",
                                                        "auto", "transport", "emission", "china"]):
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
                "title": title,
                "source": "CAAM (中汽协)",
                "keywords": "",
                "takeaways": "",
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

    print(f"Total new reports found: {len(all_new)}")

    merged, added = merge_reports(existing, all_new)
    print(f"New reports added after dedup: {added}")
    print(f"Total reports after merge: {len(merged)}")

    with open(REPORTS_FILE, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    print(f"\nSaved to {REPORTS_FILE}")
    print("Done.")


if __name__ == "__main__":
    main()
