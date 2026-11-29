"""鏈疆楠屾敹锛氫竴鍙ヨ瘽璁颁竴绗旂殑銆屼綆缃俊搴︿氦缁欐ā鍨嬪鏍搞€嶃€?
璧蜂竴涓亣鐨?OpenAI 鍏煎绔偣锛岃繛鐢熶骇 zhishu 搴擄紙鍙啓 growth.time_entry锛屾祴璇曡处鏈級锛?璺戝畬鑷繁娓呯悊銆傝繍琛岋細

    python memory-mcp/tests/_confidence_accept.py
"""

from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402

from app import growth_llm  # noqa: E402
from app.growth_log import growth_day, growth_log, growth_parse  # noqa: E402

DSN = os.getenv(
    "ZHISHU_DSN",
    "postgresql://postgres:***REDACTED-credential***@<prod-host>:<prod-port>/zhishu?sslmode=disable",
)
USER = "qa-confidence-20261114"
TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 11, 14, 2, 56, tzinfo=TZ)

MEAL = {
    "kind": "meal",
    "title": "璺熷鎴峰悆楗?,
    "amount": 260,
    "capital": "relation",
    "start": (NOW - timedelta(days=1)).replace(hour=12, minute=0, second=0).isoformat(),
    "end": None,
    "planned": False,
}

