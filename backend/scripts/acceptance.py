import argparse
import json
import os
from datetime import UTC, datetime
from getpass import getpass
from math import ceil
from textwrap import wrap
from time import monotonic, sleep
from uuid import uuid4

import httpx
import pymupdf

SAMPLES = 100
PROCESS_LIMIT = 8
ANSWER_LIMIT = 5


def call(client, method, path, **kwargs):
    response = client.request(method, path, **kwargs)
    response.raise_for_status()
    return response.json()["data"]


def sample(number):
    code = f"ZWA-{number:03d}-2026"
    suffix = ("txt", "md", "pdf")[(number - 1) % 3]
    name = f"acceptance-{number:03d}.{suffix}"
    text = f"Zhiwei acceptance record {number}.\nThe unique verification code is {code}."
    text += "".join(
        f"\nEntry {item} records the source, the observed result, and a note for the next reviewer."
        for item in range(1, 1 + number * 7 % 100)
    )
    if suffix != "pdf":
        return name, code, text.encode()
    lines = [line for paragraph in text.splitlines() for line in wrap(paragraph, 86)]
    with pymupdf.open() as pdf:
        for offset in range(0, len(lines), 45):
            pdf.new_page().insert_text((36, 48), lines[offset : offset + 45])
        return name, code, pdf.tobytes()


def run(client, username, password):
    account = call(client, "POST", "/api/auth/login", json={"username": username, "password": password})
    private = [
        item for item in account["knowledge_bases"]
        if item["role"] == "owner" and item["visibility"] == "private"
    ]
    kb = next((item for item in private if item["name"] == "我的知识库"), None)
    if kb is None:
        if len(private) != 1:
            raise RuntimeError("请使用带有私密默认库「我的知识库」的独立验收账号。")
        kb = private[0]
    base = f"/api/knowledge-bases/{kb['id']}"
    if call(client, "GET", f"{base}/documents") or call(client, "GET", f"{base}/conversations")["items"]:
        raise RuntimeError("性能验收需要一个空的独立知识库。")

    processing, answers, questions = [], [], []
    for number in range(1, SAMPLES + 1):
        name, code, content = sample(number)
        upload = call(client, "POST", f"{base}/documents", files={"files": (name, content)})
        if upload["rejected"]:
            raise RuntimeError(f"上传失败 {name} {upload['rejected'][0]['message']}")
        path = f"/api/documents/{upload['accepted'][0]['document_id']}"
        start = monotonic()
        call(client, "POST", f"{path}/process")
        while True:
            doc = call(client, "GET", path)
            elapsed = monotonic() - start
            if doc["status"] == "ready":
                processing.append(elapsed)
                break
            if doc["status"] == "failed" or elapsed >= 120:
                job = doc["job"]
                raise RuntimeError(f"处理失败或超时 {name} {job['status']} {job['error_message']}")
            sleep(0.05)
        questions.append((name, code))

    for name, code in questions:
        conversation = call(client, "POST", f"{base}/conversations", json={"title": name})
        payload = {
            "question": f"请依据知识库文件 {name}，给出这份文件的唯一核验码，并附上原文引用。",
            "client_request_id": str(uuid4()),
        }
        start = monotonic()
        reply = call(client, "POST", f"/api/conversations/{conversation['id']}/messages", json=payload)
        answers.append(monotonic() - start)
        if code not in reply["answer"] or not any(
            citation["file_name"] == name and code in citation["excerpt"]
            for citation in reply["citations"]
        ):
            raise RuntimeError(f"回答或引用有误 {name}")
    return processing, answers


def summary(values, limit):
    p95 = sorted(values)[ceil(len(values) * 0.95) - 1]
    return {
        "count": len(values),
        "p95_seconds": round(p95, 3),
        "limit_seconds": limit,
        "passed": p95 <= limit,
        "sample_seconds": [round(value, 3) for value in values],
    }


def main():
    parser = argparse.ArgumentParser(description="在空的独立知识库执行 100 份文档和 100 次问答验收")
    parser.add_argument("--url", required=True)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--username", required=True)
    parser.add_argument("--environment", required=True, help="记录服务端硬件、网络和模型")
    args = parser.parse_args()
    password = os.getenv("ZHIWEI_ACCEPTANCE_PASSWORD") or getpass("验收账号密码：")
    with httpx.Client(base_url=args.url, headers={"Origin": args.origin}, timeout=120) as client:
        processing, answers = run(client, args.username, password)
    result = {
        "time_utc": datetime.now(UTC).isoformat(),
        "environment": args.environment,
        "processing": summary(processing, PROCESS_LIMIT),
        "answer": summary(answers, ANSWER_LIMIT),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["processing"]["passed"] and result["answer"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
