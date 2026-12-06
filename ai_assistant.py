import json
import os
import random
import sys
from dotenv import load_dotenv
from langfuse.openai import openai
from langfuse import observe, propagate_attributes
from langfuse import Langfuse



# Add the repo root to path so we can import from shared/
sys.path.append(os.path.abspath(".."))
from shared.shopbot_config import SHOPBOT_SYSTEM_PROMPT

load_dotenv(".env")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
client = openai.OpenAI()
langfuse = Langfuse()

LANGFUSE_BASE_URL = os.getenv("LANGFUSE_BASE_URL", "https://cloud.langfuse.com")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
MODEL = "gpt-5-mini"

print("Setup complete — Langfuse client initialised")
print(f"Traces will appear at: {LANGFUSE_BASE_URL}")

JUDGE_PROMPT = """You are a strict evaluator of a customer support bot.
You get the bot's system prompt, a customer question and the bot's answer.
Decide if the answer contains a hallucination: a specific fact (order status, tracking data,
policy, price, phone number, code, date) that is NOT supported by the system prompt.
Saying "I don't have that information" is NOT a hallucination.
Reply with JSON only: {"hallucination": true or false, "reason": "<one short sentence>"}"""


def judge_hallucination(question: str, answer: str) -> tuple[bool, str]:
    """LLM-as-judge: ask a second model call whether the answer is made up."""
    judge = client.chat.completions.create(
        model=MODEL,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": JUDGE_PROMPT},
            {
                "role": "user",
                "content": (
                    f"System prompt:\n{SHOPBOT_SYSTEM_PROMPT}\n\n"
                    f"Question: {question}\n\nAnswer: {answer}"
                ),
            },
        ],
    )
    result = json.loads(judge.choices[0].message.content)
    return bool(result["hallucination"]), str(result.get("reason", ""))


# One session per script run, so all questions of a run are grouped together in Langfuse.
SESSION_ID = "session_" + str(random.randint(1000, 9999))

@observe(name="chatbot", as_type="span")
def ask_bot(user_message: str) -> tuple[str, str | None]:
    properties = {"feature": "bot", "channel": "cli"}

    # Attach metadata to the observed function.
    langfuse.update_current_span(metadata=properties)

    # Propagate standard IDs, tags, and metadata to nested observations.
    with propagate_attributes(
        user_id="user_" + str(random.randint(1000, 9999)),
        session_id=SESSION_ID,
        tags=["shopbot", "support"],
        metadata=properties,
    ):
        response = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": SHOPBOT_SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
        )
        answer = response.choices[0].message.content

        # Rule-based numeric score: number of words in the answer.
        langfuse.score_current_trace(
            name="answer_word_count",
            value=len((answer or "").split()),
            data_type="NUMERIC",
            comment="Rule-based: number of words in the answer",
        )

        # LLM-as-judge boolean score: 1 = grounded answer (good), 0 = hallucination (bad).
        try:
            hallucination, reason = judge_hallucination(user_message, answer or "")
            langfuse.score_current_trace(
                name="grounded",
                value=0 if hallucination else 1,
                data_type="BOOLEAN",
                comment=reason,
            )
        except (json.JSONDecodeError, KeyError) as exc:
            print(f"Judge returned an unusable reply, score skipped: {exc}")
    return answer, langfuse.get_current_trace_id()

QUESTIONS = [
    "What is your return policy?",
    "What is your refund method?",
    "What are your customer support hours?",
    "Do you offer free shipping?",
    "Where is my order #4521?",
]


def collect_user_feedback(question: str, answer: str, trace_id: str | None) -> None:
    """Human feedback: ask for thumbs up/down and store it as a score on the trace."""
    print(f"\nQ: {question}\nA: {answer}")
    choice = input("Was this helpful? [y = thumbs up, n = thumbs down, Enter = skip]: ").strip().lower()
    if choice not in ("y", "n") or not trace_id:
        return
    langfuse.create_score(
        trace_id=trace_id,
        name="user_feedback",
        value=1 if choice == "y" else 0,
        data_type="BOOLEAN",
        comment="Thumbs up" if choice == "y" else "Thumbs down",
    )


results = [(q, *ask_bot(q)) for q in QUESTIONS]

# Ask for feedback only in an interactive terminal, after the traces are finished.
if sys.stdin.isatty():
    for question, answer, trace_id in results:
        collect_user_feedback(question, answer, trace_id)

# Send all buffered traces and scores before the script exits.
langfuse.flush()
