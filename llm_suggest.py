"""Ask Claude who or what a street is named after, as a suggestion for a person to check.

The answers go to gender_data/llm_suggestions.csv. This script never changes
classified.csv or label_corrections.csv: a label only changes when you copy a
suggestion you agree with into label_corrections.csv yourself.

Nothing else in the project needs this script, and it costs money to run.

Usage:
    python llm_suggest.py                         # the names marked "unconfirmed" in needs_review.csv
    python llm_suggest.py --names "Gretha laan"   # specific names, spelt as in classified.csv
    python llm_suggest.py --dry-run               # show what would be sent, without calling the API

Sign-in: `ant auth login` (browser sign-in to the Claude Console), or set ANTHROPIC_API_KEY.
"""

import argparse
import datetime
import re
import sys
from pathlib import Path
from typing import Literal

import anthropic
import pandas as pd
from pydantic import BaseModel

from classify import CATEGORIES, GENDERS, display_name

MODEL = "claude-opus-5-5"
PRICE_PER_MILLION = {"input": 4.00, "output": 20.00}   # claude-opus-5-5, USD; a fallback model may cost more
HERE = Path(__file__).parent
REVIEW = HERE / "gender_data" / "needs_review.csv"
LABELS = HERE / "classified.csv"
OUT = HERE / "gender_data" / "llm_suggestions.csv"
STREET_TYPES = (r"straat|brug|singel|burgwal|hofje|hof|plein|gracht|laantje|laan|weg|boulevard|steeg|gouw|pad|park|"
                r"baan|plantsoen|toren|berg|veld|dreef|dorp|dijk|kade|sloot|kanaal|eiland|markt|pier|haven|tunnel")

SYSTEM = f"""You help label Amsterdam street names for a project that counts how many streets are named after women.

For each street, say who or what it is named after, then pick a gender and a group.

Groups: {", ".join(CATEGORIES)}.
- "human" means the street is named directly after one real person, or a named character or god. Gender is then "male" or "female". A street named after a group of women is "female".
- For every other group, gender is "unknown".
- A street named after a building, gate, convent, museum, tunnel or other place is "Place", even if that place was itself named after a person.
- A street named after a family, dynasty or married couple is "Dynasties and couples".
- A street named after a play, novel or other work is "Work".
- General titles (admiral, mayor, king) without one specific person are "other".

Be honest about uncertainty. If you don't know who a street is named after, say "unknown" as the namesake, give your best guess of the gender only if the name itself makes it clear, and set confidence to "low". Never invent a biography.
"""


class Suggestion(BaseModel):
    namesake: str                 # who or what the street is named after, or "unknown"
    gender: Literal[GENDERS]
    classification: Literal[CATEGORIES]
    reason: str                   # one or two sentences: what the answer is based on
    confidence: Literal["high", "medium", "low"]


def street_name(road_name):
    """How the street is written in Dutch: 'Gretha laan' -> 'Grethalaan'."""
    return re.sub(r"\s+(" + STREET_TYPES + r")(?=$|[\s-])", r"\1", display_name(road_name), flags=re.I)


def question(road_name, register_text):
    text = f"Street: {street_name(road_name)} (Amsterdam area)\n"
    if isinstance(register_text, str) and register_text.strip():
        text += f"Description in Amsterdam's street-name register: {register_text.strip()}\n"
    else:
        text += "Amsterdam's street-name register gives no description for this street.\n"
    return text


def ask(client, road_name, register_text, effort):
    response = client.beta.messages.parse(
        model=MODEL,
        max_tokens=16000,
        system=SYSTEM,
        messages=[{"role": "user", "content": question(road_name, register_text)}],
        output_format=Suggestion,
        output_config={"effort": effort},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",       # if Claude declines, the API retries on the model Anthropic recommends
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        return None, response
    return response.parsed_output, response


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--names", nargs="+", help="road_name values as spelt in classified.csv")
    parser.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    parser.add_argument("--dry-run", action="store_true", help="print the questions; don't call the API")
    args = parser.parse_args()

    labels = pd.read_csv(LABELS).set_index("road_name")
    review = pd.read_csv(REVIEW).set_index("road_name")
    names = args.names or review.index[review.status == "unconfirmed"].tolist()
    unknown = [n for n in names if n not in labels.index]
    if unknown:
        sys.exit(f"Not in classified.csv (check the spelling, e.g. 'Gretha laan'): {unknown}")

    print(f"{len(names)} street(s), model {MODEL}, effort {args.effort}\n")
    if args.dry_run:
        for n in names:
            print(question(n, review.register_text.get(n)))
        return

    client = anthropic.Anthropic()
    rows, tokens_in, tokens_out = [], 0, 0
    for n in names:
        try:
            answer, response = ask(client, n, review.register_text.get(n), args.effort)
        except anthropic.AuthenticationError:
            sys.exit("Not signed in. Run `ant auth login`, or set ANTHROPIC_API_KEY, and try again.")
        except anthropic.PermissionDeniedError as e:
            sys.exit(f"Your account can't use this model or feature: {e.message}")
        except anthropic.RateLimitError:
            sys.exit("Rate limited even after retries. Wait a minute and run it again.")
        except anthropic.APIStatusError as e:
            sys.exit(f"API error {e.status_code}: {e.message}")
        except anthropic.APIConnectionError:
            sys.exit("Couldn't reach the API. Check your internet connection.")
        tokens_in += response.usage.input_tokens
        tokens_out += response.usage.output_tokens

        current_gender, current_class = labels.loc[n, "gender"], labels.loc[n, "classification"]
        row = dict(road_name=n, street=street_name(n), current_gender=current_gender,
                   current_classification=current_class, model=response.model,
                   date=datetime.date.today().isoformat())
        if answer is None:
            row.update(namesake="", gender="", classification="", confidence="",
                       reason="Claude declined to answer", agrees_with_current="")
        else:
            row.update(answer.model_dump())
            if (answer.classification == "human") != (answer.gender in ("male", "female")):
                row["reason"] = "CHECK: group and gender don't fit together. " + row["reason"]
            row["agrees_with_current"] = (answer.gender, answer.classification) == (current_gender, current_class)
        rows.append(row)
        print(f"{row['street']}: {row['gender'] or '-'} / {row['classification'] or '-'} "
              f"({row['confidence'] or 'no answer'}) - {row['namesake'] or row['reason']}")

    new = pd.DataFrame(rows)
    out = pd.concat([pd.read_csv(OUT), new]) if OUT.exists() else new   # keep earlier runs
    out.to_csv(OUT, index=False)
    cost = (tokens_in * PRICE_PER_MILLION["input"] + tokens_out * PRICE_PER_MILLION["output"]) / 1e6
    print(f"\nSaved {len(new)} suggestion(s) to {OUT.relative_to(HERE)}")
    print(f"Tokens: {tokens_in:,} in, {tokens_out:,} out (about ${cost:.2f})")
    print("Nothing was relabelled. Check each suggestion before copying it into label_corrections.csv.")


if __name__ == "__main__":
    main()
