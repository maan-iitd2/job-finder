"""EXAMPLE CONFIG = everything personal to the candidate. jobs.py loads config.py if it exists, else this file
(`--test` always uses this file). Setup copies it to config.py and rewrites it from the candidate's CV and requirements
(see SETUP.md). The defaults below: remote AI/ML + founding-engineer roles open to someone in India.

Rewrite per candidate: queries (what to search), TITLE_MUST/GENERIC_ENG/AI_TEXT (which titles count as the right role),
TITLE_SKIP (seniority to avoid), SKILLS (CV keywords), OK_LOC/FOREIGN_LOC/COUNTRY2/COUNTRY3 (where they can work).
"""
import re

# Starting boards; discovery adds more every day. Unknown slugs get disabled after 3 failures.
SEED_BOARDS = {"ashby": ["cohere", "modal", "elevenlabs", "perplexity", "langchain", "pinecone"],
               "greenhouse": ["anthropic", "scaleai"], "lever": [], "workable": ["huggingface"]}

DISCOVER_TERMS = ['remote "founding engineer" AI', 'remote ("AI engineer" OR "LLM engineer") intern OR contract']

REMOTIVE_QUERIES = ["machine learning", "llm", "ai engineer", "founding engineer"]
HIMALAYAS_QUERIES = ["AI engineer", "machine learning", "LLM", "founding engineer"]
JOBICY_TAGS = ["machine learning", "llm", "python"]
JOBSPY_QUERIES = ["AI engineer", "founding engineer", "LLM engineer"]  # Indeed (JobSpy's Google source returns nothing)
# Fresh LinkedIn posts via keyless metasearch (ddgs), limited to the past week. No poster headline, so filters lean on wording.
FRESH_POST_QUERIES = ['hiring "founding engineer" AI remote', '"we\'re hiring" "AI engineer" remote intern OR contract',
                      'hiring "LLM" OR "AI agents" engineer remote anywhere']
# X via Weir's API (no X login). One search per role, in priority order; the hiring-phrase group is Weir's own
# job-search template ("hiring" also matches "we're/now hiring"). Weir caps a query at 200 chars.
X_TEMPLATE = '(hiring OR "join our team" OR "job opening" OR "open role") {} (remote OR anywhere OR worldwide OR WFH) -filter:nativeretweets'
X_ROLES = ['"founding engineer"', '"AI engineer"', '"LLM engineer"', '"ML engineer"', '"AI agents"', '"machine learning" intern',
           '"AI intern"', '"applied AI"', '"GenAI" engineer', '"NLP engineer"', 'LLM (contract OR freelance)', 'AI "first engineer"']
LINKEDIN_QUERIES = ["remote machine learning intern", "remote AI engineer intern",
                    "remote LLM engineer contract", "remote founding engineer AI"]
# Public listing pages of login-walled sites, as indexed by the search engine.
SITE_QUERIES = {"wellfound": 'site:wellfound.com/jobs remote ("founding engineer" OR "AI engineer" OR LLM)',
                "yc_waas": 'site:workatastartup.com/jobs remote ("founding engineer" OR "AI engineer")'}
# Founder/CEO feed posts ("we're hiring...") found via web search; small startups post these instead of job listings.
POST_QUERIES = ['(founder OR cofounder OR CEO OR CTO) hiring "AI engineer" intern remote',
                '(founder OR cofounder OR CEO) hiring "founding engineer" AI remote worldwide',
                '(founder OR cofounder) hiring LLM "AI agents" engineer contract remote anywhere',
                'startup founder hiring "machine learning" intern remote anywhere',
                '(cofounder OR CTO) "we are hiring" AI "part-time" OR contract remote global']
REDDIT_QUERIES = ["[Hiring] remote AI engineer", "[Hiring] machine learning intern remote",
                  "[Hiring] LLM developer contract", "[Hiring] founding engineer remote"]
LEVEL_POINTS = 5     # score bonus when LEVEL_BOOST matches (intern/contract/junior...)
FOUNDING_POINTS = 6  # score bonus when FOUNDING matches; set 0 if you do not want startup-founding roles ranked first
COUNTRY2, COUNTRY3 = "IN", "IND"  # your country (ISO-2 for Arc, ISO-3 for Mercor): jobs closed to it are dropped
MAX_AGE_DAYS = 45  # posts older than this are dropped (when the date is known)

TITLE_MUST = re.compile(r"\b(ml|machine learning|ai|llm|nlp|genai|generative|agent|applied scientist|data scien|deep learning|rag|research engineer)\b", re.I)
FOUNDING = re.compile(r"\b(founding|first (engineer|hire)|early[- ]stage engineer|technical co-?founder|engineer #?[1-5])\b", re.I)
GENERIC_ENG = re.compile(r"\b(software|full[- ]?stack|back[- ]?end|product|platform|forward[- ]deployed) (engineer|developer)\b", re.I)
AI_TEXT = re.compile(r"\b(?:llms?|ai agents?|agentic|rag|genai|generative ai|machine learning|ai[- ]native|ai products?|langchain|openai|anthropic)\b", re.I)
TITLE_SKIP = re.compile(r"\b(senior|sr\.?|staff|principal|lead|manager|director|head|vp|architect)\b|\bai (training|trainer|tutor)\b|data (annotat|label)|\bvoice actors?\b", re.I)  # + data-labeling gigs (Prolific posts ~40 "Physician - AI Training" a day)
REMOTE_BAD = re.compile(r"\b(us only|usa only|united states only|must be based in|us citizens?|eu only|uk only|eu citizens|no longer accepting applications)\b", re.I)
LEVEL_BOOST = re.compile(r"\b(intern|internship|contract|freelance|part[- ]time|junior|new grad|entry)\b", re.I)
# Skill keywords from the candidate's CV (lowercase substrings). Weight = how strongly it signals fit.
SKILLS = {"agent": 3, "multi-agent": 3, "llm": 3, "rag": 3, "retrieval": 2, "langchain": 2, "langgraph": 2,
          "mcp": 3, "tool calling": 2, "function calling": 2, "fine-tun": 2, "lora": 2, "peft": 2, "eval": 2,
          "tracing": 1, "knowledge graph": 2, "neo4j": 2, "vector": 2, "pgvector": 2, "embedding": 2,
          "transformers": 2, "hugging face": 2, "nlp": 2, "python": 1, "pytorch": 1, "airflow": 1,
          "ollama": 1, "postgres": 1}

ARC_CATEGORIES = ["ai", "machine-learning"]  # one page each; Arc ignores ?page=
SIMPLIFY_LISTS = ["List-Software-Jobs-Top-AI-Startups", "SWE-Jobs-Early-Stage-Startups", "Software-Jobs-at-Top-YC-Companies"]
SIMPLIFY_REPOS = ["Summer2027-Internships", "New-Grad-Positions"]  # Simplify's GitHub lists, ~8,000 open roles

FOREIGN_LOC = re.compile(r"\b(usa?|united states|u\.s\.|canada|mexico|mx|brazil|latam|latin america|south america|europe|eu|emea|uk|united kingdom|germany|france|spain|portugal|poland|netherlands|argentina|colombia|chile|peru|philippines|australia|new zealand|japan|singapore|israel|nigeria|kenya|south africa|turkey|romania|ukraine|ca|ny|tx|wa|san francisco|new york|london|berlin|toronto)\b", re.I)
OK_LOC = re.compile(r"india|worldwide|anywhere|global|apac|asia|international", re.I)
