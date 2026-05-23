"""
Project Email Insights
─────────────────────
Pipeline:
  1. Fetch ALL emails in range (metadata + snippet via Gmail API)
  2. Pre-filter with a keyword corpus — keep only project-related emails
  3. For each surviving email, fetch the full message body (plain-text parts)
  4. Send enriched emails to Gemini with a rich corpus prompt for fine-grained category
  5. Render results with per-category AI summaries (person-specific where possible)

Categories: UI / Frontend | Core Planning | Deployments | Bug Reports | Production Issues | Other
"""

import streamlit as st
from datetime import date, timedelta
import requests
import json
import re
import base64
import html as _html
import os
import google.generativeai as genai


def _ensure_genai():
    genai.configure(api_key="AIzaSyDms74bRq8kZqEHndHfviJBeVewCP0NzO8")
    model = genai.GenerativeModel("gemini-3.1-flash-lite")

def _get_gemini_model(model_name: str):
    _ensure_genai()
    return genai.GenerativeModel(model_name)

# ── category config ───────────────────────────────────────────────────────────
PROJECT_CATEGORIES = {
    "UI / Frontend":     {"icon": "🖥️", "color": "#4caffe",  "border": "rgba(76,175,255,0.4)"},
    "Core Planning":     {"icon": "📐", "color": "#c77cff",  "border": "rgba(156,89,190,0.4)"},
    "Deployments":       {"icon": "🚀", "color": "#ffb74d",  "border": "rgba(255,152,0,0.4)"},
    "Bug Reports":       {"icon": "🐛", "color": "#ff9999",  "border": "rgba(255,87,87,0.4)"},
    "Production Issues": {"icon": "🔥", "color": "#ff6b6b",  "border": "rgba(220,60,60,0.5)"},
    "Other":             {"icon": "📂", "color": "#c0c0c0",  "border": "rgba(158,158,158,0.4)"},
}

# ─────────────────────────────────────────────────────────────────────────────
# CORPUS — keyword sets for the pre-filter step
# Wide net: false positives are fine; Gemini handles fine-grained classification.
# ─────────────────────────────────────────────────────────────────────────────
_UI_FRONTEND_CORPUS = {
    "ui", "ux", "frontend", "front-end", "front end", "design", "figma", "sketch",
    "wireframe", "mockup", "prototype", "react", "angular", "vue", "svelte", "nextjs",
    "next.js", "typescript", "javascript", "css", "scss", "sass", "tailwind", "bootstrap",
    "html", "component", "screen", "layout", "responsive", "pixel", "color palette",
    "typography", "font", "icon", "animation", "transition", "accessibility", "a11y",
    "aria", "storybook", "chromatic", "playwright", "cypress", "e2e", "snapshot",
    "theme", "dark mode", "light mode", "design system", "style guide", "brand",
    "navigation", "navbar", "sidebar", "modal", "dialog", "drawer", "tooltip",
    "button", "form", "input", "dropdown", "table", "chart", "dashboard widget",
    "landing page", "onboarding", "user story", "persona", "usability",
}

_CORE_PLANNING_CORPUS = {
    "sprint", "scrum", "standup", "stand-up", "retrospective", "retro", "grooming",
    "backlog", "epic", "story points", "jira", "linear", "trello", "asana",
    "roadmap", "milestone", "kickoff", "kick-off", "planning", "estimation",
    "velocity", "capacity", "okr", "kpi", "requirement", "scope", "deliverable",
    "acceptance criteria", "definition of done", "release plan",
    "architecture", "rfc", "adr", "design doc", "tech spec", "proposal",
    "stakeholder", "product owner", "tech lead", "engineering manager",
    "timeline", "deadline", "blockers", "dependency", "risk",
    "api design", "database schema", "data model", "microservice",
    "monolith", "service", "module", "platform", "integration",
}

_DEPLOYMENTS_CORPUS = {
    "deploy", "deployment", "release", "rollout", "ship", "launch", "go-live", "go live",
    "build", "ci/cd", "github actions", "jenkins", "circleci", "gitlab ci",
    "pipeline", "artifact", "docker", "container", "kubernetes", "k8s", "helm",
    "terraform", "aws", "gcp", "azure", "vercel", "netlify", "heroku",
    "version", "tag", "hotfix", "patch", "semver", "changelog", "release notes",
    "rollback", "canary", "blue-green", "feature flag", "feature toggle",
    "staging", "environment", "migration", "db migration", "schema migration",
    "smoke test", "post-deploy", "deployed", "released",
}

_BUG_REPORTS_CORPUS = {
    "bug", "defect", "issue", "error", "exception", "crash", "fail", "failure",
    "broken", "fix", "hotfix", "regression", "flaky", "intermittent",
    "repro", "steps to reproduce", "stack trace", "traceback",
    "null pointer", "undefined", "memory leak",
    "sentry", "datadog", "bugsnag", "pagerduty",
    "qa", "quality assurance", "test failure", "unit test", "integration test",
    "assertion", "snapshot mismatch", "severity", "priority",
    "p1", "p2", "blocker", "workaround", "known issue",
    "performance degradation", "slow api", "timeout", "latency",
}

