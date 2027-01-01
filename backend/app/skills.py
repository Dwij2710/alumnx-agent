"""Recognises skills under their different names, so "ReactJS" on a resume matches "React.js" in a job."""
import re
from collections.abc import Iterable

# Skill: other names for it. Names after "=" are too common as plain words to look for in a job description.
_NAMES = """
Python; Java; JavaScript: es6 = js; TypeScript: ts; C++: cpp; C#: c sharp; Go: golang = go; Rust; Kotlin; Swift; PHP; Ruby; Scala; R: r language = r
SQL; HTML; CSS: css3; Bash: shell scripting; Dart; MATLAB
React: reactjs, react.js; Next.js: nextjs; Angular: angularjs; Vue.js: vue, vuejs; Node.js: nodejs, node js = node; Express.js: expressjs = express; Tailwind CSS: tailwind
Redux; Flutter; React Native; Android; iOS
FastAPI: fast api; Django; Flask; Spring Boot: springboot = spring; .NET: dotnet, asp.net; GraphQL; REST APIs: rest api, restful, restful apis, rest = apis, api; Microservices: microservice; WebSockets: websocket
PostgreSQL: postgres; MySQL; MongoDB: mongo; Redis; SQLite; Elasticsearch: elastic search; Snowflake; BigQuery; Databricks; Supabase; Firebase
AWS: amazon web services; Azure: microsoft azure; GCP: google cloud, google cloud platform; Docker: containerization; Kubernetes: k8s; Terraform; CI/CD: ci cd, cicd, github actions, jenkins; Linux; Git: github, gitlab
Kafka: apache kafka; Spark: pyspark, apache spark; Airflow: apache airflow; Hadoop; ETL: data pipelines, data pipeline
Machine Learning: ml, ai/ml; Deep Learning: neural networks; NLP: natural language processing; Computer Vision: opencv, image processing; Statistics: statistical analysis; Reinforcement Learning
PyTorch; TensorFlow: keras; Scikit-learn: sklearn, scikit learn; Pandas; NumPy; XGBoost: lightgbm, catboost; Hugging Face: huggingface, transformers; MLOps: mlflow, kubeflow
Generative AI: genai, gen ai; LLMs: llm, llm apis, llm applications, large language models, large language model, gpt-4, openai api, openai, gemini api, claude api; RAG: retrieval augmented generation, retrieval-augmented generation
AI Agents: agentic ai, ai agent, agentic, multi-agent, multi agent systems, agentic workflows; LangChain; LangGraph; LlamaIndex: llama index; CrewAI: crew ai; Google ADK; MCP: model context protocol
Prompt Engineering: prompting; Fine-tuning: fine tuning, finetuning, lora; Vector Databases: vector database, vector db, pinecone, pgvector, chromadb, faiss, weaviate, qdrant; Embeddings: embedding
LLM Evaluation: evals, llm evals, ragas, evaluation frameworks = evaluation; LangSmith: langfuse; Voice AI: livekit, vapi, speech to text, text to speech, webrtc; n8n: zapier
Power BI: powerbi; Tableau; Excel: ms excel, microsoft excel; Data Analysis: data analytics, advanced analytics; Data Visualization: data visualisation; A/B Testing: ab testing
Selenium; Playwright; Cypress; Pytest; Test Automation: automation testing; Figma; UI/UX: ux design, ui design; Product Management; Agile: scrum; Jira; SEO; Salesforce; SAP
Data Structures: dsa, data structures and algorithms; System Design: distributed systems; OOP: object oriented programming
"""
# Knowing the first means knowing the others.
_IMPLIES = {
    "LangChain": ["LLMs", "Generative AI"], "LangGraph": ["LLMs", "AI Agents", "Generative AI"], "RAG": ["LLMs", "Generative AI"],
    "CrewAI": ["LLMs", "AI Agents"], "Google ADK": ["LLMs", "AI Agents"], "LLMs": ["Generative AI"], "AI Agents": ["LLMs"],
    "PyTorch": ["Deep Learning", "Machine Learning"], "TensorFlow": ["Deep Learning", "Machine Learning"], "Scikit-learn": ["Machine Learning"],
    "FastAPI": ["Python", "REST APIs"], "Django": ["Python", "REST APIs"], "Flask": ["Python", "REST APIs"], "Pandas": ["Python"],
    "Next.js": ["React", "JavaScript"], "React": ["JavaScript"], "Node.js": ["JavaScript"], "TypeScript": ["JavaScript"],
    "PostgreSQL": ["SQL"], "MySQL": ["SQL"], "Spring Boot": ["Java", "REST APIs"],
}
_TOO_GENERAL = {"ai", "coding fundamentals", "full stack development", "software development", "communication", "written communication", "research", "engineering", "programming", "backend engineering", "backend development", "frontend development", "problem solving"}

_BY_NAME: dict[str, str] = {}
_patterns = []
for _entry in re.split(r"[;\n]", _NAMES):
    if _entry.strip():
        _plain, _, _risky = _entry.partition("=")
        _skill, _, _others = _plain.partition(":")
        _skill = _skill.strip()
        _safe = [n.strip() for n in _others.split(",") if n.strip()] + ([] if _risky.strip().lower() == _skill.lower() else [_skill])
        for _name in [_skill, *_safe, *(n.strip() for n in _risky.split(","))]:
            if _name:
                _BY_NAME[_name.lower()] = _skill
        _patterns.append((_skill, re.compile(r"(?<![\w+#.])(?:" + "|".join(re.escape(n) for n in _safe) + r")(?![\w+#])", re.IGNORECASE)))


def skill_name(text: str) -> str | None:
    """The standard name of one listed skill. Unknown skills are kept as written, and vague ones are dropped."""
    text = re.sub(r"\s+", " ", text).strip(" .,;")
    return None if not text or text.lower() in _TOO_GENERAL else _BY_NAME.get(text.lower(), text)


def skills_in(text: str) -> set[str]:
    return {skill for skill, pattern in _patterns if pattern.search(text)}


def with_implied(skills: Iterable[str]) -> set[str]:
    known, todo = set(), list(skills)
    while todo:
        skill = todo.pop()
        if skill not in known:
            known.add(skill)
            todo += _IMPLIES.get(skill, [])
    return known
