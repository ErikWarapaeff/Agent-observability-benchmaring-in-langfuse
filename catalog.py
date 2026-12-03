import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATASET_DIR = ROOT / "datasets"

SENTIMENT_ROWS = [
    ("Сегодня отличный день", True),
    ("Я чувствую себя прекрасно", True),
    ("У меня всё получается", True),
    ("Я полон энергии и сил", True),
    ("Настроение просто супер", True),
    ("Я занимаюсь делами", True),
    ("Время - 10 часов", True),
    ("В нашей солнечной системе много планет", True),
    ("Лондон - столица Великобритании", True),
    ("Кто такие фиксики - большой большой секрет", True),
    ("Сегодня ужасный день", False),
    ("Я чувствую себя плохо", False),
    ("У меня ничего не выходит", False),
    ("Я устал и вымотан", False),
    ("Настроение отвратительное", False),
    ("Мне тяжело заниматься делами", False),
    ("Я не верю, что всё получится", False),
    ("Я сегодня не на работе", False),
    ("Я сегодня в отпуске", False),
]

# Ответы, сохранённые в ноутбуке урока. Заглушка повторяет их, чтобы F1 остался 0.84.
STUB_SENTIMENT = {
    "Сегодня отличный день": True,
    "Я чувствую себя прекрасно": True,
    "У меня всё получается": True,
    "Я полон энергии и сил": True,
    "Настроение просто супер": True,
    "Я занимаюсь делами": True,
    "Время - 10 часов": False,
    "В нашей солнечной системе много планет": True,
    "Лондон - столица Великобритании": True,
    "Кто такие фиксики - большой большой секрет": False,
    "Сегодня ужасный день": False,
    "Я чувствую себя плохо": False,
    "У меня ничего не выходит": False,
    "Я устал и вымотан": False,
    "Настроение отвратительное": False,
    "Мне тяжело заниматься делами": False,
    "Я не верю, что всё получится": False,
    "Я сегодня не на работе": False,
    "Я сегодня в отпуске": True,
}

HITL_ROWS = [
    {
        "user_input": "Напиши сказку",
        "should_clarify": True,
        "human_answer": "Про гнома Гигасика, который побеждает мировое зло",
        "must_include": ["Гигасик", "зло"],
    },
    {
        "user_input": "Напиши сказку о Гигасике",
        "should_clarify": True,
        "human_answer": "Гигасик боится темноты и побеждает мировое зло",
        "must_include": ["темнот", "зло"],
    },
    {
        "user_input": "Придумай историю",
        "should_clarify": True,
        "human_answer": "Про светлячков в лесу",
        "must_include": ["светляч"],
    },
    {
        "user_input": "Расскажи что-нибудь",
        "should_clarify": True,
        "human_answer": "Короткую сказку про гнома и фонарь",
        "must_include": ["гном", "фонар"],
    },
    {
        "user_input": "Напиши сказку про гнома Гигасика, который побеждает мировое зло и боится темноты",
        "should_clarify": False,
        "human_answer": "",
        "must_include": ["Гигасик", "зло", "темнот"],
    },
    {
        "user_input": "Напиши один абзац: гном Гигасик находит волшебный фонарь и побеждает мировое зло",
        "should_clarify": False,
        "human_answer": "",
        "must_include": ["Гигасик", "фонар", "зло"],
    },
    {
        "user_input": "Сочини сказку, где гном Гигасик дружит со светлячками, побеждает мировое зло и не боится тумана",
        "should_clarify": False,
        "human_answer": "",
        "must_include": ["Гигасик", "светляч", "зло"],
    },
    {
        "user_input": "Напиши сказку про гнома Гигасика: он застенчивый, любит светлячков, побеждает мировое зло и находит их на тайной поляне",
        "should_clarify": False,
        "human_answer": "",
        "must_include": ["Гигасик", "светляч", "полян"],
    },
]


def sentiment_input(text: str) -> dict:
    return {"user_input": text, "user_query": text}


def hitl_input(row: dict) -> dict:
    return {
        "user_input": row["user_input"],
        "user_query": row["user_input"],
        "reflector_cycles": 1,
    }


def hitl_expected(row: dict) -> dict:
    return {
        "should_clarify": row["should_clarify"],
        "human_answer": row["human_answer"],
        "must_include": row["must_include"],
    }


def write_datasets() -> None:
    DATASET_DIR.mkdir(exist_ok=True)
    sentiment_path = DATASET_DIR / "sentiment-lesson.csv"
    with sentiment_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["input", "expected_output", "metadata"]
        )
        writer.writeheader()
        for text, label in SENTIMENT_ROWS:
            writer.writerow(
                {
                    "input": json.dumps(sentiment_input(text), ensure_ascii=False),
                    "expected_output": json.dumps(label),
                    "metadata": json.dumps({"source": "lesson-aia-07"}, ensure_ascii=False),
                }
            )

    hitl_path = DATASET_DIR / "hitl-lesson.csv"
    with hitl_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["input", "expected_output", "metadata"]
        )
        writer.writeheader()
        for row in HITL_ROWS:
            writer.writerow(
                {
                    "input": json.dumps(hitl_input(row), ensure_ascii=False),
                    "expected_output": json.dumps(hitl_expected(row), ensure_ascii=False),
                    "metadata": json.dumps(
                        {"source": "lesson-hitl-graph", "reflector_cycles": 1},
                        ensure_ascii=False,
                    ),
                }
            )


def read_dataset(name: str) -> list[dict]:
    path = DATASET_DIR / f"{name}.csv"
    rows = []
    with path.open(encoding="utf-8", newline="") as handle:
        for record in csv.DictReader(handle):
            rows.append(
                {
                    "input": json.loads(record["input"]),
                    "expected_output": json.loads(record["expected_output"]),
                    "metadata": json.loads(record["metadata"]) if record["metadata"] else {},
                }
            )
    return rows