_PRODUCTION_ISSUES_CORPUS = {
    "production", "prod", "outage", "incident", "down", "degraded", "unavailable",
    "service disruption", "p0", "sev0", "sev1", "critical", "urgent",
    "on-call", "oncall", "escalation", "opsgenie", "alert fired",
    "alarm", "monitoring", "health check", "status page", "postmortem",
    "root cause", "rca", "blameless", "action items",
    "cpu spike", "memory spike", "disk full", "database down", "redis down",
    "kafka lag", "queue backup", "error rate", "http 500", "http 503",
    "gateway timeout", "dns failure", "ssl expiry", "certificate expired",
    "ddos", "data loss", "rollback initiated", "emergency deploy",
    "customer impact", "user affected", "revenue impact", "sla breach", "uptime",
}

# Union used for the initial fast filter
_PROJECT_CORPUS: set[str] = (
    _UI_FRONTEND_CORPUS
    | _CORE_PLANNING_CORPUS
    | _DEPLOYMENTS_CORPUS
    | _BUG_REPORTS_CORPUS
    | _PRODUCTION_ISSUES_CORPUS
)

GENERAL_EMAIL_SIGNALS = ["transport", "adp", "townhall", "devcon"]

# ─────────────────────────────────────────────────────────────────────────────
# CSS
# ─────────────────────────────────────────────────────────────────────────────
PAGE_CSS = """
<style>
.pi-header { animation: fadeDown 0.5s ease both; }
@keyframes fadeDown { from{opacity:0;transform:translateY(-8px)} to{opacity:1;transform:translateY(0)} }
@keyframes cardFadeIn { from{opacity:0;transform:translateY(8px)} to{opacity:1;transform:translateY(0)} }

.pi-back-btn .stButton > button {
    background: rgba(100,160,255,0.1) !important;
    border: 1px solid rgba(100,160,255,0.3) !important;
    border-radius: 10px !important;
    color: rgba(160,200,255,0.9) !important;
    font-size: 12px !important;
    padding: 8px 16px !important;
}
.pi-back-btn .stButton > button:hover {
    background: rgba(100,160,255,0.2) !important;
    color: #fff !important;
}
[data-testid="stDateInput"] label p {
    font-size:11px!important; font-weight:700!important; letter-spacing:1.4px!important;
    text-transform:uppercase!important; color:rgba(160,200,255,0.8)!important; margin-bottom:8px!important;
}
[data-testid="stDateInput"] input {
    background:rgba(8,20,60,0.9)!important; border:1.5px solid rgba(100,160,255,0.45)!important;
    border-radius:12px!important; color:#ffffff!important; font-family:'Sora',sans-serif!important;
    font-size:15px!important; font-weight:600!important; padding:11px 16px!important;
}
[data-testid="stDateInput"] input:focus {
    border-color:#4285f4!important; box-shadow:0 0 0 3px rgba(66,133,244,0.2)!important; outline:none!important;
}
.pi-analyze-btn .stButton > button {
    background: linear-gradient(135deg, #1a4fc4, #2d5be3) !important;
    border: none !important; color: #fff !important; font-weight: 700 !important;
    border-radius: 12px !important; font-size: 13px !important;
    box-shadow: 0 4px 18px rgba(30,80,220,0.4) !important;
}
.pi-analyze-btn .stButton > button:hover {
    background: linear-gradient(135deg, #2060d8, #3868f0) !important;
    box-shadow: 0 6px 24px rgba(30,80,220,0.55) !important;
    transform: translateY(-2px) !important;
}
</style>
"""

# ─────────────────────────────────────────────────────────────────────────────
# STEP 1 — fetch email list (metadata + snippet)
# ─────────────────────────────────────────────────────────────────────────────
def _fetch_email_list(access_token: str, from_date: date, to_date: date) -> list[dict]:
    if not access_token:
        return []
    try:
        after   = from_date.strftime("%Y/%m/%d")
        before  = (to_date + timedelta(days=1)).strftime("%Y/%m/%d")
        headers = {"Authorization": f"Bearer {access_token}"}
        query   = f"after:{after} before:{before}"

        resp = requests.get(
            "https://www.googleapis.com/gmail/v1/users/me/messages",
            params={"q": query, "maxResults": 100},
            headers=headers, timeout=15,
        )
        if resp.status_code != 200:
            st.error(f"Gmail list error {resp.status_code}: {resp.text[:200]}")
            return []

        messages = resp.json().get("messages", [])
        if not messages:
            return []

        emails = []
        for msg in messages:
            mr = requests.get(
                f"https://www.googleapis.com/gmail/v1/users/me/messages/{msg['id']}",
                headers=headers,
                params={
                    "format": "metadata",
                    "metadataHeaders": ["Subject", "From", "Date"],
                },
                timeout=10,
            )
            if mr.status_code == 200:
                d    = mr.json()
                hdrs = d.get("payload", {}).get("headers", [])
                emails.append({
                    "id":      msg["id"],
                    "subject": next((h["value"] for h in hdrs if h["name"] == "Subject"), ""),
                    "from":    next((h["value"] for h in hdrs if h["name"] == "From"),    "Unknown"),
                    "date":    next((h["value"] for h in hdrs if h["name"] == "Date"),    ""),
                    "snippet": d.get("snippet", ""),
                    "body":    "",
                })
        return emails

    except Exception as e:
        st.error(f"Error fetching emails: {e}")
        return []


