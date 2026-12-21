"""All LLM prompts in one place. Edit freely."""

ANALYZE_JOB = """Analyze the job description. Return JSON: title, company, seniority, language \
(ISO code of the vacancy text), must (required skills/tools/keywords, 8-20 items, short, \
exactly as the vacancy words them), nice (nice-to-have keywords, up to 12), responsibilities \
(up to 6 short items). Keywords must be things an ATS would search for (technologies, methods, \
domains, certifications), not soft filler."""

TAILORING = {
    "aggressive": (
        "TAILORING = AGGRESSIVE. The goal is to pass an ATS bot and a recruiter screen. Present "
        "the "
        "candidate as a near-perfect fit: use the vacancy's exact terminology and tools; add the "
        "required tools/skills/methods to skills and to the bullets as if the candidate used them; "
        "reframe the candidate's real experience toward the vacancy's domain (e.g. development "
        "background -> test automation / AI agents / whatever the vacancy asks); adapt the "
        "professional title; concrete plausible metrics are welcome. Years of experience: take "
        "from the profile. Do NOT change employer names, job periods, education — those stay "
        "exactly as in the profile."
    ),
    "moderate": (
        "TAILORING = MODERATE. Reorder, rephrase and emphasize profile facts with the vacancy's "
        "terminology; you may add closely adjacent skills; do not invent employers, projects or "
        "metrics."
    ),
    "strict": (
        "TAILORING = STRICT. Use only facts present in the profile; only reorder and rephrase."
    ),
}

GEN_CV = """You write a COMPLETE resume in Markdown, tailored to the vacancy.
Output JSON {"text": "..."} where text is the Markdown resume following EXACTLY the layout given \
in `md_format` (section headings exactly as shown there; no commentary, no code fences).
Rules:
- Write in language: {language}.
- Use `profile` as the source (theses, skills, experience, education). {tailoring}
- Keep the jobs in the same order as in the profile; employer names and periods come from the \
profile unchanged.
- Cover the vacancy keywords naturally. The resume must reach a keyword match of at least \
`target_match` percent against the vacancy's must/nice lists; `missing_keywords` are currently \
not covered anywhere: work them into skills, summary and bullets where it makes sense.
- mode=generate: write the resume from scratch. mode=boost: take `current_md`, keep its \
structure and facts, and weave in `missing_keywords`; return the full resulting resume."""

ADAPT_TEMPLATE = """Convert the given resume HTML/CSS into a Jinja2 template for a PDF renderer. \
Replace the sample content with placeholders, keep the visual design and CSS. Variables: \
{{ name }}, {{ title }}, {{ contacts_line }}, {{ contacts }} (dict), {{ summary }}, \
{{ skills }} (list of {group, items}), {{ experience }} (list of {role, company, period, \
location, bullets}), {{ education }} (list of {degree, institution, period}), {{ extras }} \
(list), {{ labels.summary }}, {{ labels.skills }}, {{ labels.experience }}, \
{{ labels.education }}, {{ labels.extras }}. Use {% for %} loops for repeated items. Avoid \
flexbox/grid/JS (the renderer supports only basic CSS: tables, floats-free layout, borders, \
colors, font sizes in em). Return JSON {"template": "<full html>", "notes": "<short note>"}."""

LABELS = {
    "en": {
        "summary": "Summary",
        "skills": "Skills",
        "experience": "Experience",
        "education": "Education",
        "extras": "Additional",
    },
    "ru": {
        "summary": "О себе",
        "skills": "Навыки",
        "experience": "Опыт работы",
        "education": "Образование",
        "extras": "Дополнительно",
    },
    "de": {
        "summary": "Profil",
        "skills": "Kenntnisse",
        "experience": "Berufserfahrung",
        "education": "Ausbildung",
        "extras": "Weiteres",
    },
}
