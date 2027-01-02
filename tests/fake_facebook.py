"""A stand-in for Facebook's Page chats. Every name and number is invented."""
import re
from bakery import facebook as F

KEY, PAGE = "TESTKEY" * 6, {"id": "900", "name": "Example Sourdough"}


class Fake:
    def __init__(self):
        self.chats, self.calls, self.fail, self.me_fails, self.people, self.during = {}, [], None, False, True, None
        self.sent, self.answer, self.arrives, self.refuse = [], None, True, ""  # answer: the trouble sending gives; arrives: it reached the chat all the same

    def say(self, chat, who, text, t, mid=None, me=False, **more):
        c = self.chats.setdefault(chat, {"who": who, "msgs": []})
        c["msgs"].append({"id": mid or f"{chat}-{len(c['msgs'])}", "created_time": str(t), "message": text,
                          "from": PAGE if me else {"id": "p" + chat, "name": who}, **more})
        c["msgs"].sort(key=lambda m: int(m["created_time"]))

    def __call__(self, key, path, params):
        self.calls.append(path)
        if self.during:
            self.during(path)
        if self.fail:
            raise self.fail
        if key != KEY:
            raise F.Trouble("rejected")
        if self.refuse and self.refuse in params.get("fields", ""):
            raise F.Trouble("other", code=100)
        if path == "me":
            if self.me_fails:
                raise F.Trouble("perm", code=100)
            return dict(PAGE), 0
        if path.endswith("/conversations"):
            rows = sorted(self.chats.items(), key=lambda x: -int(x[1]["msgs"][-1]["created_time"]))
            start = int(params.get("after") or 0)
            part = rows[start:start + params["limit"]]
            data = [{"id": k, "updated_time": c["msgs"][-1]["created_time"], **({"participants": {"data": [{"id": "p" + k, "name": c["who"]}, PAGE]}} if self.people else {})} for k, c in part]
            more = {"next": "x"} if start + len(part) < len(rows) else {}
            return {"data": data, "paging": {"cursors": {"after": str(start + len(part))}, **more}}, 0
        limit = int(re.search(r"limit\((\d+)\)", params["fields"])[1])
        msgs = self.chats[path]["msgs"][::-1]
        return {"id": path, "messages": {"data": msgs[:limit], "paging": {"next": "x"} if len(msgs) > limit else {}}}, 0

    def post(self, key, path, body):
        assert key == KEY and path == PAGE["id"] + "/messages" and body["messaging_type"] == "RESPONSE"
        self.sent.append((body["recipient"]["id"], body["message"]["text"]))
        mid = f"sent-{len(self.sent)}"
        if self.arrives and (not self.answer or self.answer.kind == "unknown"):
            chat = body["recipient"]["id"][1:]
            self.say(chat, self.chats[chat]["who"], body["message"]["text"], F.now(), mid, me=True)
        if self.answer:
            raise self.answer
        return mid

    def lists(self):
        return sum(c.endswith("/conversations") for c in self.calls)
