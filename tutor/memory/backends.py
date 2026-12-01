"""where free-text memories live

two backends with the same methods:
- InMemoryBackend: no API keys, no downloads. for tests and for building the agent before mem0 is set up.
- Mem0Backend: the real one. mem0 uses an LLM to pull facts worth keeping out of each conversation.

general memories (about the student, e.g. "likes worked examples") are stored with course_id "general" so they
follow the student into every course. course memories are tagged with that course.
"""

from __future__ import annotations

import itertools
import json
import logging
import re
import time
from typing import Protocol

from .types import MemoryItem

GENERAL = "general"
log = logging.getLogger(__name__)

# what mem0 should and should not keep. appended to mem0's own extraction prompt.
TUTOR_INSTRUCTIONS = """\
You are extracting memories about a STUDENT from a tutoring conversation, so a tutor can teach them better next time.
Keep:
- how they like to be taught (e.g. wants an example first, wants shorter answers, likes analogies,
  wants hints not answers)
- relevant background (major, prior courses, what they already know)
- misconceptions or recurring confusions about specific concepts, phrased with the concept name
- goals (an upcoming exam, a topic they want to master)
Do not keep:
- what happened in this session: what the student asked for (a quiz, flashcards, an explanation) or what the
  assistant did. "User requested a quiz on X" and "Assistant created flashcards" are NOT memories;
  "User has an exam on X next week" is. If the messages contain nothing lasting about the student, keep nothing.
- the lecture content itself or the tutor's explanations
- quiz questions, answers, or scores (those are tracked elsewhere)
- labels like "visual learner" or "auditory learner"; record the concrete request instead
- anything sensitive: health, finances, contact details, passwords, grades in other classes
Write each memory as one short sentence about the student.
"""


class MemoryBackend(Protocol):
    def add_conversation(self, student_id: str, course_id: str, messages: list[dict]) -> list[MemoryItem]: ...
    def add_note(self, student_id: str, text: str, kind: str, course_id: str | None) -> MemoryItem: ...
    def search(self, student_id: str, query: str, k: int, course_id: str | None) -> list[MemoryItem]: ...
    def list(self, student_id: str, course_id: str | None) -> list[MemoryItem]: ...
    def delete_student(self, student_id: str) -> None: ...


# ---------------------------------------------------------------------------------------------------------------
class InMemoryBackend:
    """stand-in for mem0. keeps each student message as a memory and searches by word overlap."""

    def __init__(self):
        self._items: dict[str, list[MemoryItem]] = {}
        self._ids = itertools.count(1)

    def _new(self, student_id: str, text: str, kind: str, course_id: str | None) -> MemoryItem:
        item = MemoryItem(id=f"m{next(self._ids)}", text=text, kind=kind, course_id=course_id)
        self._items.setdefault(student_id, []).append(item)
        return item

    def add_conversation(self, student_id, course_id, messages):
        # like Mem0Backend: things learned in conversation follow the student to every course
        return [self._new(student_id, m["content"], "fact", None)
                for m in messages if m.get("role") == "user" and m.get("content", "").strip()]

    def add_note(self, student_id, text, kind, course_id):
        return self._new(student_id, text, kind, course_id)

    def list(self, student_id, course_id):
        return [i for i in self._items.get(student_id, []) if _visible(i, course_id)]

    def search(self, student_id, query, k, course_id):
        q = _words(query)
        scored = []
        for item in self.list(student_id, course_id):
            overlap = len(q & _words(item.text))
            if overlap:
                scored.append(MemoryItem(item.id, item.text, item.kind, item.course_id, overlap / max(len(q), 1)))
        # preferences always matter to how we teach, so they win ties
        scored.sort(key=lambda i: (i.score, i.kind == "preference"), reverse=True)
        return scored[:k]

    def delete_student(self, student_id):
        self._items.pop(student_id, None)


def _visible(item: MemoryItem, course_id: str | None) -> bool:
    return course_id is None or item.course_id in (None, course_id)


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2}


# ---------------------------------------------------------------------------------------------------------------
# mem0 2.x only ever ADDs (mem0ai/mem0#4805 dropped its UPDATE/DELETE step), so "prefers analogies first" and a
# later "now prefers the formal definition first" would both stay. after each add we ask the LLM which older
# memories the new ones replace, and delete those through mem0's public delete() (kept in mem0's history).
RECONCILE_PROMPT = """\
You keep a tutor's memory of one student up to date. New memories were just saved. Decide which OLD memories are
now wrong or redundant because of the new ones.
Remove an old memory if a new memory:
- contradicts it or changes it (e.g. old "Prefers long answers", new "Wants short answers")
- says the same thing, or says it more completely (e.g. old "Has an exam", new "Has the algorithms midterm on Friday")
- shows it no longer holds (e.g. old "Confuses big O and big Theta", new "Now understands big O vs big Theta")
Keep an old memory if it is about something else, even a related topic.

Old memories:
{old}

New memories:
{new}

Answer with JSON only: {{"remove": ["<id of an old memory>", ...]}}. Use [] if nothing should be removed.
"""
RECONCILE_CANDIDATES = 5  # similar old memories looked at per new memory


