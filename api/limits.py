"""Daily limits: questions per user, and money for everyone. Days are in UTC.

The cost of a question is only known afterwards, so the worst case is reserved first and
corrected later. If the function dies in between, the reservation stays: it errs towards
spending less.
"""

import time
from datetime import UTC, datetime
from typing import Protocol

# A cold cache costs about $0.49 for the documents, plus the output.
RESERVED_USD = 0.60
KEEP_SECONDS = 2 * 24 * 3600


class LimitReached(Exception):
    """`reason` is "user" or "budget"."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class Counters(Protocol):
    def add(self, key: str, amount: int, maximum: int | None = None) -> bool:
        """Add atomically. Return False, changing nothing, if the total would pass maximum."""


class MemoryCounters:
    def __init__(self):
        self.values: dict[str, int] = {}

    def add(self, key: str, amount: int, maximum: int | None = None) -> bool:
        total = self.values.get(key, 0) + amount
        if maximum is not None and total > maximum:
            return False
        self.values[key] = total
        return True


class DynamoCounters:
    def __init__(self, table):
        self.table = table

    def add(self, key: str, amount: int, maximum: int | None = None) -> bool:
        if maximum is not None and amount > maximum:
            return False
        request = {
            "Key": {"id": key},
            "UpdateExpression": "ADD #total :amount SET expires = :expires",
            "ExpressionAttributeNames": {"#total": "total"},
            "ExpressionAttributeValues": {
                ":amount": amount,
                ":expires": int(time.time()) + KEEP_SECONDS,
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
    def __init__(self, counters: Counters, daily_budget_usd: float, user_daily_questions: int):
        self.counters = counters
        self.budget = micros(daily_budget_usd)
        self.questions = user_daily_questions

    def reserve(self, user_id: int) -> str:
        """Take one question and the worst-case cost. Returns the day, for `settle`."""
        day = datetime.now(UTC).date().isoformat()
        user = f"user#{user_id}#{day}"
        if not self.counters.add(user, 1, self.questions):
            raise LimitReached("user")
        if not self.counters.add(f"spend#{day}", micros(RESERVED_USD), self.budget):
            self.counters.add(user, -1)
            raise LimitReached("budget")
        return day

    def settle(self, day: str, cost: float) -> None:
        self.counters.add(f"spend#{day}", micros(cost) - micros(RESERVED_USD))


def create_limits(table: str | None, daily_budget_usd: float, user_daily_questions: int) -> Limits:
    counters: Counters = MemoryCounters()
    if table:
        import boto3

        counters = DynamoCounters(boto3.resource("dynamodb").Table(table))
    return Limits(counters, daily_budget_usd, user_daily_questions)