STATE = {"answer": json.dumps(MEAL, ensure_ascii=False), "calls": []}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        STATE["calls"].append(body)
        out = json.dumps({"choices": [{"message": {"content": STATE["answer"]}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):
        pass


def rows():
    with psycopg.connect(DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(
                """select id, kind, title, amount::float8, capital, source, status,
                          to_char(actual_start at time zone 'Asia/Shanghai','YYYY-MM-DD HH24:MI')
                   from growth.time_entry where user_id = %s order by id""",
                (USER,),
            )
            found = cur.fetchall()
    return found


def cleanup() -> int:
    with psycopg.connect(DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("delete from growth.time_entry where user_id = %s", (USER,))
            deleted = cur.rowcount
        c.commit()
    return deleted


def ok(label: str) -> None:
    print(f"PASS  {label}")


def main() -> None:
    removed = cleanup()
    print(f"start cleanup: {removed} rows")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    endpoint = f"http://127.0.0.1:{port}/v1"

    # 绔偣鍏堝叧鐫€锛氶珮缃俊搴﹀彞瀛愪竴涓瓧閮戒笉璇ュ彂缁欐ā鍨?    growth_llm.LLM_BASE = ""
    growth_llm.LLM_MODEL = ""
    state = growth_parse("浠婂ぉ涓婂崍9鐐瑰埌10鐐瑰啓鏂规", NOW)
    assert state["parser"] == "rule", state
    assert state["confidence"] == "high" and state["review"] == [], state
    ok("楂樼疆淇″害瑙勫垯瑙ｆ瀽锛歱arser=rule銆乧onfidence=high銆乺eview 涓虹┖")

    # 浣庣疆淇″害 + 娌＄鐐癸細浠嶇劧鏍?low锛屽苟缁欏嚭鍘熷洜
    growth_llm.LLM_BASE = endpoint
    growth_llm.LLM_MODEL = "fake-e2e"
    STATE["answer"] = "鎴戜笉鐭ラ亾"
    STATE["calls"].clear()
    state = growth_parse("鎵撹溅 35 鍧?, NOW)
    assert state["parser"] == "rule" and state["confidence"] == "low", state
    assert state["review"] and "娌¤鍑烘椂闂? in state["review"][0], state
    assert len(STATE["calls"]) == 1, "浣庣疆淇″害搴旇皟鐢ㄦā鍨嬪鏍?
    assert "鎵撹溅 35 鍧? in json.dumps(STATE["calls"][0], ensure_ascii=False)
    ok("浣庣疆淇″害 + 妯″瀷鍥炰笉鍑鸿崏绋匡細淇濈暀瑙勫垯缁撴灉锛宑onfidence=low锛屽師鍥犻殢鑽夌杩斿洖")

    # 浣庣疆淇″害 + 妯″瀷缁欏緱鍑猴細閲囩撼妯″瀷鐨勫垎绫伙紙鍚冮キ 鈫?meal锛屼笉鍐嶆槸 purchase锛?    STATE["answer"] = json.dumps(MEAL, ensure_ascii=False)
    STATE["calls"].clear()
    state = growth_parse("鏄ㄥぉ璺熷鎴峰悆楗?260 鍧楋紝绠楀叧绯昏祫鏈?, NOW)
    assert state["parser"] == "llm", state
    assert state["confidence"] == "high" and state["review"] == [], state
    assert state["draft"]["kind"] == "meal", state
    assert state["draft"]["amount"] == 260.0 and state["draft"]["capital"] == "relation", state
    assert "浣庣疆淇″害" not in state["message"], state["message"]
    ok("浣庣疆淇″害 + 妯″瀷澶嶆牳鎴愬姛锛歬ind=meal銆侀噾棰?260銆佸叧绯昏祫鏈紝鑽夌鏃犱綆缃俊搴︽彁绀?)

    # 楂樼疆淇″害鍙ュ瓙渚濈劧涓嶈皟鐢ㄦā鍨?    STATE["calls"].clear()
    growth_parse("11鏈?3鏃ヤ笅鍗?鐐瑰崐璺熷紶鎬诲紑浼?1.5 灏忔椂", NOW)
    assert STATE["calls"] == [], "楂樼疆淇″害涓嶈璋冩ā鍨?
    ok("楂樼疆淇″害鍙ュ瓙涓嶈皟妯″瀷锛? 娆¤皟鐢級")

    # 纭鍓嶄笉钀藉簱
    assert rows() == [], rows()
    draft = growth_log(USER, "鏄ㄥぉ璺熷鎴峰悆楗?260 鍧楋紝绠楀叧绯昏祫鏈?, confirm=False, now=NOW)
    assert draft["mode"] == "draft" and draft["parser"] == "llm", draft
    assert draft["needs_review"] is False and draft["confidence"] == "high", draft
    assert rows() == [], "鑽夌涓嶈钀藉簱"
    ok("鑽夌妯″紡锛歯eeds_review=false锛屽簱閲屼粛鐒?0 琛?)

    # 纭鍚庤惤搴擄紝瀛楁涓庢ā鍨嬭崏绋夸竴鑷?    saved = growth_log(USER, "鏄ㄥぉ璺熷鎴峰悆楗?260 鍧楋紝绠楀叧绯昏祫鏈?, confirm=True, now=NOW)
    assert saved["mode"] == "saved" and saved["parser"] == "llm", saved
    stored = rows()
    assert len(stored) == 1, stored
    rid, kind, title, amount, capital, source, status, started = stored[0]
    assert (kind, title, amount, capital, source) == ("meal", "璺熷鎴峰悆楗?, 260.0, "relation", "ai"), stored
    assert started == "2026-11-13 12:00", stored
    ok(f"纭钀藉簱锛?{rid} meal/璺熷鎴峰悆楗?260/relation/ai/{status}/{started}")

    # 10 鍒嗛挓鍐呴噸澶嶇‘璁わ細鍘婚噸锛屼笉鍐欑浜岃
    again = growth_log(USER, "鏄ㄥぉ璺熷鎴峰悆楗?260 鍧楋紝绠楀叧绯昏祫鏈?, confirm=True, now=NOW)
    assert again["mode"] == "saved" and again.get("deduped") is True, again
    assert len(rows()) == 1
    ok("10 鍒嗛挓鍐呴噸澶嶇‘璁わ細鍘婚噸锛屽簱閲屼粛 1 琛?)

    # 浣庣疆淇″害钀藉簱鏃?confidence 浠嶆槸 low锛堣皟鐢ㄦ柟鐭ラ亾杩欐潯鏄鍒欑寽鐨勶級
    STATE["answer"] = "鎴戜笉鐭ラ亾"
    low = growth_log(USER, "鎵撹溅 35 鍧?, confirm=True, now=NOW)
    assert low["mode"] == "saved" and low["confidence"] == "low", low
    got = [r for r in rows() if r[1] == "purchase"]
    assert len(got) == 1 and got[0][3] == 35.0, got
    ok("浣庣疆淇″害涔熻兘钀藉簱锛歝onfidence=low 闅忚繑鍥烇紝閲戦 35")

    # 鎸夊ぉ璇诲洖锛氭ā鍨嬬粰鐨勬槸鏄ㄥぉ 12:00
    day = growth_day(USER, "2026-11-13")
    assert day["count"] == 1 and day["items"][0]["kind"] == "meal", day
    ok("growth_day 璇诲洖鏄ㄥぉ锛? 鏉?meal")

    # 璁や笉鍑烘潵鐨勮瘽浠嶉€€鍥炲緟鍔烇紝鍘熸枃淇濈暀
    STATE["answer"] = "鎴戜笉纭畾"
    t = growth_log(USER, "鍡?, confirm=False, now=NOW)
    assert t["mode"] == "stored_todo", t
    assert t["entry"]["note"] == "鍡?
    ok("璁や笉鍑烘潵锛氬瓨寰呭姙銆佸師鏂囦繚鐣欙紙鍥炲綊锛?)

    srv.shutdown()
    removed = cleanup()
    print(f"cleanup: 鍒犻櫎娴嬭瘯琛?{removed} 鏉?)
    left = rows()
    assert left == [], left
    assert not [r for r in rows()], "娓呯悊鍚庝笉璇ユ湁娈嬬暀"
    print("ALL PASS锛? 椤癸級")


if __name__ == "__main__":
    main()

