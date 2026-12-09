"""RAG-enabled Python Coding Agent - adapted for the Arduino IoT dashboard.

Workflow
  1. Build a vector knowledge base from technical documentation (Ollama embeddings).
  2. Check the existing project (syntax, unit tests, smoke test).
  3. Take a development prompt (typed or selected from prompts/development_prompts.json).
  4. Retrieve the most relevant documentation chunks (RAG) -> rag_context.md.
  5. Generate / modify the application with Aider + a local Ollama coding model.
  6. Run the automated tests; on failure feed the errors back (self-correction).
  7. Show the diff and ask for human approval before Git publication.

Usage
  python agent.py --index                  rebuild the RAG knowledge base
  python agent.py --retrieve "question"    demonstrate retrieval only
  python agent.py --check                  run dependency check + automated tests only
  python agent.py --prompts                list predefined development prompts
  python agent.py                          interactive development session
  python agent.py --prompt build           run a predefined prompt
  python agent.py --allow-dirty            skip the clean Git tree check
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import requests
from bs4 import BeautifulSoup


# Configuration - models

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")
CODING_MODEL = os.getenv("CODING_MODEL", "ollama_chat/qwen2.5-coder:3b")

# Configuration - RAG

DATABASE = Path("knowledge.json")
CONTEXT = Path("rag_context.md")

CHUNK_SIZE = 1200
CHUNK_OVERLAP = 200
TOP_K = 4
MAX_ATTEMPTS = 3

DOCUMENTATION = {
    "MQTT communication using Python": [
        "https://pypi.org/project/paho-mqtt/",
        "https://eclipse.dev/paho/files/paho.mqtt.python/html/client.html",
        "https://eclipse.dev/paho/files/paho.mqtt.python/html/migrations.html",
    ],
    "Flask web application development": [
        "https://flask.palletsprojects.com/en/stable/quickstart/",
        "https://flask.palletsprojects.com/en/stable/patterns/appfactories/",
        "https://flask.palletsprojects.com/en/stable/patterns/javascript/",
        "https://flask.palletsprojects.com/en/stable/templating/",
    ],
    "JSON data processing": [
        "https://docs.python.org/3.12/library/json.html",
        "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/JSON/parse",
        "https://docs.python.org/3.12/tutorial/errors.html",
    ],
    "Concurrent execution and thread safety": [
        "https://docs.python.org/3.12/library/threading.html",
        "https://docs.python.org/3.12/library/queue.html",
        "https://docs.python.org/3.12/library/collections.html",
    ],
    "Real-time web-based data visualization": [
        "https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch",
        "https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events",
        "https://developer.mozilla.org/en-US/docs/Web/API/Canvas_API/Tutorial/Drawing_shapes",
        "https://developer.mozilla.org/en-US/docs/Web/API/Document_Object_Model/Introduction",
    ],
    "Automated software testing": [
        "https://flask.palletsprojects.com/en/stable/testing/",
        "https://docs.pytest.org/en/stable/how-to/assert.html",
        "https://docs.pytest.org/en/stable/how-to/fixtures.html",
        "https://docs.pytest.org/en/stable/how-to/monkeypatch.html",
        "https://docs.python.org/3.12/library/unittest.mock.html",
    ],
}

# Configuration - application

APP_FILES = [                      # files the coding model may edit
    "app.py",
    "mqtt_client.py",
    "sensor_store.py",
    "payload.py",
    "templates/index.html",
    "static/dashboard.js",
    "static/style.css",
]

READ_ONLY_FILES = [                # given to the model as reference only
    "config.py",
    "tests/conftest.py",
    "tests/test_payload.py",
    "tests/test_sensor_store.py",
    "tests/test_mqtt_client.py",
    "tests/test_app.py",
]

INVESTIGATION_REPORT = Path("docs/mqtt_investigation_report.md")
PROMPTS_FILE = Path("prompts/development_prompts.json")

# Configuration - MQTT broker (passed to the model in every prompt)

MQTT_HOST = os.getenv("MQTT_HOST", "192.168.232.253")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_TOPICS = [
    "arduino/thermo",
    "arduino/distance",
    "arduino/knob",
    "arduino/movement",
    "arduino/buttons",
]

# Configuration - dependencies (requirement name -> import name)

REQUIREMENT_FILES = ["requirements.txt", "requirements-dev.txt"]
DEPENDENCIES = {
    "Flask": "flask",
    "paho-mqtt": "paho.mqtt",
    "pytest": "pytest",
}

# Configuration - automated testing commands

PYTHON_FILES = [
    "config.py", "payload.py", "sensor_store.py", "mqtt_client.py",
    "app.py", "mqtt_investigate.py",
    "tests/conftest.py", "tests/test_payload.py", "tests/test_sensor_store.py",
    "tests/test_mqtt_client.py", "tests/test_app.py",
]

SMOKE_TEST = (
    "from app import create_app; "
    "c = create_app().test_client(); "
    "assert c.get('/').status_code == 200; "
    "assert c.get('/health').get_json() == {'status': 'ok'}; "
    "assert 'sensors' in c.get('/api/sensors').get_json(); "
    "print('Smoke test passed')"
)

TEST_COMMANDS = [
    ("Syntax validation", [sys.executable, "-m", "py_compile", *PYTHON_FILES]),
    ("Unit tests", [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]),
    ("Flask smoke test", [sys.executable, "-c", SMOKE_TEST]),
]

# Configuration - Git publication

GIT_REMOTE = os.getenv("GIT_REMOTE", "origin")
GIT_BRANCH = os.getenv("GIT_BRANCH", "main")
PUBLISH_FILES = APP_FILES

os.chdir(Path(__file__).resolve().parent)
os.environ["OLLAMA_API_BASE"] = OLLAMA_URL


# Generate embeddings using Ollama

def embed(texts):
    response = requests.post(
        OLLAMA_URL + "/api/embed",
        json={"model": EMBED_MODEL, "input": texts},
        timeout=300,
    )
    response.raise_for_status()
    return response.json()["embeddings"]


# Download and index documentation

def download_text(url):
    response = requests.get(
        url, timeout=60,
        headers={"User-Agent": "Mozilla/5.0 (RAG coding agent; educational use)"},
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    for tag in soup.select("script, style, nav, header, footer, aside"):
        tag.decompose()

    main = (soup.find("main") or soup.find(attrs={"role": "main"})
            or soup.find("article") or soup.body)
    text = main.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text)


def chunk_text(text):
    step = CHUNK_SIZE - CHUNK_OVERLAP
    return [text[i:i + CHUNK_SIZE] for i in range(0, len(text), step)]


def build_knowledge():
    records = []
    failed = []

    for category, urls in DOCUMENTATION.items():
        print("\n==", category)

        for url in urls:
            print("Downloading:", url)

            try:
                chunks = chunk_text(download_text(url))
            except Exception as error:
                print("  WARNING: skipped -", error)
                failed.append(url)
                continue

            for start in range(0, len(chunks), 16):
                batch = chunks[start:start + 16]
                vectors = embed(["search_document: " + chunk for chunk in batch])

                for chunk, vector in zip(batch, vectors):
                    records.append({
                        "category": category,
                        "source": url,
                        "text": chunk,
                        "embedding": vector,
                    })

            print("  chunks:", len(chunks))

    DATABASE.write_text(json.dumps(records), encoding="utf-8")

    print("\nIndexed chunks:", len(records))
    for category in DOCUMENTATION:
        count = sum(1 for r in records if r["category"] == category)
        print(f"  {category}: {count}")
    if failed:
        print("Failed sources:", *failed, sep="\n  ")


# Retrieve relevant documentation

def search(task, top_k=TOP_K):
    records = json.loads(DATABASE.read_text(encoding="utf-8"))
    query = np.array(embed(["search_query: " + task])[0])
    vectors = np.array([record["embedding"] for record in records])

    scores = (vectors @ query) / (
        np.linalg.norm(vectors, axis=1) * np.linalg.norm(query) + 1e-12
    )

    indexes = np.argsort(scores)[-top_k:][::-1]
    return [(float(scores[i]), records[i]) for i in indexes]


def retrieve(task):
    sections = ["# Retrieved Technical Documentation"]

    for score, record in search(task):
        print(f"Retrieved ({score:.3f}) [{record.get('category', '-')}]: {record['source']}")
        sections.append(
            "Source: " + record["source"]
            + "\nCategory: " + record.get("category", "-")
            + "\n\n" + record["text"]
        )

    CONTEXT.write_text("\n\n---\n\n".join(sections), encoding="utf-8")


def demonstrate_retrieval(question):
    print("Query:", question, "\n")

    for rank, (score, record) in enumerate(search(question), 1):
        print(f"#{rank}  score={score:.3f}  [{record.get('category', '-')}]")
        print("    source:", record["source"])
        print("    " + record["text"][:400].replace("\n", " ") + " ...\n")


# Execute a shell command

def run(command, show=True):
    result = subprocess.run(command, capture_output=True, text=True, errors="replace")
    output = result.stdout + result.stderr

    if show:
        print(output)

    return result.returncode, output


# Dependencies

def is_installed(module):
    try:
        return importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:
        return False


def missing_dependencies():
    return [
        name for name, module in DEPENDENCIES.items()
        if not is_installed(module)
    ]


def check_dependencies():
    missing = missing_dependencies()

    if not missing:
        print("Dependencies OK:", ", ".join(DEPENDENCIES))
        return True

    print("Missing dependencies:", ", ".join(missing))
    answer = input("Install them with pip now? (y/n): ")

    if answer.lower() != "y":
        return False

    command = [sys.executable, "-m", "pip", "install"]
    for file in REQUIREMENT_FILES:
        command += ["-r", file]

    code, _ = run(command)
    return code == 0 and not missing_dependencies()


# Validate generated code

def test_project():
    for name, command in TEST_COMMANDS:
        print(f"\n--- {name} ---")
        code, output = run(command)

        if code != 0:
            return code, f"{name} failed:\n{output}"

    return 0, "All checks passed"


# Development prompts

def load_prompts():
    if not PROMPTS_FILE.exists():
        return []
    return json.loads(PROMPTS_FILE.read_text(encoding="utf-8"))


def fill(text):
    return (text.replace("{MQTT_HOST}", MQTT_HOST)
                .replace("{MQTT_PORT}", str(MQTT_PORT))
                .replace("{TOPICS}", ", ".join(MQTT_TOPICS)))


def choose_task():
    prompts = load_prompts()

    for arg_index, arg in enumerate(sys.argv):
        if arg == "--prompt" and arg_index + 1 < len(sys.argv):
            wanted = sys.argv[arg_index + 1]
            for item in prompts:
                if item["id"] == wanted:
                    return fill(item["prompt"])
            print("Unknown prompt id:", wanted)
            return ""

    if prompts:
        print("\nPredefined development prompts:")
        for number, item in enumerate(prompts, 1):
            print(f"  {number}. [{item['id']}] {item['title']}")

    task = input("\nEnter development task (or prompt number): ").strip()

    if task.isdigit() and 1 <= int(task) <= len(prompts):
        task = fill(prompts[int(task) - 1]["prompt"])
        print("\nSelected prompt:\n" + task)

    return task


def project_context():
    return (
        "\nProject: real-time IoT monitoring dashboard (Python, Flask, paho-mqtt 2.x)."
        f"\nMQTT broker: {MQTT_HOST}:{MQTT_PORT}"
        f"\nMQTT topics: {', '.join(MQTT_TOPICS)}"
        "\nConnection parameters and topics are defined in config.py - import them, do not hard-code."
        "\nThe MQTT callbacks run in a background thread: protect shared data with locks."
        "\nThe application must keep running when the broker is down or no data is available."
        "\nUse the retrieved documentation as reference."
        "\nPreserve existing functionality and public function names."
        "\nDo not modify the existing tests."
    )


# Invoke Aider

def generate_code(task):
    command = [
        "aider",
        "--model", CODING_MODEL,
        "--edit-format", "whole",
        "--map-tokens", "0",
        "--no-analytics",
        "--no-auto-commits",
        "--no-dirty-commits",
        "--no-show-model-warnings",
        "--yes-always",
        "--read", str(CONTEXT),
    ]

    for file in READ_ONLY_FILES:
        command += ["--read", file]

    if INVESTIGATION_REPORT.exists():
        command += ["--read", str(INVESTIGATION_REPORT)]

    command += ["--message", task, *APP_FILES]

    return subprocess.run(command).returncode


# Git publication (with human approval)

def publish(task):
    run(["git", "diff", "--stat", "--", *PUBLISH_FILES])
    run(["git", "diff", "--", *PUBLISH_FILES])

    code, changes = run(["git", "status", "--porcelain", "--", *PUBLISH_FILES], show=False)

    if code != 0 or not changes.strip():
        print("No changes to publish.")
        return

    answer = input(f"\nCommit and push changes to {GIT_REMOTE}/{GIT_BRANCH}? (y/n): ")

    if answer.lower() != "y":
        print("Changes remain local.")
        return

    commands = [
        ["git", "add", "--", *PUBLISH_FILES],
        ["git", "commit", "-m", "RAG agent: " + task.splitlines()[0][:60]],
        ["git", "push", GIT_REMOTE, GIT_BRANCH],
    ]

    for command in commands:
        code, output = run(command)

        if code != 0:
            print("Git operation failed.")
            return

    print("Code pushed successfully.")
    print("Jenkins will detect the repository update.")


# Main agent workflow

def main():
    if "--index" in sys.argv:
        build_knowledge()
        return

    if "--retrieve" in sys.argv:
        position = sys.argv.index("--retrieve")
        question = " ".join(sys.argv[position + 1:]) or input("Query: ")
        if not DATABASE.exists():
            build_knowledge()
        demonstrate_retrieval(question)
        return

    if "--prompts" in sys.argv:
        for item in load_prompts():
            print(f"[{item['id']}] {item['title']}\n    {fill(item['prompt'])}\n")
        return

    if not check_dependencies():
        print("Install the dependencies before starting.")
        return

    if "--check" in sys.argv:
        code, output = test_project()
        print("\n" + output.splitlines()[0])
        sys.exit(code)

    if "--allow-dirty" not in sys.argv:
        code, status = run(["git", "status", "--porcelain"], show=False)

        if code != 0 or status.strip():
            print("Start with a clean Git working tree (or use --allow-dirty).")
            return

    if not DATABASE.exists():
        build_knowledge()

    print("\nChecking existing project...")
    code, output = test_project()

    if code != 0:
        print(output[-2000:])
        print("Fix existing errors before starting.")
        return

    task = choose_task()

    if not task.strip():
        return

    print("\nRetrieving documentation...")
    retrieve(task)

    prompt = task + project_context()

    for attempt in range(1, MAX_ATTEMPTS + 1):
        print(f"\nAttempt {attempt}/{MAX_ATTEMPTS}")

        if generate_code(prompt) != 0:
            print("Aider execution failed.")
            return

        code, output = test_project()

        if code == 0:
            print("\nAll automated checks passed.")
            break

        prompt = (
            task
            + "\nCorrect the following errors:\n"
            + output[-4000:]
            + project_context()
        )

    else:
        print("Maximum correction attempts reached.")
        print("Changes were not pushed to GitHub.")
        return

    publish(task)


if __name__ == "__main__":
    main()
