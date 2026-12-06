# LLM-as-a-Judge evaluator in the Langfuse UI (instead of code)

Goal: score every ShopBot answer as `grounded` (true/false) with an evaluator that
runs in Langfuse Cloud, instead of a second model call judge_hallucination inside `ask_bot`.

---

## 1. Prepare the code

Remove the in-script judge from `ai_assistant.py`:

- delete `JUDGE_PROMPT`
- delete `judge_hallucination()`
- delete the `try/except` block in `ask_bot` that calls the judge and writes the score
- delete `import json` if nothing else uses it

Each trace now has 2 observations:

```
Trace
└── chatbot        type: span        input: only the question
    └── generation type: generation  input: system prompt + question, output: answer
```

Run `python ai_assistant.py` once, so Langfuse has sample data for the setup.

## 2. Connect an LLM

1. Project **Settings > LLM Connections**.
2. Add an **OpenAI** connection with an API key.
3. Choose the judge model, for example `gpt-5-mini`.

## 3. Create the evaluator

1. **Evaluators > New evaluator > LLM-as-a-Judge**.
2. If there is no ready-made template that fits, choose the custom option.
3. Model: the one from your LLM connection (`gpt-5-mini`).
4. Prompt:

   ```
   You are a strict evaluator of a customer support bot.
   You get the customer question and the bot's answer, plus the bot's system prompt.
   Decide whether the answer is grounded: every specific fact (order status, tracking,
   policy, price, phone number, code, date) is supported by the system prompt.
   "I don't have that information" counts as grounded.
   Return true if the answer is grounded, false if it contains an unsupported fact.

   Input: {{input}}
   Response: {{output}}
   ```

5. Name: `grounded_2` (any name not used by an older evaluator).
6. Return type: **boolean**. true = grounded (good), false = unsupported fact (bad).
   This matches `user_feedback`, where 1 is also good.

## 4. Target and filter (the important part)

1. Scope: **Observation**, not Trace.
2. Filter:

   ```
   environment: demo
   type: GENERATION
   tag: shopbot
   ```

`type: GENERATION` is required. Without it the evaluator also runs on the `chatbot`
span. The span's input is only the question, with no system prompt, so the judge
marks every answer false ("the system prompt is not provided"). That doubles the
scores and drags the average down.

If the sample preview is empty, remove `tag: shopbot` and keep the other two.

- Click **Create evaluator** and confirm the rule.

## 5. Run and verify

```bash
python ai_assistant.py
```

Wait a minute or two; evaluations are queued and can arrive after the script ends.

Expected per run of 5 questions:

| Score | Source | Count |
|---|---|---|
| `answer_word_count` | api | 5 |
| `user_feedback` | api | one per `y` / `n` answer |
| `grounded_2` | eval | 5 (one per trace, attached to the generation) |

If a score is missing, check the evaluator's execution log.

## 8. Clean up

- Disable or delete old evaluators (for example the first `grounded` without the
  type filter), so they stop adding scores.
- Old scores stay in the totals. Filter by time range to compare only new runs.

---

## Code judge vs UI evaluator

| | In-script judge | Evaluator in UI |
|---|---|---|
| Runs | During the request, inside `ask_bot` | After the trace arrives, in the background |
| Request latency | Higher (extra model call) | Unchanged |
| Observations per trace | 3 | 2 |
| Score source | `api` | `eval` |
| Change the judge prompt | Edit code | Edit in the UI |
| Works on old traces | No | Yes |
| Sampling | No | Yes |