class Mem0Backend:
    """mem0 open-source Memory. config comes from tutor.memory.config.mem0_config()."""

    def __init__(self, config: dict | None = None, memory=None):
        if memory is None:
            from mem0 import Memory  # imported here so tests without mem0 installed still run

            memory = Memory.from_config(config)
        self._m = memory

    def add_conversation(self, student_id, course_id, messages):
        # what mem0 extracts is about the student (TUTOR_INSTRUCTIONS), so it follows them to every course.
        # the course it came from is kept as source_course. course-only notes go through add_note.
        res = self._m.add(
            messages,
            user_id=student_id,
            metadata={"course_id": GENERAL, "source_course": course_id, "kind": "fact"},
            prompt=TUTOR_INSTRUCTIONS,
        )
        items = [self._item(r) for r in res.get("results", [])]
        self._reconcile(student_id, items)
        return items

    def add_note(self, student_id, text, kind, course_id):
        res = self._m.add(
            text,
            user_id=student_id,
            metadata={"course_id": course_id or GENERAL, "kind": kind},
            infer=False,  # store exactly what the agent decided, no LLM rewrite
        )
        results = res.get("results", [])
        item = self._item(results[0]) if results else MemoryItem(id="", text=text, kind=kind, course_id=course_id)
        self._reconcile(student_id, [item])
        return item

    def _reconcile(self, student_id: str, new: list[MemoryItem]) -> list[str]:
        """delete older memories that the new ones replace. returns the deleted ids.
        a failure here never loses the new memory: it is already saved, so we log and move on."""
        new = [i for i in new if i.id and i.text]
        if not new:
            return []
        new_ids = {i.id for i in new}
        old: dict[str, str] = {}
        for item in new:
            res = self._m.search(item.text, top_k=RECONCILE_CANDIDATES, filters=self._filters(student_id, None))
            for r in res.get("results", []):
                if r.get("id") and r["id"] not in new_ids:
                    old.setdefault(r["id"], r.get("memory", ""))
        if not old:
            return []  # nothing similar to compare against: no extra llm call

        # short numbered ids so the llm can't invent or garble a uuid
        numbered = dict(enumerate(old))
        prompt = RECONCILE_PROMPT.format(
            old="\n".join(f"{n}: {old[mid]}" for n, mid in numbered.items()),
            new="\n".join(f"- {i.text}" for i in new),
        )
        try:
            picks = _parse_remove(self._judge(prompt))
        except Exception as e:  # noqa: BLE001
            log.warning("memory reconcile skipped: %s", e)
            return []

        deleted = []
        for n in picks:
            mid = numbered.get(n)
            if mid is None:
                continue
            try:
                self._m.delete(mid)
                deleted.append(mid)
            except Exception as e:  # noqa: BLE001
                log.warning("could not delete replaced memory %s: %s", mid, e)
        return deleted

    def _judge(self, prompt: str) -> str:
        """the reconcile llm call: local mem0 already has its llm configured, so use it"""
        return self._m.llm.generate_response(
            messages=[{"role": "user", "content": prompt}], response_format={"type": "json_object"}
        )

    def search(self, student_id, query, k, course_id):
        res = self._m.search(query, top_k=k, filters=self._filters(student_id, course_id))
        return [self._item(r) for r in res.get("results", [])]

    def list(self, student_id, course_id):
        res = self._m.get_all(filters=self._filters(student_id, course_id), top_k=200)
        return [self._item(r) for r in res.get("results", [])]

    def delete_student(self, student_id):
        self._m.delete_all(user_id=student_id)

    @staticmethod
    def _filters(student_id: str, course_id: str | None) -> dict:
        f: dict = {"user_id": student_id}
        if course_id is not None:
            f["course_id"] = {"in": [course_id, GENERAL]}
        return f

    @staticmethod
    def _item(r: dict) -> MemoryItem:
        meta = r.get("metadata") or {}
        course = meta.get("course_id")
        return MemoryItem(
            id=r.get("id", ""),
            text=r.get("memory", ""),
            kind=meta.get("kind", "fact"),
            course_id=None if course in (None, GENERAL) else course,
            score=r.get("score"),
        )