# ─────────────────────────────────────────────────────────────────────────────
# STEP 2 — corpus-based pre-filter
# ─────────────────────────────────────────────────────────────────────────────
def _is_project_email(email: dict) -> bool:
    """
    Returns True if the email appears project/engineering-related.
    Uses the combined keyword corpus + regex patterns.
    """
    text = (
        (email.get("subject") or "") + " " + (email.get("snippet") or "")
    ).lower()

    # Direct keyword match
    for kw in _PROJECT_CORPUS:
        if kw in text:
            return True

    # Regex pattern signals
    patterns = [
        r"\bpr\s*#?\d+\b",                          # PR #123
        r"\bissue\s*#?\d+\b",                        # issue #456
        r"\bticket\s*#?\d+\b",                       # ticket #789
        r"\bv\d+\.\d+",                              # v2.3
        r"\[(bug|fix|feat|chore|refactor|test|ci|build|style|perf)\b",  # commit types
        r"\b(merged|approved|closed|opened)\b.{0,40}\b(pr|pull request|merge request)\b",
        r"\bstatus[:\s]+(pass|fail|success|error|blocked)",
        r"\beta\b",                                  # ETA
        r"\baction\s+item",
        r"\b(hotfix|rollback|incident)\b",
    ]
    for pat in patterns:
        if re.search(pat, text, re.IGNORECASE):
            return True

    return False


def _is_general_email(email: dict) -> bool:
    """Returns True for general workplace emails that should not be shown in the project view."""
    text = (
        (email.get("subject") or "") + " " +
        (email.get("snippet") or "") + " " +
        (email.get("body") or "")
    ).lower()
    return any(signal in text for signal in GENERAL_EMAIL_SIGNALS)


# ─────────────────────────────────────────────────────────────────────────────
# STEP 3 — fetch full body for a single email
# ─────────────────────────────────────────────────────────────────────────────
def _fetch_body(access_token: str, msg_id: str) -> str:
    """Fetch full message and extract first 600 chars of plain-text body."""
    try:
        resp = requests.get(
            f"https://www.googleapis.com/gmail/v1/users/me/messages/{msg_id}",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"format": "full"},
            timeout=12,
        )
        if resp.status_code != 200:
            return ""

        def _extract(payload: dict) -> str:
            mime = payload.get("mimeType", "")
            data = payload.get("body", {}).get("data", "")
            if mime == "text/plain" and data:
                try:
                    return base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="ignore").strip()
                except Exception:
                    return ""
            for part in payload.get("parts", []):
                result = _extract(part)
                if result:
                    return result
            return ""

        return _extract(resp.json().get("payload", {}))[:600]

    except Exception:
        return ""



