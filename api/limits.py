"""Limits: questions per user and day, and money per month for everyone. Dates are in UTC.

The cost of a question is only known afterwards, so the worst case is reserved first and
corrected later. If the function dies in between, the reservation stays: it errs towards
spending less.
"""

import time
from datetime import UTC, datetime
from typing import Protocol

# A cold cache costs about $0.49 for the documents, plus the output.
RESERVED_USD = 0.60
# How long a counter outlives its last change. It must outlast the period it counts: if the
# month's spending expired during a quiet spell, the budget would start again.
USER_DAYS = 2
SPEND_DAYS = 40


class LimitReached(Exception):
    """`reason` is "user" or "budget"."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class Counters(Protocol):
    def add(self, key: str, amount: int, keep_days: int, maximum: int | None = None) -> bool:
        """Add atomically. Return False, changing nothing, if the total would pass maximum."""


class MemoryCounters:
    def __init__(self):
        self.values: dict[str, int] = {}

    def add(self, key: str, amount: int, keep_days: int, maximum: int | None = None) -> bool:
        total = self.values.get(key, 0) + amount
        if maximum is not None and total > maximum:
            return False
        self.values[key] = total
        return True


class DynamoCounters:
    def __init__(self, table):
        self.table = table

    def add(self, key: str, amount: int, keep_days: int, maximum: int | None = None) -> bool:
        if maximum is not None and amount > maximum:
            return False
        request = {
            "Key": {"id": key},
            "UpdateExpression": "ADD #total :amount SET expires = :expires",
            "ExpressionAttributeNames": {"#total": "total"},
            "ExpressionAttributeValues": {
                ":amount": amount,
                ":expires": int(time.time()) + keep_days * 24 * 3600,
            },
        }
        if maximum is not None:
            request["ConditionExpression"] = "attribute_not_exists(#total) OR #total <= :room"
            request["ExpressionAttributeValues"][":room"] = maximum - amount
        try:
            self.table.update_item(**request)
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            return False
        return True


def micros(usd: float) -> int:
    return round(usd * 1_000_000)


class Limits:
    def __init__(self, counters: Counters, monthly_budget_usd: float, user_daily_questions: int):
        self.counters = counters
        self.budget = micros(monthly_budget_usd)
        self.questions = user_daily_questions

    def reserve(self, user_id: int) -> str:
        """Take one question and the worst-case cost. Returns the month, for `settle`."""
        day = datetime.now(UTC).date().isoformat()
        month = day[:7]
        user = f"user#{user_id}#{day}"
        if not self.counters.add(user, 1, USER_DAYS, self.questions):
            raise LimitReached("user")
        if not self.counters.add(f"spend#{month}", micros(RESERVED_USD), SPEND_DAYS, self.budget):
            self.counters.add(user, -1, USER_DAYS)
            raise LimitReached("budget")
        return month

    def settle(self, month: str, cost: float) -> None:
        self.counters.add(f"spend#{month}", micros(cost) - micros(RESERVED_USD), SPEND_DAYS)


def create_limits(
    table: str | None, monthly_budget_usd: float, user_daily_questions: int
) -> Limits:
    counters: Counters = MemoryCounters()
    if table:
        import boto3

        counters = DynamoCounters(boto3.resource("dynamodb").Table(table))
    return Limits(counters, monthly_budget_usd, user_daily_questions)
