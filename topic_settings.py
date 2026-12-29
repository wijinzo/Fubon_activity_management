"""Saved AI writing choices. Only the topic library is shared within a project."""
import json
import re

from localization import get_lang


def init_db(db):
    db.execute("""CREATE TABLE IF NOT EXISTS topic_settings(
        scope TEXT, owner TEXT, version INTEGER NOT NULL, payload TEXT NOT NULL,
        PRIMARY KEY(scope, owner))""")


def read(db, scope, owner):
    row = db.execute("SELECT version,payload FROM topic_settings WHERE scope=? AND owner=?",
                     (scope, owner)).fetchone()
    return (row[0], json.loads(row[1])) if row else (0, {} if scope == "activity" else [])


def write(db, scope, owner, version, value):
    db.execute("INSERT OR REPLACE INTO topic_settings VALUES(?,?,?,?)",
               (scope, owner, version + 1, json.dumps(value, ensure_ascii=False)))


def dispatch(api, method, aid, body, builtin):
    with api.connect() as db:
        if method not in ("GET", "PATCH"):
            raise api.RequestError("err.method_not_supported", 405)
        db.execute("BEGIN IMMEDIATE" if method == "PATCH" else "BEGIN")
        row = db.execute("SELECT project_id FROM activities WHERE id=?", (aid,)).fetchone()
        if not row:
            raise api.RequestError("err.activity_not_found", 404)
        pid = row[0] or None
        av, local = read(db, "activity", aid)
        pv, shared = read(db, "project", pid)
        revision = [av, pid, pv]
        if method == "GET":
            return dict(local=local, shared=shared, revision=revision)
        if body.get("revision") != revision:
            message = ("設定已在其他頁面變更，請重新開啟主題選擇。" if get_lang() != "en"
                       else "Settings changed elsewhere. Reopen the topic picker.")
            raise api.RequestError(message, 409)

        def require(condition):
            if not condition:
                raise api.RequestError("ai.err.invalid_selection")

        def strings(values, limit, length):
            require(isinstance(values, list) and len(values) <= limit and
                    all(isinstance(v, str) and 0 < len(v) <= length for v in values))
            return list(dict.fromkeys(values))

        names = {t["name"].casefold() for t in builtin}
        ids = {"builtin:" + t["name"] for t in builtin}

        def library(values, prefix):
            require(isinstance(values, list) and len(values) <= 200)
            result = []
            for item in values:
                require(isinstance(item, dict))
                key = item.get("id")
                require(isinstance(key, str) and re.fullmatch(prefix + r":[a-f0-9-]{36}", key) and key not in ids)
                name = api.clean_text(item.get("name"), "topic", 40, True)
                require(name.casefold() not in names)
                names.add(name.casefold())
                ids.add(key)
                result.append(dict(id=key, name=name, query=api.clean_text(item.get("query", ""), "query", 300)))
            return result

        data = body.get("local")
        require(isinstance(data, dict))
        updated = library(body.get("shared", shared), "project")
        require(pid or not updated)
        # A project may acquire a topic with the same name as a private one in another activity.
        # Distinguish the two by ID; never prevent that activity from saving unrelated changes.
        names = {t["name"].casefold() for t in builtin}
        custom = library(data.get("custom", []), "activity")
        hidden = strings(data.get("hidden", []), len(builtin), 60)
        require(all(key in ids and key.startswith("builtin:") for key in hidden))
        selected = strings(data.get("selected", []), 410, 60)
        require(all(key in ids and key not in hidden for key in selected))
        pending = data.get("include_unconfirmed", False)
        require(type(pending) is bool)
        draft = data.get("draft", {})
        require(isinstance(draft, dict))
        require(all(isinstance(draft.get(k,""),str) and len(draft.get(k,""))<=n
                    for k,n in (("id",60),("name",40),("query",300))))
        require(type(draft.get("share",False)) is bool)
        local = dict(custom=custom, hidden=hidden, selected=selected,
                     picked=strings(data.get("picked", []), 20000, 1000), include_unconfirmed=pending,
                     draft={k:draft[k] for k in ("id","name","query","share") if k in draft})
        if updated != shared:
            write(db, "project", pid, pv, updated)
            pv += 1
        write(db, "activity", aid, av, local)
        return {"revision":[av+1, pid, pv]}
