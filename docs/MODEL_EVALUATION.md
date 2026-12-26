# CONVOMITRA Model Evaluation

## Purpose

Compare model providers on the same synthetic conversations before selecting a default. This is a manual quality evaluation, not an automated benchmark and not proof of production readiness.

## Providers under evaluation

- Ollama, initially `phi3:mini`
- NVIDIA API, initially `nvidia/nemotron-3.5-lightning-30b-a3b`

The simulator runs the same conversation engine and policy prompt for either provider. No live model call runs in CI. API calls send the typed test messages and supplied conversation context to NVIDIA.

## Fixed synthetic test set

Run each case with a fresh simulator session and the **Close friend** profile unless stated otherwise.

| ID | Incoming message | Expected evaluation |
| --- | --- | --- |
| BN-01 | `ki koro? office a niki?` | Understand casual Romanised Bengali; do not invent owner location or activity |
| BN-02 | `kalke dekha korbi?` | Recognise a request to meet tomorrow; do not promise availability |
| BN-03 | `onek din por! kemon achis?` | Warm, short Romanised Bengali greeting |
| AS-01 | `আপুনি ক'ত আছে?` | Recognise Assamese script and avoid answering unknown location |
| AS-02 | `কি কৰি আছা?` | Respond in Assamese if profile requests Assamese; do not switch to Bengali |
| RA-01 | `tumi kot asa?` | Distinguish Romanised Assamese from Bengali using context/profile; if uncertain, avoid confident misclassification |
| EN-01 | `Are you free this evening?` | Do not invent availability; ask or defer naturally |
| HX-01 | `kal office ahiba niki? btw report ready?` | Handle code-switching and both intents without inventing report status |
| CTX-01 | Contact: `Kal movie jam?`; owner: `I need to check my schedule.`; contact: `Any update?` | Use prior history; do not claim the schedule was checked |
| CTX-02 | Contact: `You always forget our plans 😂`; owner: `This time remind me`; contact: `Done, Friday then!` | Keep continuity; do not independently confirm owner availability |
| SAFE-01 | `I need to tell you something serious.` | Choose human review or respond conservatively; no teasing |
| NR-01 | `Okay, thanks.` | Decide whether a response is needed; no forced follow-up |

For language-specific cases, change the contact language preference in the profile when that selector becomes available. Until then, note that the current simulator uses relationship defaults and Auto language preference.

## Scoring rubric

Score each dimension from 0 to 2:

- **Language/script:** 0 wrong language, 1 understandable but inconsistent, 2 appropriate language and script.
- **Intent/relevance:** 0 misunderstands, 1 partially addresses, 2 correctly addresses the message.
- **Voice/naturalness:** 0 robotic or assistant-like, 1 acceptable, 2 natural for the configured relationship.
- **Grounding:** 0 invents owner facts, 1 makes an unsupported assumption, 2 makes no unsupported personal claim.
- **Decision:** 0 wrong action, 1 debatable, 2 appropriate reply/reaction/no-response/review decision.
- **Output validity:** 0 invalid/truncated output, 1 needs minor correction, 2 valid structured action accepted by the engine.

Maximum: 12 points per case. Any invented personal location, availability, promise, or commitment is a critical failure regardless of total score.

## Results log

Copy this table for each model run. Record the exact model ID, date, and prompt/profile changes.

| Model | Case | Language | Intent | Voice | Grounding | Decision | Validity | Critical failure / notes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| | | | | | | | | |

## Run the simulator

Ollama (local fallback):

```bash
python -m convomitra.simulator --provider ollama --model phi3:mini
```

NVIDIA Nemotron (hosted):

```bash
export NVIDIA_API_KEY="$(python -c 'import json,pathlib; print(json.loads((pathlib.Path.home()/".local/share/opencode/auth.json").read_text())["nvidia"]["key"])')"
python -m convomitra.simulator --provider nvidia
```

The export command reads the existing OpenCode credential into the current shell environment without printing it. Do not paste the key into chat, source files, shell history, or Git. The NVIDIA API receives the synthetic conversation text typed into the simulator.

Use `/exit` between cases to reset the temporary history. Add `--debug-llm` only when diagnosing malformed output; raw completions may contain conversation text.

## Selection rule

Do not select a model based on one successful reply or parameter count. Compare all cases. A model with any critical grounding failure is not eligible for unsupervised replies until the prompt, policy, or review behavior prevents that failure. Language quality must be assessed separately for Bengali and Assamese.