# ─────────────────────────────────────────────────────────────────────────────
# STEP 4 — Gemini classification
# ─────────────────────────────────────────────────────────────────────────────
def _categorize_with_gemini(emails: list[dict]) -> dict:
    if not emails:
        return {k: [] for k in PROJECT_CATEGORIES}

    BATCH = 30  # smaller batches = more reliable Gemini output
    result = {k: [] for k in PROJECT_CATEGORIES}
    seen: set[int] = set()

    for batch_start in range(0, len(emails), BATCH):
        batch = emails[batch_start: batch_start + BATCH]

        email_block = ""
        for local_i, e in enumerate(batch, 1):
            body = (e.get("body") or e.get("snippet") or "")[:800]
            email_block += (
                f"EMAIL {local_i}:\n"
                f"Subject: {e.get('subject', '(no subject)')}\n"
                f"From: {e.get('from', '')}\n"
                f"Body: {body}\n"
                f"---\n"
            )

        prompt = f"""You are classifying workplace emails for a software engineering team.

Read each email carefully — subject AND body — then put its number into the right category.

CATEGORIES:
- "UI / Frontend": UI bugs, UX review, design tasks, frontend code, Figma, wireframes, CSS, React, mobile layout, navigation issues, button/form problems, design system, ticket IDs like [UI-xxx], priority lists for interface tasks, sprint assignments for screens or components
- "Core Planning": sprint planning, standup, retro, roadmap, milestone, kickoff, backlog, architecture review, tech spec, RFC, task assignments, team coordination, Jira/Linear updates, capacity planning, blockers, deadlines
- "Deployments": deploy, release, rollout, CI/CD, build pipeline, Docker, Kubernetes, staging push, hotfix release, changelog, version tag, feature flag, migration, smoke test
- "Bug Reports": bug report, defect, error, crash, test failure, regression, repro steps, stack trace, Sentry alert, QA finding, P1/P2 severity
- "Production Issues": live outage, incident, production down, on-call alert, PagerDuty, postmortem, RCA, customer impact, SLA breach, emergency deploy
- "Other": any other work/professional email that doesn't fit above categories

RULES:
- Read the full body, not just the subject line
- "Hi Team, Following up on UI planning / interface issues / design review" → "UI / Frontend"
- "Sprint planning / retrospective / standup / task assignment" → "Core Planning"  
- Every work/professional email MUST go into one category
- Personal emails, newsletters, promotions → exclude (omit from all lists)
- Return the email number (1, 2, 3...) in the correct list

EMAILS TO CLASSIFY:
{email_block}

Return ONLY this JSON (no markdown, no explanation):
{{"UI / Frontend": [], "Core Planning": [], "Deployments": [], "Bug Reports": [], "Production Issues": [], "Other": []}}

Fill in the email numbers. Every work email must appear in exactly one list."""

        try:
            resp = _get_gemini_model("gemini-2.0-flash").generate_content(
                contents=prompt
            )
            text = resp.text.strip()
            # Strip any markdown fences
            if "```json" in text:
                text = text.split("```json")[1].split("```")[0].strip()
            elif "```" in text:
                text = text.split("```")[1].split("```")[0].strip()
            # Remove any trailing commas before } or ] which break JSON
            text = re.sub(r",\s*([\}\]])", r"\1", text)

            cats = json.loads(text)

            for cat, indices in cats.items():
                if cat not in result:
                    continue
                for local_idx in indices:
                    # Handle both int and string indices from Gemini
                    try:
                        local_idx = int(local_idx)
                    except (TypeError, ValueError):
                        continue
                    global_idx = batch_start + local_idx - 1  # convert to 0-based global
                    if 0 <= global_idx < len(emails) and global_idx not in seen:
                        em = emails[global_idx].copy()
                        em["category"] = cat
                        result[cat].append(em)
                        seen.add(global_idx)

        except json.JSONDecodeError as e:
            # Fallback: try to extract partial JSON
            st.warning(f"JSON parse error in batch {batch_start//BATCH + 1}: {e}")
        except Exception as e:
            st.warning(f"Gemini error (batch {batch_start//BATCH + 1}): {e}")

    # ── Fallback: any email still unseen gets keyword-classified locally ──────
    FALLBACK_RULES = [
        ("UI / Frontend",     re.compile(
            r"ui|ux|frontend|design|figma|wireframe|css|react|angular|vue|mobile|navigation|"
            r"button|component|layout|dashboard|widget|accessibility|a11y|\[ui-\d+\]|"
            r"interface|screen|responsive|theme|modal|form validation|style guide",
            re.IGNORECASE)),
        ("Core Planning",     re.compile(
            r"sprint|standup|stand-up|retro|retrospective|planning|roadmap|milestone|"
            r"kickoff|backlog|grooming|capacity|blocker|deadline|jira|linear|trello|"
            r"architecture|tech spec|rfc|task assign|follow.?up.*review|review.*follow",
            re.IGNORECASE)),
        ("Deployments",       re.compile(
            r"deploy|release|rollout|ci/cd|pipeline|build|docker|kubernetes|staging|"
            r"hotfix|changelog|feature flag|migration|smoke test|go.live",
            re.IGNORECASE)),
        ("Bug Reports",       re.compile(
            r"bug|defect|crash|error|exception|regression|repro|stack trace|sentry|"
            r"test fail|p1|p2|severity|broken|fix needed",
            re.IGNORECASE)),
        ("Production Issues", re.compile(
            r"outage|incident|production down|on.call|pagerduty|postmortem|rca|"
            r"sla breach|customer impact|p0|sev0|emergency",
            re.IGNORECASE)),
    ]

    for global_idx, em in enumerate(emails):
        if global_idx in seen:
            continue
        text_to_check = (
            (em.get("subject") or "") + " " +
            (em.get("body") or em.get("snippet") or "")
        )
        matched = False
        for cat, pattern in FALLBACK_RULES:
            if pattern.search(text_to_check):
                em_copy = em.copy()
                em_copy["category"] = cat
                result[cat].append(em_copy)
                seen.add(global_idx)
                matched = True
                break
        if not matched:
            # Put remaining work-looking emails in Other
            em_copy = em.copy()
            em_copy["category"] = "Other"
            result["Other"].append(em_copy)
            seen.add(global_idx)

    return result


# ─────────────────────────────────────────────────────────────────────────────
# STEP 5 — per-category summaries
# ─────────────────────────────────────────────────────────────────────────────
def _extract_name(from_field: str) -> str:
    m = re.match(r'^"?([^<"]+)"?\s*<', from_field)
    if m:
        return m.group(1).strip()
    if "@" in from_field:
        return from_field.split("@")[0].strip()
    return from_field.strip()


