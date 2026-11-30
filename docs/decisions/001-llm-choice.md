# Decision 001: which LLM runs HiddenLink

Status: draft, to be reviewed and finalised by me. Date: 26 Nov 2026.

## Options
1. Claude Code session as the app's backend (no API key)
2. Claude API key (paid)
3. Local Ollama

## Decision
**Ollama `qwen3:8b` runs the app.** A thin interface allows a Claude API key later. Claude Code is used only as
a development assistant, never called by the running product.

## Why not option 1
- Anthropic's Claude Code legal page says developers building products or services should use API-key
  authentication, and that subscription login is meant for ordinary use of Claude Code.
  (https://code.claude.com/docs/en/legal-and-compliance)
- A reviewer could not run the project without my login.
- The `claude` command is not on this PC's path anyway.

## Why local
Free, works offline, portfolio data never leaves the machine, and a reviewer can run it.

## Probe (fictional pages, temperature 0, one run; scripts in experiments/llm_probe)

| | qwen3:4b | qwen3:8b |
|---|---|---|
| Tool choice, 8 questions | 8/8 | 8/8 |
| Extraction, first prompt, 1 page (7 checks) | 4/7 | 5/7 |
| Extraction, revised prompt, 4 pages: found | 7/7 | 7/7 |
| ... invented entries | 5 | 0 |
| ... fields correct | 20/21 | 20/21 |
| Seconds per page | 6.6 | 16.8 |
| Grounded answers, 4 questions | Reasoning text instead of an answer in the first 260 characters of all 4 | 4/4 acceptable |

## What I learned
1. **A real quote is not proof.** With the first prompt, 8b copied genuine lines that did not support its claims.
   The quote must also contain the claimed amount and factor.
2. **An entry with no amount slips past an amount check.** 4b invented entries this way on an empty page, and 4 of
   5 passed. Entries with no amount must match the factor term and go to human review.
3. Direction ("hurts / helps") failed with the first prompt when the evidence was on another line; the revised
   prompt asks for the whole page.
4. Two amounts in the same note can be confused: 8b reported the Rs 33 crore profit effect as the Rs 3,305 crore exposure.
5. "Should I sell?" was refused safely, but as "Not enough evidence", which is unhelpful. Needs its own response.

## Limits
Tiny, clean, fictional pages that were written for this probe. Real reports are messier. The revised prompt was
written after seeing page 1, so only pages 2-4 were unseen. One first-prompt check (USD hedge must be null, not 0)
was debatable. This shows feasibility, not accuracy.

## Update, 26 Nov 2026: what was finally built
| Role | Model | Why |
|---|---|---|
| Chat answers in the app | Groq `openai/gpt-oss-120b` (free tier) | Fast; tool calling; data not retained by default |
| Backup when Groq is unavailable or over its limit | Ollama `qwen3:8b` on this PC | Free, offline, private; the app says when it switched |
| Reading annual reports | Rules first, then Ollama `qwen3:8b` | Code reads tables; the model reads prose; everything is checked against the page |
| Writing code and drafting labels | Claude, as a development assistant | Never called by the running product |

Groq's free limit is 8,000 tokens a minute and 1,000 requests a day for this model, so the full evaluation runs on the local
model. Keys are kept in `.env`, which is not shared or committed.

## My decision
*Drafted by Claude at my request on 27 Nov 2026. Status: accepted.*

I chose free tools on purpose: a reviewer can run the whole project without paying or using my accounts, and portfolio data
can stay on the computer. A local backup also means the demo still works if the free cloud limit runs out or the internet
fails. The trade-off is speed: the local model needs about 37 seconds per page, so heavy jobs run overnight.

**In one line:** "The product runs on free models, a fast cloud model with a local backup, so anyone can run it and no
portfolio data has to leave the machine."
