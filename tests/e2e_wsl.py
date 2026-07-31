"""Run a complete HTTP workflow against the Docker Compose deployment."""

from __future__ import annotations

import csv
import io
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone


BASE_URL = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")
ADMIN_TOKEN = os.environ["ADMIN_TOKEN"]
ADMIN_HEADERS = {"Authorization": f"Bearer {ADMIN_TOKEN}"}


def request(
    method: str,
    path: str,
    *,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes, dict[str, str]]:
    req = urllib.request.Request(BASE_URL + path, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.status, response.read(), {key.lower(): value for key, value in response.headers.items()}
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), {key.lower(): value for key, value in exc.headers.items()}


def json_request(
    method: str,
    path: str,
    payload: dict | None = None,
    *,
    admin: bool = False,
    headers_extra: dict[str, str] | None = None,
) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if admin:
        headers.update(ADMIN_HEADERS)
    if headers_extra:
        headers.update(headers_extra)
    data = json.dumps(payload).encode() if payload is not None else None
    status, raw, _ = request(method, path, data=data, headers=headers)
    return status, json.loads(raw)


def multipart(fields: dict[str, str], file: tuple[str, bytes, str] | None = None) -> tuple[bytes, str]:
    boundary = f"----lottery-e2e-{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                value.encode("utf-8"),
                b"\r\n",
            ]
        )
    if file:
        filename, content, content_type = file
        parts.extend(
            [
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode(),
                f"Content-Type: {content_type}\r\n\r\n".encode(),
                content,
                b"\r\n",
            ]
        )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def import_prizes(
    campaign_id: int,
    *,
    text: str = "",
    filename: str | None = None,
    file_content: bytes | None = None,
    dry_run: bool = False,
) -> dict:
    upload = None
    if filename is not None and file_content is not None:
        upload = (filename, file_content, "text/plain")
    body, content_type = multipart(
        {"text_content": text, "dry_run": str(dry_run).lower()},
        upload,
    )
    status, raw, _ = request(
        "POST",
        f"/api/admin/campaigns/{campaign_id}/prizes/import",
        data=body,
        headers={**ADMIN_HEADERS, "Content-Type": content_type},
    )
    assert status == 200, (status, raw.decode())
    return json.loads(raw)


def create_campaign(suffix: str, mode: str, **extra: object) -> dict:
    payload = {
        "slug": f"e2e-{mode.replace('_', '-')}-{suffix}",
        "title": f"E2E {mode}",
        "description": "WSL Docker Compose end-to-end test",
        "mode": mode,
        **extra,
    }
    status, result = json_request("POST", "/api/admin/campaigns", payload, admin=True)
    assert status == 201, (status, result)
    return result


def publish(campaign_id: int) -> None:
    status, result = json_request("POST", f"/api/admin/campaigns/{campaign_id}/publish", admin=True)
    assert status == 200, (status, result)


def participate(slug: str, number: int, participant_id: str | None = None) -> tuple[int, dict]:
    source_number = 1 if participant_id == "same-user" else number + 1
    return json_request(
        "POST",
        f"/api/public/campaigns/{slug}/participate",
        {"participant_id": participant_id or f"ignored-{number}", "name": f"忽略姓名 {number}"},
        headers_extra={"X-Forwarded-For": f"198.51.100.{source_number}"},
    )


def anonymous_participate(slug: str) -> tuple[int, dict]:
    return json_request(
        "POST", f"/api/public/campaigns/{slug}/participate", {},
        headers_extra={"X-Forwarded-For": "203.0.113.10"},
    )


def detail(campaign_id: int) -> dict:
    status, result = json_request("GET", f"/api/admin/campaigns/{campaign_id}", admin=True)
    assert status == 200, (status, result)
    return result