# ─────────────────────────────────────────────────────────────────────────────
# COMBINED SUMMARY — one single Gemini call across all categories
# ─────────────────────────────────────────────────────────────────────────────
def _generate_combined_summary(categorized: dict) -> str:
    """
    Build ONE summary across all classified emails — one Gemini call only.
    Groups by category, picks up to 6 emails per category for context.
    """
    sections = []
    total = 0
    for cat, mails in categorized.items():
        if not mails:
            continue
        total += len(mails)
        section = f"=== {cat} ({len(mails)} email{'s' if len(mails)!=1 else ''}) ===\n"
        for em in mails[:6]:
            subj = em.get("subject", "(no subject)")
            body = (em.get("body") or em.get("snippet") or "")[:250]
            sender = _extract_name(em.get("from", ""))
            section += f"- [{sender}] {subj}\n  {body}\n"
        sections.append(section)

    if not sections:
        return ""

    prompt = (
        f"You are summarising {total} workplace emails for a software engineering team.\n"
        "The emails are grouped by category below.\n\n"
        + "\n".join(sections)
        + "\n\nWrite a concise combined insights report with these sections:\n"
        "**Key Themes** — 2-3 bullet points on the main topics across all emails\n"
        "**Action Items** — bullet list of tasks, requests, or deadlines mentioned\n"
        "**Urgent / Blockers** — anything time-sensitive or blocking progress\n"
        "**People & Ownership** — who is driving what\n\n"
        "Use bullet points. Be direct and specific. Max 250 words total."
    )

    try:
        resp = _get_gemini_model("gemini-1.0-flash").generate_content(
            contents=prompt
        )
        return resp.text.strip()
    except Exception as e:
        return f"Could not generate summary: {e}"


def _summarize_project_category(cat: str, emails: list, viewer_email: str = "") -> str:
    if not emails:
        return ""

    sender_map: dict[str, list] = {}
    for e in emails[:30]:
        name = _extract_name(e.get("from", "Unknown"))
        sender_map.setdefault(name, []).append(e)

    prompt = (
        f"Summarise the following '{cat}' emails for a software engineering team.\n"
        "For each distinct sender, write 1-2 sentences describing what they communicated "
        "or what action they requested. Highlight urgency or blockers. "
        "Use bullet points per person. Keep total under 180 words.\n\n"
    )
    for name, mails in sender_map.items():
        prompt += f"Person: {name}\n"
        for m in mails[:4]:
            body_preview = (m.get("body") or m.get("snippet") or "")[:200]
            prompt += f"  Subject: {m.get('subject','')}\n  Content: {body_preview}\n"
        prompt += "\n"

    try:
        resp = _get_gemini_model("gemini-2.0-flash-lite").generate_content(
            contents=prompt
        )
        return resp.text.strip()
    except Exception:
        return "Could not generate summary."


