"""Seeded data generators for the mutation benchmark (author-written, no external data).

Every generator returns {table_name: (header, rows)} with rows as lists of str/None
(None is written as an empty CSV field = NULL). All randomness comes from
random.Random(seed), so the CSVs are byte-identical on every run.

Realism choices (deliberate, so a "first 50 rows" sample is what a user would really have):
  * rows are in id order and ids grow with time, so the first rows are the oldest;
  * a child row (order, payment, event) points at a parent that already exists, so the
    first 50 rows of two related tables overlap the way a real extract does;
  * NULLs, exact duplicates, ties, mixed case, padding and boundary dates occur at
    natural rates (roughly 1-15%), not at rates chosen to help or hurt any checker.
"""
from __future__ import annotations

import datetime as dt
import random

D0 = dt.date(2025, 1, 1)


def day(n: int) -> str:
    return (D0 + dt.timedelta(days=n)).isoformat()


def pick(r, items, weights=None):
    return r.choices(items, weights=weights)[0]


def maybe(r, p, v):
    return None if r.random() < p else v


def grow(r, n_parent, i, n_child):
    """A parent id that already exists when child number i (of n_child) is created."""
    hi = max(8, int(n_parent * (i + 1) / n_child * 1.1))
    return r.randint(1, min(n_parent, hi))