def main() -> None:
    suffix = f"{int(time.time())}-{uuid.uuid4().hex[:6]}"

    status, body, _ = request("GET", "/health")
    assert status == 200 and json.loads(body) == {"status": "ok"}
    assert request("GET", "/")[0] == 200
    assert request("GET", "/static/styles.css")[0] == 200
    assert json_request("GET", "/api/admin/campaigns")[0] == 401

    instant = create_campaign(suffix, "instant", participant_target=100)
    jsonl = "\n".join(json.dumps({"code": f"INSTANT-{i:03d}"}) for i in range(25))
    preview = import_prizes(instant["id"], text=jsonl, dry_run=True)
    assert preview["detected_format"] == "jsonl" and preview["valid_count"] == 25
    imported = import_prizes(instant["id"], text=jsonl)
    assert imported["imported_count"] == 25
    publish(instant["id"])

    with ThreadPoolExecutor(max_workers=30) as pool:
        instant_results = list(pool.map(lambda i: participate(instant["slug"], i), range(100)))
    instant_statuses = [status for status, _ in instant_results]
    instant_detail = detail(instant["id"])
    assert instant_statuses.count(200) == instant_detail["stats"]["participants"]
    assert instant_statuses.count(409) == 100 - instant_detail["stats"]["participants"]
    assert instant_detail["status"] == "completed"
    assert instant_detail["stats"] == {
        "participants": instant_detail["stats"]["participants"],
        "winners": 25,
        "inventory": 25,
        "assigned": 25,
        "remaining": 0,
    }
    assert 25 <= instant_detail["stats"]["participants"] <= 100
    assert instant_detail["stats"]["participants"] > instant_detail["stats"]["winners"]
    assert len({
        json.dumps(row["prize"], sort_keys=True)
        for row in instant_detail["participations"]
        if row["prize"] is not None
    }) == 25

    duplicate = create_campaign(suffix + "-dup", "instant", participant_target=1)
    import_prizes(duplicate["id"], text='{"code":"ONLY-ONE"}')
    publish(duplicate["id"])
    with ThreadPoolExecutor(max_workers=20) as pool:
        duplicate_results = list(pool.map(lambda i: participate(duplicate["slug"], i, "same-user"), range(20)))
    assert all(status == 200 for status, _ in duplicate_results)
    duplicate_detail = detail(duplicate["id"])
    assert duplicate_detail["stats"]["participants"] == 1
    assert duplicate_detail["stats"]["winners"] == 1

    anonymous = create_campaign(suffix + "-anon", "instant", participant_target=1)
    import_prizes(anonymous["id"], text='{"code":"ANON-ONE"}')
    publish(anonymous["id"])
    anonymous_status, anonymous_result = anonymous_participate(anonymous["slug"])
    assert anonymous_status == 200
    assert anonymous_result["participant_id"].startswith("ip-")
    assert "203.0.113.10" not in anonymous_result["participant_id"]
    assert anonymous_result["result"]["name"] == "IP 匿名用户"
    assert anonymous_result["result"]["is_winner"] is True
    repeated_status, repeated_result = anonymous_participate(anonymous["slug"])
    assert repeated_status == 200 and repeated_result["created"] is False
    assert repeated_result["result"]["prize"] == anonymous_result["result"]["prize"]

    instant_timed = create_campaign(
        suffix + "-instant-timed",
        "instant",
        end_time=(datetime.now(timezone.utc) + timedelta(seconds=2)).isoformat(),
    )
    import_prizes(
        instant_timed["id"],
        text="\n".join(json.dumps({"code": f"TIMED-INSTANT-{i}"}) for i in range(3)),
    )
    publish(instant_timed["id"])
    time.sleep(3)
    timed_instant_results = [participate(instant_timed["slug"], i) for i in range(3)]
    assert all(status == 200 and result["result"]["is_winner"] for status, result in timed_instant_results)
    instant_timed_detail = detail(instant_timed["id"])
    assert instant_timed_detail["status"] == "completed"
    assert instant_timed_detail["stats"]["assigned"] == 3
    assert instant_timed_detail["stats"]["remaining"] == 0

    count_campaign = create_campaign(
        suffix,
        "participant_count",
        participant_target=10,
        prize_count=3,
    )
    csv_content = "name,code\n一等奖,C-001\n二等奖,C-002\n三等奖,C-003\n备用,C-004\n"
    csv_import = import_prizes(
        count_campaign["id"],
        filename="prizes.csv",
        file_content=csv_content.encode("utf-8"),
    )
    assert csv_import["detected_format"] == "csv" and csv_import["imported_count"] == 4
    publish(count_campaign["id"])
    with ThreadPoolExecutor(max_workers=10) as pool:
        count_results = list(pool.map(lambda i: participate(count_campaign["slug"], i), range(10)))
    assert all(status == 200 for status, _ in count_results)
    count_detail = detail(count_campaign["id"])
    assert count_detail["status"] == "completed"
    assert count_detail["stats"]["participants"] == 10
    assert count_detail["stats"]["winners"] == 3

    end_time = datetime.now(timezone.utc) + timedelta(seconds=4)
    timed = create_campaign(
        suffix,
        "end_time",
        prize_count=2,
        end_time=end_time.isoformat(),
    )
    txt_import = import_prizes(
        timed["id"],
        filename="prizes.txt",
        file_content="兑换码-T-001\n兑换码-T-002\n兑换码-T-003\n".encode("utf-8"),
    )
    assert txt_import["detected_format"] == "text" and txt_import["imported_count"] == 3
    publish(timed["id"])
    for i in range(5):
        assert participate(timed["slug"], i)[0] == 200
    time.sleep(7)
    timed_detail = detail(timed["id"])
    assert timed_detail["status"] == "completed"
    assert timed_detail["stats"]["participants"] == 5
    assert timed_detail["stats"]["winners"] == 2

    status, public_result = json_request(
        "GET", f"/api/public/campaigns/{timed['slug']}",
        headers_extra={"X-Forwarded-For": "198.51.100.1"},
    )
    assert status == 200 and public_result["result"] is not None

    export_status, exported, headers = request(
        "GET",
        f"/api/admin/campaigns/{timed['id']}/export",
        headers=ADMIN_HEADERS,
    )
    assert export_status == 200 and "text/csv" in headers.get("content-type", "")
    export_rows = list(csv.reader(io.StringIO(exported.decode("utf-8-sig"))))
    assert len(export_rows) == 6 and export_rows[0][0] == "participant_id"

    clear_status, clear_result = json_request("DELETE", "/api/admin/data", admin=True)
    assert clear_status == 200 and clear_result["deleted_campaigns"] >= 6
    list_status, campaigns_after_clear = json_request("GET", "/api/admin/campaigns", admin=True)
    assert list_status == 200 and campaigns_after_clear == []

    print(
        json.dumps(
            {
                "status": "passed",
                "instant": instant_detail["stats"],
                "duplicate": duplicate_detail["stats"],
                "instant_timed": instant_timed_detail["stats"],
                "participant_count": count_detail["stats"],
                "end_time": timed_detail["stats"],
                "export_rows": len(export_rows) - 1,
                "cleared_campaigns": clear_result["deleted_campaigns"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
