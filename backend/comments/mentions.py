"""@mentions in a comment body -> user ids (C-05). Pure function, tested on its own.

Only people who can open the scan are candidates. At each '@' the longest matching name wins, so '@민준호' means
민준호 even when 민준 is also a member, and a following particle ('@서연님') still matches 서연. An '@' right after a
letter or digit (an e-mail address) is not a mention. Two members with the same name are both mentioned.
"""
import re
from collections import defaultdict

MENTION_START = re.compile(r'(?<![\w.])@')


def find_mentions(body: str, people: dict) -> set:
    """people: {user_id: name}. Returns the ids of the mentioned people."""
    ids_by_name = defaultdict(set)
    for user_id, name in people.items():
        if name and name.strip():
            ids_by_name[name.strip()].add(user_id)
    names = sorted(ids_by_name, key=len, reverse=True)
    found = set()
    for m in MENTION_START.finditer(body):
        rest = body[m.end():]
        for name in names:
            if rest.startswith(name):
                found |= ids_by_name[name]
                break
    return found