# ---------------------------------------------------------------------------------------------------------------
PROGRESS = "progress"  # metadata kind of quiz progress records (tutor/memory/progress.py), never shown as memories
CHAT = "chat"          # metadata kind of chat transcripts (tutor/memory/chats.py), never shown as memories
STUDENT = "student"    # metadata kind of the record that registers a new student, never shown as memories
EVENT_TIMEOUT = 20.0   # seconds to wait for the platform to finish extracting


class Mem0PlatformBackend(Mem0Backend):
    """hosted mem0 (app.mem0.ai, MEM0_API_KEY): memories show on the mem0 dashboard and nothing is stored locally.

    differences from local mem0 that this class absorbs:
    - extraction runs on mem0's servers and add() only returns an event id, so we poll the event for the results
    - metadata filters have no "in", so course scoping is an OR; quiz progress and chat transcripts live in the
      same store and are filtered out with "ne"
    - there is no llm on the client, so the reconcile call goes to openai directly
    """

    def __init__(self, client=None, judge=None, poll_every: float = 0.4):
        if client is None:
            from mem0 import MemoryClient

            from .config import mem0_platform_key

            client = MemoryClient(api_key=mem0_platform_key())
        self._m = client
        self._judge_fn = judge
        self._poll_every = poll_every

    def add_conversation(self, student_id, course_id, messages):
        res = self._m.add(
            messages,
            user_id=student_id,
            metadata={"course_id": GENERAL, "source_course": course_id, "kind": "fact"},
            custom_instructions=TUTOR_INSTRUCTIONS,
        )
        items = [MemoryItem(id=r["id"], text=(r.get("data") or {}).get("memory", ""), kind="fact")
                 for r in self._wait(res) if r.get("event") == "ADD" and r.get("id")]
        self._reconcile(student_id, items)
        return items

    def add_note(self, student_id, text, kind, course_id):
        res = self._m.add(
            text, user_id=student_id, metadata={"course_id": course_id or GENERAL, "kind": kind}, infer=False,
        )
        results = res.get("results") or []
        mid = results[0].get("id", "") if results else ""
        item = MemoryItem(id=mid, text=text, kind=kind, course_id=course_id)
        self._reconcile(student_id, [item])
        return item

    def list(self, student_id, course_id):
        res = self._m.get_all(filters=self._filters(student_id, course_id), page_size=200)
        return [self._item(r) for r in res.get("results", [])]

    def _wait(self, res: dict) -> list[dict]:
        """the extracted memories of an async add, or [] if mem0 is still busy after EVENT_TIMEOUT"""
        if res.get("results") is not None:
            return res["results"]
        event_id = res.get("event_id")
        deadline = time.monotonic() + EVENT_TIMEOUT
        while event_id and time.monotonic() < deadline:
            event = self._m.client.get(f"/v1/event/{event_id}/").json()
            status = event.get("status")
            if status == "SUCCEEDED":
                return event.get("results") or []
            if status not in ("PENDING", "RUNNING"):
                log.warning("mem0 add %s ended %s: %s", event_id, status, event.get("error"))
                return []
            time.sleep(self._poll_every)
        log.warning("mem0 add %s still running after %ss; it will show up later", event_id, EVENT_TIMEOUT)
        return []

    def _judge(self, prompt: str) -> str:
        if self._judge_fn is None:
            import openai

            from .config import memory_llm_model

            client, model = openai.OpenAI(), memory_llm_model()
            # a yes/no-style pick: gpt-5-mini answers the same with minimal reasoning in ~0.9s instead of ~2.4s
            extra = {"reasoning_effort": "minimal"} if model.startswith("gpt-5") and "." not in model else {}
            self._judge_fn = lambda p: client.chat.completions.create(
                model=model, messages=[{"role": "user", "content": p}], response_format={"type": "json_object"},
                **extra,
            ).choices[0].message.content
        return self._judge_fn(prompt)

    @staticmethod
    def _filters(student_id: str, course_id: str | None) -> dict:
        parts: list[dict] = [{"user_id": student_id}, {"metadata": {"kind": {"ne": PROGRESS}}},
                             {"metadata": {"kind": {"ne": CHAT}}}, {"metadata": {"kind": {"ne": STUDENT}}}]
        if course_id is not None:
            parts.append({"OR": [{"metadata": {"course_id": course_id}}, {"metadata": {"course_id": GENERAL}}]})
        return {"AND": parts}


def _parse_remove(raw) -> list[int]:
    """the numbered ids from {"remove": [...]}; tolerant of code fences and of ids sent as strings"""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    data = json.loads(text) if text else {}
    out = []
    for v in data.get("remove", []) if isinstance(data, dict) else []:
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            continue
    return out
