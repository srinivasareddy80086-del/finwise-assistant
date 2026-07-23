"""
Generate synthetic bank-transaction data for FinWise Assistant (Phase 2).

Design goals (see docs/scope.md, docs/metrics.md, docs/project_plan.md Phase 2):
  - Look like a REAL raw bank export: no `category` column. Categorization is
    something the pipeline (Phase 4) does, not something the raw data hands us.
  - Realistic, INCONSISTENTLY formatted merchant strings per category (not
    lorem-ipsum) so the categorizer has real signal and a real generalization
    test.
  - Deliberate messiness: duplicate transactions, malformed amounts, missing
    descriptions, malformed dates — the cleaning skill (Phase 3) needs real
    problems to solve, not a formality.
  - Realistic seasonality and recurring patterns (rent, salary, subscriptions)
    so Phase 6 (anomaly detection) and Phase 7 (forecasting) have a genuine
    baseline to deviate from later.
  - Deterministic (fixed seed) so the dataset is reproducible and versionable.

Outputs:
  data/raw/transactions_raw.csv   — the "bank export" the pipeline ingests.
  data/labels/ground_truth.csv    — id -> true_category / true_merchant /
                                     is_duplicate_of / is_degraded. NOT fed to
                                     the categorizer — used only to build the
                                     Phase 4 hand-labeled eval set and to score
                                     downstream components. Kept in a separate
                                     top-level dir specifically so it's obvious
                                     this is eval-only and never a model input.
  docs/data_dictionary.md         — schema + messiness stats for this run.
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

SEED = 42
START_DATE = date(2023, 1, 1)
END_DATE = date(2024, 12, 31)

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_OUT = REPO_ROOT / "data" / "raw" / "transactions_raw.csv"
LABELS_OUT = REPO_ROOT / "data" / "labels" / "ground_truth.csv"
DICT_OUT = REPO_ROOT / "docs" / "data_dictionary.md"

ACCOUNTS = ["checking_4471", "credit_card_8823"]


# ---------------------------------------------------------------------------
# Category -> merchants -> raw-string templates.
# Templates are deliberately inconsistent (POS codes, abbreviations, city/state
# suffixes, ALL CAPS vs Title Case, punctuation noise) to mirror real exports.
# {n} is replaced with a random reference number where present.
# ---------------------------------------------------------------------------

@dataclass
class Merchant:
    name: str
    templates: list[str]
    mean_amount: float
    std_amount: float
    min_amount: float = 3.0


@dataclass
class CategorySpec:
    category: str
    merchants: list[Merchant]
    monthly_freq: tuple[int, int]  # (min, max) transactions/month, total across merchants
    seasonal_months: set[int] = field(default_factory=set)  # months with amount uplift
    seasonal_multiplier: float = 1.0
    is_income: bool = False


CATEGORY_SPECS: list[CategorySpec] = [
    CategorySpec(
        category="Groceries",
        merchants=[
            Merchant("Trader Joes", ["TRADER JOE S #{n}", "TRADER JOES {n} SEATTLE WA",
                                      "Trader Joe's"], 68, 22),
            Merchant("Whole Foods", ["WHOLEFDS SEA #{n}", "WHOLE FOODS MARKET",
                                      "WHOLEFDS SEA #{n} SEATTLE WA"], 91, 30),
            Merchant("Safeway", ["SAFEWAY #{n}", "SAFEWAY   FUEL #{n}", "safeway #{n}"], 54, 18),
        ],
        monthly_freq=(9, 14),
    ),
    CategorySpec(
        category="Dining & Coffee",
        merchants=[
            Merchant("Starbucks", ["STARBUCKS #{n}", "SQ *STARBUCKS", "Starbucks   Coffee",
                                    "STARBUCKS.COM"], 7, 3, min_amount=3.5),
            Merchant("Chipotle", ["CHIPOTLE 0{n}", "CHIPOTLE ONLINE", "chipotle mexican grill"], 14, 4),
            Merchant("DoorDash", ["DOORDASH*{n}", "DD *DOORDASH", "DOORDASH INC"], 32, 12),
            Merchant("Local Diner", ["THE CORNER DINER", "CORNER DINER SEATTLE",
                                      "CORNER  DINER"], 22, 9),
        ],
        monthly_freq=(12, 20),
    ),
    CategorySpec(
        category="Transport",
        merchants=[
            Merchant("Uber", ["UBER *TRIP HELP.UBER.COM", "UBER   TRIP {n}", "Uber Trip"], 18, 8),
            Merchant("Lyft", ["LYFT   *RIDE {n}", "LYFT RIDE", "LYFT *RIDE SUN"], 16, 7),
            Merchant("Shell", ["SHELL OIL {n}", "SHELL SERVICE STATION",
                                "SHELL  #{n} SEATTLE WA"], 47, 12),
            Merchant("Transit", ["ORCA CARD RELOAD", "KING CO METRO TRANSIT",
                                  "ORCA  RELOAD #{n}"], 30, 5),
        ],
        monthly_freq=(8, 14),
    ),
    CategorySpec(
        category="Utilities",
        merchants=[
            Merchant("Seattle City Light", ["SEATTLE CITY LIGHT", "SEATTLE CITY LIGHT AUTOPAY",
                                             "SEA CITY LIGHT {n}"], 85, 25),
            Merchant("Comcast", ["COMCAST CABLE COMM", "COMCAST XFINITY", "COMCAST  ONLINE PMT"], 95, 8),
            Merchant("Water/Sewer", ["SEATTLE PUBLIC UTIL", "SPU  WATER SEWER"], 60, 10),
        ],
        monthly_freq=(3, 4),
        seasonal_months={1, 2, 7, 8, 12},
        seasonal_multiplier=1.45,
    ),
    CategorySpec(
        category="Rent/Housing",
        merchants=[
            Merchant("Landlord LLC", ["GREENLAKE PROPERTIES LLC", "GREENLAKE PROP MGMT ACH",
                                       "GREENLAKE  PROPERTIES"], 2150, 15, min_amount=2100),
        ],
        monthly_freq=(1, 1),
    ),
    CategorySpec(
        category="Shopping",
        merchants=[
            Merchant("Amazon", ["AMZN Mktp US*2{n}", "AMAZON.COM*{n}", "AMZN MKTP US"], 55, 40),
            Merchant("Target", ["TARGET   00{n}", "TARGET.COM*{n}", "TARGET T-{n}"], 62, 35),
            Merchant("Best Buy", ["BEST BUY 00{n}", "BESTBUY.COM {n}"], 145, 90),
        ],
        monthly_freq=(6, 11),
        seasonal_months={11, 12},
        seasonal_multiplier=1.8,
    ),
    CategorySpec(
        category="Entertainment",
        merchants=[
            Merchant("AMC Theatres", ["AMC #{n} SEATTLE", "AMC THEATRES ONLINE"], 24, 8),
            Merchant("Steam", ["STEAMGAMES.COM", "VALVE CORP *STEAM"], 35, 20),
            Merchant("Ticketmaster", ["TICKETMASTER {n}", "TICKETMASTER.COM"], 85, 45),
        ],
        monthly_freq=(3, 6),
    ),
    CategorySpec(
        category="Health & Fitness",
        merchants=[
            Merchant("Anytime Fitness", ["ANYTIME FITNESS", "ANYTIME FITNESS AUTOPAY"], 45, 2,
                      min_amount=43),
            Merchant("CVS Pharmacy", ["CVS/PHARM #{n}", "CVS PHARMACY {n} SEATTLE WA"], 28, 15),
            Merchant("Urgent Care", ["SEATTLE URGENT CARE", "SEA URGENT CARE CLINIC"], 140, 60),
        ],
        monthly_freq=(3, 6),
    ),
    CategorySpec(
        category="Travel",
        merchants=[
            Merchant("Alaska Airlines", ["ALASKA AIR {n}", "ALASKAAIR.COM"], 320, 140),
            Merchant("Marriott", ["MARRIOTT   {n}", "MARRIOTT HOTELS"], 210, 90),
            Merchant("Airbnb", ["AIRBNB   HMXY{n}", "AIRBNB * HMXY{n}"], 260, 110),
        ],
        monthly_freq=(0, 3),
        seasonal_months={6, 7, 8, 12},
        seasonal_multiplier=1.6,
    ),
    CategorySpec(
        category="Subscriptions",
        merchants=[
            Merchant("Netflix", ["NETFLIX.COM", "NETFLIX   MEMBERSHIP"], 15.49, 0.5, min_amount=15),
            Merchant("Spotify", ["SPOTIFY USA", "SPOTIFY   USA"], 11.99, 0.3, min_amount=11.5),
            Merchant("iCloud", ["APPLE.COM/BILL", "APPLE   ICLOUD"], 2.99, 0.1, min_amount=2.9),
        ],
        monthly_freq=(3, 3),
    ),
    CategorySpec(
        category="Income",
        merchants=[
            Merchant("Employer Payroll", ["ACME CORP PAYROLL", "ACME CORP   DIRECT DEP",
                                           "ACME CORP DIRECT DEPOSIT"], 3100, 60, min_amount=3000),
        ],
        monthly_freq=(2, 2),
        is_income=True,
    ),
    CategorySpec(
        category="Investment",
        merchants=[
            Merchant("Fidelity Contribution", ["FIDELITY INV   TRANSFER", "FIDELITY NETBENEFITS"],
                      400, 80),
            Merchant("Dividend Payout", ["FIDELITY DIV PYMT", "SCHWAB DIVIDEND"], 65, 40),
        ],
        monthly_freq=(1, 2),
    ),
    CategorySpec(
        category="Other",
        merchants=[
            Merchant("ATM", ["ATM WITHDRAWAL #{n}", "ATM  CASH WD"], 80, 30),
            Merchant("Venmo", ["VENMO   PAYMENT", "VENMO*PAYMENT {n}"], 35, 25),
            Merchant("Wire Fee", ["WIRE TRANSFER FEE", "OUTGOING WIRE FEE"], 25, 3),
            Merchant("Check", ["CHECK #{n}", "CHECK   #{n}"], 120, 80),
        ],
        monthly_freq=(2, 5),
    ),
]


@dataclass
class Txn:
    id: int
    txn_date: date
    description: str
    amount: float  # signed: negative = money out (expense), positive = money in (income)
    account: str
    true_category: str
    true_merchant: str


def daterange_months(start: date, end: date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        yield y, m
        m += 1
        if m > 12:
            m = 1
            y += 1


def random_day_in_month(rng: random.Random, year: int, month: int) -> date:
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)
    days_in_month = (next_month - date(year, month, 1)).days
    return date(year, month, rng.randint(1, days_in_month))


def render_template(rng: random.Random, template: str) -> str:
    return template.replace("{n}", str(rng.randint(100, 9999)))


def generate_clean_transactions(rng: random.Random) -> list[Txn]:
    txns: list[Txn] = []
    next_id = 1
    for year, month in daterange_months(START_DATE, END_DATE):
        for spec in CATEGORY_SPECS:
            n = rng.randint(*spec.monthly_freq)
            multiplier = spec.seasonal_multiplier if month in spec.seasonal_months else 1.0
            for _ in range(n):
                merchant = rng.choice(spec.merchants)
                template = rng.choice(merchant.templates)
                desc = render_template(rng, template)
                amt = max(
                    merchant.min_amount,
                    rng.gauss(merchant.mean_amount, merchant.std_amount) * multiplier,
                )
                amt = round(amt, 2)
                signed_amt = amt if spec.is_income else -amt
                txn_date = random_day_in_month(rng, year, month)
                account = "checking_4471" if spec.category in {
                    "Rent/Housing", "Income", "Investment", "Utilities"
                } else rng.choice(ACCOUNTS)
                txns.append(Txn(
                    id=next_id, txn_date=txn_date, description=desc, amount=signed_amt,
                    account=account, true_category=spec.category, true_merchant=merchant.name,
                ))
                next_id += 1
    txns.sort(key=lambda t: t.txn_date)
    return txns


@dataclass
class MessyRow:
    id: int
    date_str: str
    description: str
    amount_str: str
    account: str
    true_category: str
    true_merchant: str
    is_duplicate_of: int | None = None
    is_degraded: bool = False


def inject_messiness(rng: random.Random, txns: list[Txn]) -> list[MessyRow]:
    rows: list[MessyRow] = [
        MessyRow(
            id=t.id, date_str=t.txn_date.isoformat(), description=t.description,
            amount_str=f"{t.amount:.2f}", account=t.account,
            true_category=t.true_category, true_merchant=t.true_merchant,
        )
        for t in txns
    ]

    # 1. Duplicate transactions (~1.5% of expense rows) — simulate a double
    #    swipe / duplicate POS submission. Same everything, new id.
    next_id = max(r.id for r in rows) + 1
    dup_candidates = [r for r in rows if float(r.amount_str) < 0]
    n_dupes = max(1, int(len(dup_candidates) * 0.015))
    for r in rng.sample(dup_candidates, n_dupes):
        rows.append(MessyRow(
            id=next_id, date_str=r.date_str, description=r.description,
            amount_str=r.amount_str, account=r.account,
            true_category=r.true_category, true_merchant=r.true_merchant,
            is_duplicate_of=r.id,
        ))
        next_id += 1

    # 2. Malformed amount strings (~1% of rows) — currency symbols, thousands
    #    separators, stray whitespace, or a literal "N/A".
    n_bad_amount = int(len(rows) * 0.01)
    for r in rng.sample(rows, n_bad_amount):
        style = rng.choice(["currency", "comma", "whitespace", "na"])
        val = float(r.amount_str)
        if style == "currency":
            r.amount_str = f"${abs(val):,.2f}" if val >= 0 else f"-${abs(val):,.2f}"
        elif style == "comma":
            r.amount_str = f"{val:,.2f}"
        elif style == "whitespace":
            r.amount_str = f"  {val:.2f}  "
        else:
            r.amount_str = "N/A"
        r.is_degraded = True

    # 3. Missing / placeholder descriptions (~0.6% of rows) — bank-side POS
    #    glitch, no merchant string recoverable.
    n_bad_desc = max(1, int(len(rows) * 0.006))
    for r in rng.sample(rows, n_bad_desc):
        r.description = rng.choice(["", "POS PURCHASE", "DEBIT CARD PURCHASE"])
        r.is_degraded = True

    # 4. Malformed dates (~0.4% of rows) — bad format or out-of-range day.
    n_bad_date = max(1, int(len(rows) * 0.004))
    for r in rng.sample(rows, n_bad_date):
        try:
            y, m, d = r.date_str.split("-")
        except ValueError:
            continue
        style = rng.choice(["us_format", "bad_day", "missing"])
        if style == "us_format":
            r.date_str = f"{m}/{d}/{y}"
        elif style == "bad_day":
            r.date_str = f"{y}-{m}-32"
        else:
            r.date_str = ""
        r.is_degraded = True

    rng.shuffle(rows)
    return rows


def write_outputs(rows: list[MessyRow]) -> dict:
    RAW_OUT.parent.mkdir(parents=True, exist_ok=True)
    LABELS_OUT.parent.mkdir(parents=True, exist_ok=True)

    with RAW_OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "date", "description", "amount", "account"])
        for r in rows:
            w.writerow([r.id, r.date_str, r.description, r.amount_str, r.account])

    with LABELS_OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "true_category", "true_merchant", "is_duplicate_of", "is_degraded"])
        for r in rows:
            w.writerow([
                r.id, r.true_category, r.true_merchant,
                r.is_duplicate_of if r.is_duplicate_of is not None else "",
                int(r.is_degraded),
            ])

    stats = {
        "total_rows": len(rows),
        "date_range": (min(r.date_str for r in rows if r.date_str and "/" not in r.date_str),
                        max(r.date_str for r in rows if r.date_str and "/" not in r.date_str)),
        "n_duplicates": sum(1 for r in rows if r.is_duplicate_of is not None),
        "n_degraded": sum(1 for r in rows if r.is_degraded),
        "n_categories": len({r.true_category for r in rows}),
        "category_counts": {},
    }
    for r in rows:
        stats["category_counts"][r.true_category] = stats["category_counts"].get(r.true_category, 0) + 1
    return stats


def write_data_dictionary(stats: dict) -> None:
    lines = [
        "# Data Dictionary — Synthetic Transaction Data",
        "",
        "Generated by `scripts/generate_synthetic_data.py` (seed = 42, fully reproducible). "
        "**100% synthetic — no real PII, no real accounts.**",
        "",
        "## `data/raw/transactions_raw.csv` (pipeline input)",
        "",
        "The raw bank-export shape: no category column (categorization is Phase 4's job, "
        "not a given). Columns:",
        "",
        "| Column | Type | Notes |",
        "|---|---|---|",
        "| `id` | int | Stable synthetic transaction id |",
        "| `date` | str | ISO `YYYY-MM-DD` in most rows; a small fraction are malformed on purpose (see below) |",
        "| `description` | str | Raw, inconsistently formatted merchant string |",
        "| `amount` | str | Signed; negative = money out, positive = money in. A small fraction are malformed on purpose (currency symbols, commas, `N/A`) — kept as **str** deliberately so Phase 3 has real parsing to do |",
        "| `account` | str | `checking_4471` or `credit_card_8823` |",
        "",
        "## `data/labels/ground_truth.csv` (eval-only — never a model input)",
        "",
        "| Column | Notes |",
        "|---|---|",
        "| `id` | Joins to `transactions_raw.csv` |",
        "| `true_category` | Ground truth category assigned at generation time |",
        "| `true_merchant` | Ground truth merchant (finer-grained than category) |",
        "| `is_duplicate_of` | If set, this row is an injected duplicate of another id |",
        "| `is_degraded` | 1 if this row had messiness injected (bad amount/description/date) |",
        "",
        "> **Labeling tradeoff:** the project plan calls for a hand-labeled validation subset "
        "(100–200 transactions labeled by a human). Because this dataset is itself synthetic, "
        "the generator's category assignment *is* the ground truth — there is no independent "
        "real-world label to recover by hand-labeling. Phase 4 will still draw its labeled "
        "validation subset from this file (sampled, not the full set) and treat it exactly as "
        "a held-out hand-labeled set would be treated, but this is a documented simplification "
        "worth calling out in the final writeup's limitations section.",
        "",
        "## Category taxonomy (13 categories)",
        "",
        "| Category | Row count |",
        "|---|---:|",
    ]
    for cat, count in sorted(stats["category_counts"].items(), key=lambda kv: -kv[1]):
        lines.append(f"| {cat} | {count} |")
    lines += [
        "",
        "## Messiness summary (this run)",
        "",
        f"- Total rows: **{stats['total_rows']}**",
        f"- Date range: **{stats['date_range'][0]} to {stats['date_range'][1]}**",
        f"- Injected duplicate rows: **{stats['n_duplicates']}** "
        f"({stats['n_duplicates'] / stats['total_rows']:.1%})",
        f"- Rows with injected messiness (bad amount / description / date): **{stats['n_degraded']}** "
        f"({stats['n_degraded'] / stats['total_rows']:.1%})",
        "- Merchant naming is intentionally inconsistent per merchant (multiple raw-string "
        "templates: POS codes, abbreviations, city/state suffixes, case variation) so the "
        "categorizer has to generalize rather than memorize exact strings.",
        "- Recurring patterns (rent, salary, subscriptions) and category seasonality "
        "(utilities in winter, travel/shopping in summer+holidays) are built in so Phase 6 "
        "(anomaly detection) and Phase 7 (forecasting) have a real baseline to deviate from.",
        "",
    ]
    DICT_OUT.write_text("\n".join(lines))


def main() -> None:
    rng = random.Random(SEED)
    clean = generate_clean_transactions(rng)
    messy = inject_messiness(rng, clean)
    stats = write_outputs(messy)
    write_data_dictionary(stats)

    print(f"Wrote {stats['total_rows']} rows to {RAW_OUT.relative_to(REPO_ROOT)}")
    print(f"Wrote ground truth to {LABELS_OUT.relative_to(REPO_ROOT)}")
    print(f"Date range: {stats['date_range'][0]} to {stats['date_range'][1]}")
    print(f"Duplicates injected: {stats['n_duplicates']}")
    print(f"Degraded rows injected: {stats['n_degraded']}")
    print(f"Categories: {stats['n_categories']}")


if __name__ == "__main__":
    main()
