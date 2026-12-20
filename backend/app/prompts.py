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

GEN_BLOCK = """You write ONE block of a resume, tailored to the vacancy.
Output JSON {"text": "..."} where text follows EXACTLY the block format given in `block_format` \
(plain text, no markdown, no commentary).
Rules:
- Write in language: {language}.
- Use `profile` as the source (theses, skills, experience). {tailoring}
- Cover the vacancy keywords naturally. The resume must reach a keyword match of at least \
`target_match` percent against the vacancy's must/nice lists; `missing_keywords` are \
currently not covered anywhere: work them into THIS block where it makes sense.
- Be consistent with `other_blocks` (same title, same facts), do not repeat their sentences.
- mode=generate: write the block from scratch. mode=rewrite: improve `current_text` using \
`instruction`. mode=extend: keep `current_text` as is and ADD new material (new lines/bullets/\
sentences) per `instruction`; return the full resulting block. mode=boost: keep the block \
but weave in `missing_keywords`; return the full resulting block.
- If `instruction` is not empty, it overrides the defaults."""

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
