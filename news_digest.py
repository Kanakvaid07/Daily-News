"""Daily news digest -> email. Runs on GitHub Actions, no laptop needed."""
import os, time, smtplib, html, calendar
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import feedparser, anthropic

# ============ CUSTOMISE HERE ============
HOURS_BACK = 26          # look-back window
MAX_ITEMS = 40           # headlines per section sent to the AI
MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
UA = "Mozilla/5.0 (compatible; DailyDigestBot/1.0)"

LENS = ("The reader is a VC investor at a seed / pre-seed fund in India. "
        "Where relevant, say why a story matters for early-stage founders or investors.")

# Reuters has no official RSS, so Google News RSS filtered to reuters.com is used.
GN = "https://news.google.com/rss/search?hl=en-IN&gl=IN&ceid=IN:en&q="

SECTIONS = {
  "Startups & VC": [
    "https://inc42.com/feed/",
    "https://www.startupjournal.in/feed/",
    GN + "site:reuters.com+(startup+OR+venture+OR+funding)+when:1d"],
  "AI": [
    "https://analyticsindiamag.com/feed/",
    "https://indiaai.gov.in/rss",
    "https://www.theneurondaily.com/feed"],
  "Finance & Markets": [
    "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "https://www.moneycontrol.com/rss/latestnews.xml",
    "https://www.business-standard.com/rss/home_page_top_stories.rss",
    "https://www.reddit.com/r/IndiaInvestments/top/.rss?t=day",
    GN + "site:reuters.com+business+India+when:1d"],
  "Indian Politics & Policy": [
    "https://www.thehindu.com/news/national/feeder/default.rss",
    "https://indianexpress.com/section/india/feed/",
    "https://indianexpress.com/section/explained/feed/",
    "https://theprint.in/feed/",
    "https://prsindia.org/rss"],
  "Global Geopolitics": [
    "https://www.orfonline.org/feed",
    GN + "site:reuters.com+world+when:1d"],
}
# ========================================

FAILED = []

def fetch(urls):
    cutoff = time.time() - HOURS_BACK * 3600
    seen, items = set(), []
    for u in urls:
        try:
            feed = feedparser.parse(u, agent=UA)
            n = len(feed.entries)
            print(f"{n:3d} entries  {u}")
            if n == 0:
                FAILED.append(u)
            for e in feed.entries:
                t = e.get("published_parsed") or e.get("updated_parsed")
                ts = calendar.timegm(t) if t else time.time()
                title = e.get("title", "").strip()
                if ts >= cutoff and title.lower() not in seen:
                    seen.add(title.lower())
                    items.append((ts, title, e.get("link", ""), e.get("summary", "")[:300]))
        except Exception as ex:
            print("feed failed", u, ex)
            FAILED.append(u)
    items.sort(reverse=True)
    return items[:MAX_ITEMS]

def summarise(client, section, items):
    if not items:
        return "<p><i>Nothing new.</i></p>"
    if client is None:  # fallback: plain headlines
        return "<ul>" + "".join(f'<li><a href="{l}">{html.escape(t)}</a></li>' for _, t, l, _ in items) + "</ul>"
    block = "\n".join(f"- {t} | {l} | {html.escape(s)}" for _, t, l, s in items)
    prompt = (f"{LENS}\nSection: {section}\nFrom the items below, pick the 5-7 most important "
              "stories. For each give a bold one-line headline, 1-2 sentence summary, and a "
              "'Why it matters' line. Output simple HTML only (<ul><li>), include the source link "
              "as <a href>. Do not invent facts beyond the items.\n\n" + block)
    r = client.messages.create(model=MODEL, max_tokens=1500,
                               messages=[{"role": "user", "content": prompt}])
    return r.content[0].text

def main():
    key = os.getenv("ANTHROPIC_API_KEY")
    client = anthropic.Anthropic(api_key=key) if key else None
    ist = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    body = f"<h2>Your Daily Briefing - {ist:%A, %d %b %Y}</h2>"
    for name, urls in SECTIONS.items():
        body += f"<h3>{name}</h3>{summarise(client, name, fetch(urls))}<hr>"
    if FAILED:
        body += ("<p style='color:#888;font-size:12px'>Feeds that returned nothing today "
                 "(check or replace the URL):<br>" + "<br>".join(html.escape(u) for u in FAILED) + "</p>")
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"Daily Briefing - {ist:%d %b %Y}"
    msg["From"], msg["To"] = os.environ["GMAIL_USER"], os.environ["TO_EMAIL"]
    msg.attach(MIMEText(body, "html"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(os.environ["GMAIL_USER"], os.environ["GMAIL_APP_PASSWORD"])
        s.send_message(msg)
    print("sent")

if __name__ == "__main__":
    main()