def m01(seed):
    r = random.Random(seed)
    n_c, n_o = 800, 3000
    first = ["Ana", "ben", "CARLA", "Dev", "elena", "Farid", "grace", "Hiro", "Ines", "Jon", "Kira", "liam"]
    last = ["Smith", "KHAN", "Lopez", "Nguyen", "o'brien", "Patel", "Rossi", "Silva"]
    cust = [[str(i), pick(r, first), pick(r, last), maybe(r, .04, f"user{i}@example.com")] for i in range(1, n_c + 1)]
    statuses = ["completed", "Completed", "shipped", "placed", "returned", "RETURNED", "return_pending", "placed"]
    orders, d = [], 0
    for i in range(n_o):
        d += 1 if r.random() < .8 else 0
        cid = grow(r, n_c * 85 // 100, i, n_o)  # ~15% of customers never order
        orders.append([str(i + 1), str(cid), day(d // 9), maybe(r, .01, pick(r, statuses))])
    pay = []
    for i in range(1, n_o + 1):
        if r.random() < .06:
            continue  # unpaid order
        for _ in range(2 if r.random() < .3 else 1):
            pay.append([None, str(i), pick(r, ["card", "paypal", "gift_card", "bank"]),
                        maybe(r, .02, str(r.choice([500, 1000, 1250, 2000, 2500, 3999, 5000, 9950])))])
    for k, row in enumerate(pay):
        row[0] = str(k + 1)
    return {"customers": (["customer_id", "first_name", "last_name", "email"], cust),
            "orders": (["order_id", "customer_id", "order_date", "status"], orders),
            "payments": (["payment_id", "order_id", "method", "amount_cents"], pay)}


def m02(seed):
    r = random.Random(seed)
    rows, d = [], 0
    for i in range(1, 3001):
        d += 1 if r.random() < .55 else 0
        created = d // 8
        resolved = maybe(r, .15, day(created + r.choice([0, 1, 1, 2, 2, 2, 3, 4, 6, 9])))
        first = maybe(r, .05, day(created + r.choice([0, 0, 1, 2])))
        rows.append([str(i), pick(r, ["High", "high", "HIGH ", "Medium", "medium", "Low", "low", "Critical", "critical"]),
                     pick(r, ["support", "billing", "infra"]), day(created), first, resolved])
    return {"tickets": (["id", "priority", "team", "created_at", "first_response_at", "resolved_at"], rows)}


def m03(seed):
    r = random.Random(seed)
    n_c, n_o = 1000, 4000
    cust = [[str(i), maybe(r, .03, pick(r, ["North", "south", "EAST", "West", "north"])),
             pick(r, ["smb", "mid", "ent"])] for i in range(1, n_c + 1)]
    orders, d = [], 0
    for i in range(n_o):
        d += 1 if r.random() < .8 else 0
        cid = grow(r, n_c, i, n_o)
        if r.random() < .02:
            cid = n_c + r.randint(1, 50)  # orphan: customer not in the table
        amt = maybe(r, .01, f"{r.choice([9.99, 19.5, 25, 49.95, 120, 15.25, 8]) * r.choice([1, 1, 2, 3]):.2f}")
        orders.append([str(i + 1), str(cid), day(d // 9), amt,
                       pick(r, ["completed", "Completed", "COMPLETED", "cancelled", "refunded", "pending"], [6, 2, 1, 1, 1, 1])])
    return {"customers": (["customer_id", "region", "segment"], cust),
            "orders": (["order_id", "customer_id", "order_date", "amount", "status"], orders)}


def m04(seed):
    r = random.Random(seed)
    n_u = 1200
    users, d = [], 0
    for i in range(1, n_u + 1):
        d += 1 if r.random() < .8 else 0
        users.append([str(i), day(d // 3), pick(r, ["free", "pro", "team"])])
    ev = []
    for u in users:
        s = (dt.date.fromisoformat(u[1]) - D0).days
        for _ in range(min(25, int(r.expovariate(1 / 3)) + (1 if r.random() < .85 else 0))):
            off = int(r.expovariate(1 / 40))
            e = [None, u[0], day(s + off), pick(r, ["login", "view", "export"])]
            ev.append(e)
            if r.random() < .03:
                ev.append(list(e))  # exact duplicate
    ev.sort(key=lambda e: (e[2], int(e[1])))
    for k, e in enumerate(ev):
        e[0] = str(k + 1)
    return {"users": (["user_id", "signup_date", "plan"], users),
            "events": (["event_id", "user_id", "event_date", "event_type"], ev)}


def m05(seed):
    r = random.Random(seed)
    n_p = 300
    cats = ["Home", "home", "Garden", "TOYS", "toys", "Books", "Sports", "Beauty"]
    prod = [[str(i), f"Product {i}", maybe(r, .02, pick(r, cats))] for i in range(1, n_p + 1)]
    wts = [1 / (i ** .9) for i in range(1, n_p + 1)]
    sales, d = [], 0
    for i in range(1, 5001):
        d += 1 if r.random() < .6 else 0
        p = pick(r, list(range(1, n_p + 1)), wts)
        sales.append([str(i), str(p), str(r.choice([1, 1, 1, 2, 3])), f"{5 + (p * 7) % 40}.00", day(d // 14)])
    return {"products": (["product_id", "name", "category"], prod),
            "sales": (["sale_id", "product_id", "qty", "unit_price", "sale_date"], sales)}


def m06(seed):
    r = random.Random(seed)
    rows, d = [], 0
    for i in range(1, 3001):
        d += 1 if r.random() < .5 else 0
        day_no = d // 5
        if day_no % 9 == 8 and r.random() < .7:
            continue  # closed day: a gap in the calendar
        rows.append([str(i), str(r.randint(1, 5)), day(day_no), maybe(r, .02, f"{r.choice([12, 20, 35.5, 50, 80, 120]):.2f}")])
    return {"store_sales": (["sale_id", "store_id", "sale_date", "amount"], rows)}


def m07(seed):
    r = random.Random(seed)
    n_c = 700
    ch, d = [], 0
    for i in range(1, 3001):
        d += 1 if r.random() < .5 else 0
        cid = grow(r, n_c, i, 3000)
        mail = f"{pick(r, ['Ann', 'bob', 'Cy', 'dee', 'EVE'])}{cid}@{pick(r, ['corp.com', 'Corp.com', 'test.com', 'mail.org'], [5, 1, 1, 3])}"
        if r.random() < .1:
            mail = mail + " "
        ch.append([str(i), str(cid), maybe(r, .02, mail), maybe(r, .03, pick(r, ["free", "Pro", "pro", "TEAM", "team", "legacy"])),
                   day(d // 7), str(r.choice([1, 1, 2, 5, 10]))])
    plans = [["free", "0"], ["pro", "2900"], ["team", "9900"]]
    return {"customer_changes": (["change_id", "customer_id", "email", "plan", "updated_at", "seats"], ch),
            "plans": (["plan", "price_cents"], plans)}


def m08(seed):
    r = random.Random(seed)
    sh = []
    for i in range(1, 3001):
        sh.append([str(i), pick(r, ["W1", "W2", "W3"]), f"SKU{r.randint(1, 60):03d}", str(r.choice([0, 1, 2, 5, 10, 24])),
                   maybe(r, .09, pick(r, ["ups", "fedex", "dhl", "usps"]))])
    rates = [["ups", "0.75"], ["fedex", "0.80"], ["dhl", "1.10"], ["usps", "0.55"], [None, "0.95"]]
    return {"shipments": (["shipment_id", "warehouse", "sku", "qty", "carrier"], sh),
            "carrier_rates": (["carrier", "rate_per_unit"], rates)}


def m09(seed):
    r = random.Random(seed)
    n_o = 3000
    orders, d = [], 0
    for i in range(1, n_o + 1):
        d += 1 if r.random() < .8 else 0
        orders.append([str(i), str(grow(r, 900, i, n_o)), day(d // 9), f"{r.choice([10, 25, 40, 99.5, 150, 300]):.2f}",
                       pick(r, ["paid", "Paid", "PAID", "open", "void"], [6, 2, 1, 1, 1])])
    rets = []
    for i in range(1, n_o + 1):
        if r.random() < .07:
            for _ in range(2 if r.random() < .15 else 1):
                rets.append([None, str(i), pick(r, ["damaged", "late", "changed_mind"])])
        if r.random() < .004:
            rets.append([None, None, "manual_credit"])  # a return keyed in by hand, no order id
    for k, x in enumerate(rets):
        x[0] = str(k + 1)
    return {"orders": (["order_id", "customer_id", "order_date", "amount", "status"], orders),
            "returns": (["return_id", "order_id", "reason"], rets)}


def m10(seed):
    r = random.Random(seed)
    n_c, n_o = 900, 3500
    cust = [[str(i), maybe(r, .04, pick(r, ["North", "south", "EAST", "West", "north"]))] for i in range(1, n_c + 1)]
    for _ in range(12):  # a customer loaded twice
        c = list(r.choice(cust))
        cust.append(c)
    orders, d = [], 0
    for i in range(n_o):
        d += 1 if r.random() < .8 else 0
        cid = n_c + r.randint(1, 40) if r.random() < .02 else grow(r, n_c, i, n_o)  # orphan: customer not loaded
        orders.append([str(i + 1), str(cid), day(d // 9),
                       maybe(r, .02, f"{r.choice([9.99, 19.5, 25, 49.95, 120, 15.25, 8]) * r.choice([1, 1, 2, 3]):.2f}"),
                       maybe(r, .01, pick(r, ["completed", "Completed", "cancelled", "refunded"], [6, 2, 1, 1]))])
    return {"orders": (["order_id", "customer_id", "order_date", "amount", "status"], orders),
            "customers": (["customer_id", "region"], cust)}


def m11(seed):
    r = random.Random(seed)
    rows, d = [], 0
    for i in range(1, 4001):
        d += 1 if r.random() < .7 else 0
        rows.append([str(i), str(grow(r, 600, i, 4000)), day(d // 12),
                     maybe(r, .05, str(r.choice([0, 5, 10, 10, 20, 50, 100]))), pick(r, ["click", "buy", "refund"], [6, 3, 1])])
    for _ in range(80):  # an event delivered twice by the pipeline
        k = r.randrange(len(rows))
        rows.insert(min(len(rows), k + 1), list(rows[k]))
    return {"events": (["event_id", "user_id", "event_date", "value", "kind"], rows)}


GENERATORS = {"M01": m01, "M02": m02, "M03": m03, "M04": m04, "M05": m05, "M06": m06,
              "M07": m07, "M08": m08, "M09": m09, "M10": m10, "M11": m11}