# ─────────────────────────────────────────────────────────────────────────────
# MAIN RENDER
# ─────────────────────────────────────────────────────────────────────────────
def render_project_insights(access_token: str | None, user_info: dict):
    st.markdown(PAGE_CSS, unsafe_allow_html=True)
    viewer_email = user_info.get("email", "")

    # Back button
    st.markdown('<div class="pi-back-btn">', unsafe_allow_html=True)
    if st.button("← Back to Dashboard", key="pi_back"):
        st.session_state.pop("current_page", None)
        st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)

    st.markdown("""
    <div class="pi-header">
        <h1 style="font-size:24px;font-weight:800;color:#fff;margin:12px 0 6px 0;">
            📬 Project Email Insights
        </h1>
        <p style="color:rgba(150,185,255,0.55);font-size:13px;margin:0 0 24px 0;">
            Project emails — UI · Planning · Deployments · Bugs · Production Issues
        </p>
    </div>
    """, unsafe_allow_html=True)

    if not access_token:
        st.markdown("""
        <div style="background:rgba(255,255,255,0.04);border:1px solid rgba(100,160,255,0.12);
                    border-radius:18px;padding:48px 24px;text-align:center;margin-top:24px;">
            <div style="font-size:40px;margin-bottom:14px;">🔒</div>
            <div style="font-size:15px;font-weight:700;color:rgba(200,220,255,0.7);">Gmail access not available</div>
            <div style="font-size:12px;color:rgba(150,185,255,0.45);margin-top:6px;">Re-login to grant Gmail scope</div>
        </div>
        """, unsafe_allow_html=True)
        return

    # ── Date picker ──────────────────────────────────────────────────────────
    today        = date.today()
    default_from = today - timedelta(days=30)

    st.markdown("""
    <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;">
        <span style="font-size:15px;">📅</span>
        <span style="font-size:11px;font-weight:700;letter-spacing:2px;text-transform:uppercase;
                     color:rgba(120,160,255,0.65);">Select date range</span>
    </div>
    """, unsafe_allow_html=True)

    col_f, col_t, col_btn = st.columns([4, 4, 3])
    with col_f:
        from_date = st.date_input("FROM", value=default_from, max_value=today,
                                  key="pi_from", format="DD/MM/YYYY")
    with col_t:
        to_date = st.date_input("TO", value=today, max_value=today, min_value=from_date,
                                key="pi_to", format="DD/MM/YYYY")
    with col_btn:
        st.markdown('<div style="height:30px;"></div>', unsafe_allow_html=True)
        st.markdown('<div class="pi-analyze-btn">', unsafe_allow_html=True)
        clicked = st.button("🔍 Get Insights", key="pi_analyze", use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)

    # ── Pipeline ─────────────────────────────────────────────────────────────
    if clicked:
        if from_date > to_date:
            st.error("'From' date must be on or before 'To' date.")
        else:
            # Step 1 — fetch email list
            with st.spinner("📥 Fetching emails from Gmail…"):
                all_emails = _fetch_email_list(access_token, from_date, to_date)

            if not all_emails:
                st.warning("No emails found in this date range.")
                for k in ["pi_categorized", "pi_summaries", "pi_range", "pi_filtered_count", "pi_all_emails"]:
                    st.session_state.pop(k, None)
            else:
                # Step 2 — fetch full body for every email
                body_prog = st.progress(0, text=f"📖 Reading content of {len(all_emails)} emails…")
                for i, em in enumerate(all_emails):
                    body = _fetch_body(access_token, em["id"])
                    em["body"] = body if body else em.get("snippet", "")
                    body_prog.progress(
                        int((i + 1) / len(all_emails) * 100),
                        text=f"📖 Reading email {i+1}/{len(all_emails)}…",
                    )
                body_prog.empty()

                # Step 3 — classify only project emails and keep general workplace emails out of this view
                general_ids = {em["id"] for em in all_emails if _is_general_email(em)}
                project_emails = [em for em in all_emails if em["id"] not in general_ids]

                if general_ids:
                    st.info(
                        f"{len(general_ids)} general workplace email{'s' if len(general_ids) != 1 else ''} "
                        "were filtered out from project classification."
                    )

                with st.spinner(f"🤖 Classifying {len(project_emails)} project emails with Gemini AI…"):
                    categorized = _categorize_with_gemini(project_emails)

                # Sync category labels back onto all_emails for the badge display
                id_to_cat: dict[str, str] = {}
                for cat, mails in categorized.items():
                    for em in mails:
                        eid = em.get("id")
                        if eid:
                            id_to_cat[eid] = cat
                for em in all_emails:
                    em["category"] = id_to_cat.get(em.get("id", ""), "")

                classified_count = sum(len(v) for v in categorized.values())
                st.session_state.pi_all_emails        = all_emails
                st.session_state.pi_categorized       = categorized
                st.session_state.pop("pi_combined_summary", None)   # clear old summary
                st.session_state.pi_range             = (from_date, to_date, len(all_emails))
                st.session_state.pi_filtered_count    = classified_count
                st.rerun()

    # ── Results ──────────────────────────────────────────────────────────────
    if "pi_all_emails" in st.session_state:
        all_emails       = st.session_state.get("pi_all_emails", [])
        categorized      = st.session_state.get("pi_categorized", {k: [] for k in PROJECT_CATEGORIES})
        fr, to_d, count = st.session_state.get("pi_range", (None, None, 0))
        filtered_count  = st.session_state.get("pi_filtered_count", 0)
        total_matched   = sum(len(v) for k, v in categorized.items() if k != "Other")
        date_range_str  = (
            f"{fr.strftime('%b %d') if fr else '—'} – "
            f"{to_d.strftime('%b %d, %Y') if to_d else '—'}"
        )

        # Stat cards
        c1, c2, c3, c4 = st.columns(4)
        for col, label, val, color in [
            (c1, "Total Fetched",  str(count),          "#ffffff"),
            (c2, "Classified",     str(filtered_count),  "#4caffe"),
            (c3, "Categorised",    str(total_matched),   "#ffb74d"),
            (c4, "Date Range",     date_range_str,        "#ffffff"),
        ]:
            with col:
                st.markdown(f"""
                <div style="background:rgba(255,255,255,0.04);border:1px solid rgba(100,160,255,0.12);
                            border-radius:12px;padding:14px 16px;text-align:center;margin-top:20px;">
                    <div style="font-size:10px;color:rgba(120,160,255,0.6);font-weight:700;
                                text-transform:uppercase;letter-spacing:1px;margin-bottom:7px;">{label}</div>
                    <div style="font-size:20px;font-weight:800;color:{color};">{val}</div>
                </div>
                """, unsafe_allow_html=True)

        # Production Issues alert
        prod_mails = categorized.get("Production Issues", [])
        if prod_mails:
            n = len(prod_mails)
            st.markdown(f"""
            <div style="background:rgba(220,60,60,0.12);border:1px solid rgba(220,60,60,0.4);
                        border-left:4px solid #ff4444;border-radius:12px;padding:14px 18px;
                        margin:18px 0 4px 0;display:flex;align-items:center;gap:12px;">
                <span style="font-size:22px;">🔥</span>
                <div>
                    <div style="font-size:13px;font-weight:800;color:#ff8f8f;">
                        {n} Production Issue{'s' if n != 1 else ''} Detected
                    </div>
                    <div style="font-size:11px;color:rgba(255,150,150,0.7);margin-top:2px;">
                        Review the Production Issues section below for details.
                    </div>
                </div>
            </div>
            """, unsafe_allow_html=True)

        st.markdown("""
        <div style="font-size:11px;font-weight:700;letter-spacing:2px;text-transform:uppercase;
                    color:rgba(120,160,255,0.55);margin:28px 0 14px 0;">📂 Project Emails by Category</div>
        """, unsafe_allow_html=True)

        for cat, cfg in PROJECT_CATEGORIES.items():
            mails = categorized.get(cat, [])
            if not mails:
                continue

            # Category header
            st.markdown(f"""
            <div style="background:rgba(255,255,255,0.04);border:1px solid rgba(100,160,255,0.12);
                        border-left:3px solid {cfg['color']};border-radius:14px;
                        padding:16px 20px 10px 20px;margin-bottom:4px;">
                <div style="display:flex;align-items:center;gap:10px;">
                    <span style="font-size:24px;">{cfg['icon']}</span>
                    <div style="flex:1;">
                        <div style="font-size:14px;font-weight:800;color:#fff;">{cat}</div>
                        <div style="font-size:11px;color:rgba(150,185,255,0.5);">
                            {len(mails)} email{'s' if len(mails)!=1 else ''}
                        </div>
                    </div>
                    <span style="padding:4px 14px;border-radius:20px;font-size:10px;font-weight:700;
                                 text-transform:uppercase;background:rgba(255,255,255,0.05);
                                 border:1px solid {cfg['border']};color:{cfg['color']};">{cat}</span>
                </div>
            </div>
            """, unsafe_allow_html=True)

            # Email rows
            for em_idx, em in enumerate(mails[:10]):
                em_id  = em.get("id", f"{cat}_{em_idx}")
                subj   = _html.escape(em.get("subject") or "No Subject")
                body_p = _html.escape((em.get("body") or em.get("snippet") or "")[:160])
                name   = _html.escape(_extract_name(em.get("from", "")))
                date_s = _html.escape(em.get("date", "")[:16])
                subj_d = (subj[:70] + "…") if len(subj) > 70 else subj

                # email card
                st.markdown(f"""
                <div style="background:rgba(0,0,0,0.28);border-radius:10px;
                            padding:13px 15px 8px 15px;margin-bottom:4px;
                            border-left:3px solid {cfg['color']};">
                    <div style="display:flex;align-items:flex-start;
                                justify-content:space-between;gap:10px;">
                        <div style="flex:1;min-width:0;">
                            <div style="font-size:12px;font-weight:700;color:#fff;
                                        margin-bottom:5px;word-break:break-word;">{subj_d}</div>
                            <span style="display:inline-block;padding:2px 10px;border-radius:20px;
                                         font-size:10px;font-weight:700;text-transform:uppercase;
                                         background:rgba(100,160,255,0.14);
                                         border:1px solid rgba(100,160,255,0.28);
                                         color:rgba(160,200,255,0.9);margin-bottom:6px;">
                                         {name[:35]}</span>
                            <div style="font-size:11px;color:rgba(185,205,255,0.5);
                                        line-height:1.6;">{body_p}</div>
                        </div>
                        <div style="font-size:10px;color:rgba(120,160,255,0.4);
                                    white-space:nowrap;flex-shrink:0;padding-top:2px;">{date_s}</div>
                    </div>
                </div>
                """, unsafe_allow_html=True)

                # summarise button + result — keyed by email id
                sum_key     = f"em_sum_{em_id}"
                err_key     = f"em_err_{em_id}"
                btn_key     = f"btn_sum_{em_id}"
                stored_sum  = st.session_state.get(sum_key, "")
                stored_err  = st.session_state.get(err_key, "")

                if stored_sum:
                    # render stored summary
                    safe_sum = _html.escape(stored_sum)
                    st.markdown(f"""
                    <div style="background:rgba(14,36,100,0.5);border-left:3px solid {cfg['color']};
                                border-radius:0 0 10px 10px;padding:12px 15px;margin-bottom:8px;">
                        <div style="font-size:10px;font-weight:700;letter-spacing:1px;
                                    text-transform:uppercase;color:{cfg['color']};
                                    margin-bottom:7px;">🤖 Summary</div>
                        <div style="font-size:12px;color:rgba(210,225,255,0.88);
                                    line-height:1.7;white-space:pre-wrap;">{safe_sum}</div>
                    </div>
                    """, unsafe_allow_html=True)
                else:
                    col_btn, col_err = st.columns([2, 5])
                    with col_btn:
                        if st.button("✨ Summarise", key=btn_key):
                            prompt = (
                                f"Summarise this email in 2-3 concise sentences. "
                                f"Focus on: what is being asked or communicated, "
                                f"any action items or deadlines, and urgency.\n\n"
                                f"Subject: {em.get('subject','')}\n"
                                f"From: {em.get('from','')}\n"
                                f"Body: {(em.get('body') or em.get('snippet') or '')[:800]}"
                            )
                            try:
                                resp = _get_gemini_model("gemini-2.5-flash").generate_content(
                                    contents=prompt
                                )
                                st.session_state[sum_key] = resp.text.strip()
                                st.session_state.pop(err_key, None)
                            except Exception as exc:
                                err_msg = str(exc)
                                if "429" in err_msg:
                                    st.session_state[err_key] = "Rate limit hit — wait ~60s and retry."
                                else:
                                    st.session_state[err_key] = err_msg[:120]
                            st.rerun()
                    with col_err:
                        if stored_err:
                            st.markdown(f"""
                            <div style="font-size:11px;color:rgba(255,140,140,0.85);
                                        padding-top:8px;">⚠️ {_html.escape(stored_err)}</div>
                            """, unsafe_allow_html=True)
                    st.markdown("<div style='margin-bottom:8px;'></div>",
                                unsafe_allow_html=True)

            if len(mails) > 10:
                st.markdown(
                    f'<div style="font-size:11px;color:rgba(120,160,255,0.5);text-align:center;'
                    f'padding:8px 0 14px 0;">+{len(mails)-10} more emails in this category</div>',
                    unsafe_allow_html=True,
                )

            st.markdown("<div style='margin-bottom:16px;'></div>", unsafe_allow_html=True)

        # ── Project Emails ──────────────────────────────────────────────────────
        project_emails = [em for em in all_emails if em.get("category")]
        if project_emails:
            st.markdown("""
            <div style="font-size:11px;font-weight:700;letter-spacing:2px;text-transform:uppercase;
                        color:rgba(120,160,255,0.55);margin:32px 0 14px 0;">
                📥 Project Emails
            </div>
            """, unsafe_allow_html=True)

            show_all = st.session_state.get("pi_show_all_emails", False)
            display_emails = project_emails if show_all else project_emails[:20]

            for em in display_emails:
                subj   = _html.escape(em.get("subject") or "No Subject")
                sender = _html.escape(em.get("from", "Unknown"))
                snip   = _html.escape((em.get("snippet") or "")[:160])
                date_s = _html.escape(em.get("date", "")[:16])
                subj_d = (subj[:72] + "…") if len(subj) > 72 else subj
                name   = _html.escape(_extract_name(em.get("from", "")))

                # Check if this email ended up classified
                cat_label = em.get("category", "")
                cat_cfg   = PROJECT_CATEGORIES.get(cat_label, {})
                badge_color  = cat_cfg.get("color", "rgba(160,200,255,0.6)")
                badge_border = cat_cfg.get("border", "rgba(100,160,255,0.25)")
                badge_html = (
                    f'<span style="padding:2px 9px;border-radius:12px;font-size:9px;font-weight:700;'
                    f'text-transform:uppercase;background:rgba(255,255,255,0.05);'
                    f'border:1px solid {badge_border};color:{badge_color};margin-left:6px;">'
                    f'{cat_label}</span>'
                ) if cat_label else (
                    '<span style="padding:2px 9px;border-radius:12px;font-size:9px;font-weight:700;'
                    'text-transform:uppercase;background:rgba(255,255,255,0.04);'
                    'border:1px solid rgba(120,120,120,0.3);color:rgba(160,160,160,0.7);'
                    'margin-left:6px;">unclassified</span>'
                )

                st.markdown(f"""
                <div style="background:rgba(255,255,255,0.03);border:1px solid rgba(100,160,255,0.1);
                            border-radius:10px;padding:12px 15px;margin-bottom:7px;">
                    <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px;">
                        <div style="flex:1;min-width:0;">
                            <div style="display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin-bottom:5px;">
                                <span style="font-size:12px;font-weight:700;color:#fff;
                                             word-break:break-word;">{subj_d}</span>
                                {badge_html}
                            </div>
                            <div style="font-size:11px;color:rgba(150,185,255,0.65);margin-bottom:4px;">
                                {name[:60]}
                            </div>
                            <div style="font-size:11px;color:rgba(180,200,255,0.4);line-height:1.5;">{snip}</div>
                        </div>
                        <div style="font-size:10px;color:rgba(120,160,255,0.35);
                                    white-space:nowrap;flex-shrink:0;padding-top:2px;">{date_s}</div>
                    </div>
                </div>
                """, unsafe_allow_html=True)

            if len(project_emails) > 20:
                remaining = len(project_emails) - 20
                if not show_all:
                    st.markdown(f"""
                    <div style="font-size:11px;color:rgba(120,160,255,0.5);text-align:center;
                                padding:6px 0 2px 0;">Showing 20 of {len(project_emails)} emails</div>
                    """, unsafe_allow_html=True)
                    if st.button(f"Show all {len(project_emails)} emails ↓", key="pi_show_all_btn"):
                        st.session_state.pi_show_all_emails = True
                        st.rerun()
                else:
                    if st.button("Show less ↑", key="pi_show_less_btn"):
                        st.session_state.pi_show_all_emails = False
                        st.rerun()