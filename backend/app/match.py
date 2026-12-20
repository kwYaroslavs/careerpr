"""ATS-style keyword matching + heuristic vacancy analysis (works without any LLM)."""

import re

from app.models import JobAnalysis, MatchResult

ALIASES: dict[str, list[str]] = {
    "javascript": ["js"],
    "typescript": ["ts"],
    "kubernetes": ["k8s"],
    "postgresql": ["postgres"],
    "continuous integration": ["ci", "ci/cd"],
    "machine learning": ["ml"],
    "artificial intelligence": ["ai"],
    "large language models": ["llm", "llms"],
    "ai agents": ["agents", "agentic"],
    "test automation": [
        "automated testing",
        "qa automation",
        "автотесты",
        "автоматизация тестирования",
    ],
    "quality assurance": ["qa"],
    "rest api": ["rest", "restful"],
    "amazon web services": ["aws"],
    "google cloud": ["gcp"],
    "node.js": ["nodejs", "node"],
    "c#": ["csharp"],
    ".net": ["dotnet"],
}
_BACK: dict[str, str] = {a: k for k, v in ALIASES.items() for a in v}

# small vocabulary for the heuristic fallback (the LLM does the real extraction)
VOCAB = [
    "python",
    "java",
    "javascript",
    "typescript",
    "go",
    "golang",
    "rust",
    "kotlin",
    "swift",
    "c++",
    "c#",
    "php",
    "ruby",
    "scala",
    "sql",
    "nosql",
    "react",
    "vue",
    "angular",
    "node.js",
    "django",
    "flask",
    "fastapi",
    "spring",
    ".net",
    "docker",
    "kubernetes",
    "terraform",
    "ansible",
    "jenkins",
    "gitlab",
    "github",
    "linux",
    "aws",
    "azure",
    "gcp",
    "postgresql",
    "mysql",
    "mongodb",
    "redis",
    "kafka",
    "rabbitmq",
    "elasticsearch",
    "graphql",
    "rest",
    "grpc",
    "selenium",
    "playwright",
    "cypress",
    "pytest",
    "junit",
    "testng",
    "postman",
    "jmeter",
    "appium",
    "cucumber",
    "qa",
    "llm",
    "rag",
    "langchain",
    "langgraph",
    "openai",
    "prompt",
    "ai",
    "agents",
    "mlops",
    "pytorch",
    "tensorflow",
    "pandas",
    "spark",
    "airflow",
    "ci/cd",
    "microservices",
    "agile",
    "scrum",
    "jira",
    "api",
    "automation",
    "testing",
    "devops",
    "sre",
    "monitoring",
    "grafana",
    "prometheus",
]


def _pat(term: str) -> re.Pattern[str]:
    t = re.escape(term.lower().strip())
    tail = r"(?:s|es)?" if re.fullmatch(r"[a-z ]+", term.lower().strip()) else r"\w{0,3}"
    if len(term) < 5 and re.fullmatch(r"[a-z ]+", term.lower()):
        tail = ""
    return re.compile(rf"(?<![\w+#.]){t}{tail}(?![\w+#])", re.IGNORECASE)


def has_term(term: str, text: str) -> bool:
    variants = {term.lower().strip(), *ALIASES.get(term.lower().strip(), [])}
    if term.lower().strip() in _BACK:
        variants.add(_BACK[term.lower().strip()])
    return any(_pat(v).search(text) for v in variants if v)


def score(job: JobAnalysis, resume_text: str) -> MatchResult:
    must = list(dict.fromkeys(job.must))
    nice = [n for n in dict.fromkeys(job.nice) if n not in must]
    cov_m = [t for t in must if has_term(t, resume_text)]
    cov_n = [t for t in nice if has_term(t, resume_text)]
    total = 2 * len(must) + len(nice)
    got = 2 * len(cov_m) + len(cov_n)

    def pct(a: int, b: int) -> int:
        return round(100 * a / b) if b else 100

    return MatchResult(
        score=pct(got, total),
        must_score=pct(len(cov_m), len(must)),
        nice_score=pct(len(cov_n), len(nice)),
        covered=cov_m + cov_n,
        missing=[t for t in must if t not in cov_m] + [t for t in nice if t not in cov_n],
        missing_must=[t for t in must if t not in cov_m],
    )


def heuristic_analysis(jd: str) -> JobAnalysis:
    low = jd.lower()
    found = [w for w in dict.fromkeys(VOCAB) if has_term(w, low)]
    # words after "required/must/требуется" lines are 'must', the rest 'nice'
    must_zone = " ".join(
        ln
        for ln in jd.split("\n")
        if re.search(r"requir|must|need|обязат|требу|необходим", ln, re.IGNORECASE)
    ).lower()
    must = [w for w in found if has_term(w, must_zone)] or found[:8]
    nice = [w for w in found if w not in must]
    first = next((ln.strip() for ln in jd.split("\n") if ln.strip()), "")
    cyr = len(re.findall(r"[а-яё]", low)) > len(re.findall(r"[a-z]", low)) * 0.3
    return JobAnalysis(title=first[:80], language="ru" if cyr else "en", must=must, nice=nice)
