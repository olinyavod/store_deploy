#!/usr/bin/env python3
"""
Кроссплатформенный загрузчик в RuStore.

Повторяет логику Tools/uploadToRuStore.ps1:
1) Генерирует тело авторизации через ruStoreTokenGenerator.py (keyId + timestamp + подпись RSA-SHA512)
2) Получает JWE токен по https://public-api.rustore.ru/public/auth
3) Создаёт версию: POST /public/v1/application/{package}/version c полем whatsNew
4) Ждёт несколько секунд
5) Загружает .aab или .apk как multipart/form-data на соответствующий endpoint

Пример использования:
  python Tools/upload_toRuStore.py \
    --key-id <KEY_ID> \
    --private-key <BASE64_PRIVATE_KEY> \
    --package ru.tehnoupr.client \
    --aab Tools/ru.tehnoupr.client-Signed.aab \
    --whats-new "Small changes and fixes"

Требуемые зависимости: cryptography, requests
"""

import argparse
import base64
import json
import os
import sys
import time
from typing import Tuple

import requests


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def generate_auth_payload(key_id: str, private_key_b64: str) -> str:
    """
    Вызывает локальный генератор подписи (ruStoreTokenGenerator.py), чтобы получить JSON с keyId/timestamp/signature.
    Возвращает JSON-строку.
    """
    generator_path = os.path.join(SCRIPT_DIR, "ruStoreTokenGenerator.py")
    if not os.path.exists(generator_path):
        raise FileNotFoundError(f"ruStoreTokenGenerator.py не найден: {generator_path}")

    # Импортируем модуль напрямую и вызываем функцию, чтобы избежать зависимостей на venv/подпроцессы
    sys.path.insert(0, SCRIPT_DIR)
    try:
        import ruStoreTokenGenerator  # type: ignore
    except Exception as e:
        raise RuntimeError(f"Не удалось импортировать ruStoreTokenGenerator.py: {e}")

    # В модуле есть generate_signature(key_id, private_key_content)
    try:
        json_str = ruStoreTokenGenerator.generate_signature(key_id, private_key_b64)
    except Exception as e:
        raise RuntimeError(f"Ошибка генерации подписи: {e}")
    finally:
        # Чистим путь, чтобы не ломать импорт остальной программы
        if SCRIPT_DIR in sys.path:
            try:
                sys.path.remove(SCRIPT_DIR)
            except ValueError:
                pass

    return json_str


def request_jwe_token(auth_json: str) -> Tuple[str, int, str]:
    """
    Отправляет JSON на /public/auth и возвращает (jwe, ttl, timestamp).
    """
    url = "https://public-api.rustore.ru/public/auth"
    headers = {"Content-Type": "application/json"}
    resp = requests.post(url, data=auth_json.encode("utf-8"), headers=headers, timeout=30)
    try:
        data = resp.json()
    except Exception:
        raise RuntimeError(f"Некорректный ответ при аутентификации: HTTP {resp.status_code} - {resp.text}")

    if data.get("code") != "OK":
        raise RuntimeError(f"Ошибка аутентификации: code={data.get('code')} message={data.get('message')}")

    body = data.get("body") or {}
    jwe = body.get("jwe")
    ttl = body.get("ttl")
    ts = data.get("timestamp")
    if not jwe:
        raise RuntimeError(f"Не получен JWE токен. Ответ: {json.dumps(data, ensure_ascii=False)}")
    return jwe, int(ttl) if ttl is not None else 0, ts or ""


def create_version(package_name: str, whats_new: str, jwe: str) -> str:
    url = f"https://public-api.rustore.ru/public/v1/application/{package_name}/version"
    headers = {
        "Content-Type": "application/json",
        "Public-Token": jwe,
    }
    body = {"whatsNew": whats_new}
    resp = requests.post(url, json=body, headers=headers, timeout=30)
    try:
        data = resp.json()
    except Exception:
        raise RuntimeError(f"Некорректный ответ при создании версии: HTTP {resp.status_code} - {resp.text}")

    version = (data or {}).get("body")
    if not version:
        raise RuntimeError(f"Версия не получена. Ответ: {json.dumps(data, ensure_ascii=False)}")
    return str(version)


def upload_binary(package_name: str, version: str, file_path: str, jwe: str) -> dict:
    file_ext = os.path.splitext(file_path)[1].lower()
    if file_ext == ".apk":
        upload_url = (
            f"https://public-api.rustore.ru/public/v1/application/{package_name}/version/{version}/apk"
            f"?servicesType=Unknown&isMainApk=true"
        )
    elif file_ext == ".aab":
        upload_url = f"https://public-api.rustore.ru/public/v1/application/{package_name}/version/{version}/aab"
    else:
        raise ValueError("Поддерживаются только файлы .apk и .aab")

    headers = {"Public-Token": jwe}
    file_name = os.path.basename(file_path)
    file_size = os.path.getsize(file_path)

    with open(file_path, "rb") as f:
        files = {"file": (file_name, f, "application/octet-stream")}
        # Таймаут увеличен до 10 минут
        resp = requests.post(upload_url, headers=headers, files=files, timeout=600)

    # Пытаемся вернуть JSON; при ошибке отдадим текст
    try:
        data = resp.json()
    except Exception:
        data = {"status_code": resp.status_code, "text": resp.text}

    if not resp.ok:
        raise RuntimeError(
            f"Ошибка загрузки файла (HTTP {resp.status_code}). URL: {upload_url}. Ответ: {data}"
        )

    return data


def commit_version(package_name: str, version: str, jwe: str, priority_update: int = 0) -> dict:
    """
    Отправляет черновик версии приложения на модерацию (commit).
    См. документацию: POST /public/v1/application/{packageName}/version/{versionId}/commit?priorityUpdate={0..5}
    """
    if priority_update is None:
        priority_update = 0
    if not isinstance(priority_update, int) or not (0 <= priority_update <= 5):
        raise ValueError("priorityUpdate должен быть целым числом от 0 до 5")

    url = (
        f"https://public-api.rustore.ru/public/v1/application/{package_name}/version/{version}/commit"
        f"?priorityUpdate={priority_update}"
    )
    headers = {"Public-Token": jwe}

    resp = requests.post(url, headers=headers, timeout=60)
    try:
        data = resp.json()
    except Exception:
        data = {"status_code": resp.status_code, "text": resp.text}

    if not resp.ok:
        raise RuntimeError(
            f"Ошибка при отправке на модерацию (HTTP {resp.status_code}). URL: {url}. Ответ: {data}"
        )

    return data


def main() -> int:
    parser = argparse.ArgumentParser(description="Загрузка .aab/.apk в RuStore")
    parser.add_argument("--key-id", required=True, help="Идентификатор ключа RuStore")
    parser.add_argument("--private-key", required=True, help="Приватный ключ в Base64 (PKCS#8)")
    parser.add_argument("--package", required=True, help="Имя пакета приложения (packageName)")
    parser.add_argument("--aab", dest="artifact", default="", help="Путь к .aab/.apk. Если не указан, будет использован Tools/app.aab")
    parser.add_argument("--whats-new", default="Small changes and fixes", help="Текст изменений (whatsNew)")
    parser.add_argument("--sleep", type=int, default=5, help="Задержка перед загрузкой файла, сек")
    parser.add_argument(
        "--send-for-moderation",
        action="store_true",
        help="Отправить черновик версии на модерацию после загрузки файла",
    )
    parser.add_argument(
        "--priority-update",
        type=int,
        default=0,
        help="Приоритет обновления (0-5), по умолчанию 0",
    )

    args = parser.parse_args()

    print("Starting RuStore upload process...")
    print(f"Package Name: {args.package}")

    artifact_path = args.artifact or os.path.join(SCRIPT_DIR, "app.aab")
    if not os.path.exists(artifact_path):
        print(f"Error: AAB/APK file not found at path: {artifact_path}")
        return 1

    print(f"Using file: {artifact_path}")

    try:
        auth_json = generate_auth_payload(args.key_id, args.private_key)
    except Exception as e:
        print(f"Ошибка генерации auth JSON: {e}")
        return 1

    try:
        jwe, ttl, ts = request_jwe_token(auth_json)
    except Exception as e:
        print(f"Ошибка аутентификации: {e}")
        return 1

    print("Authentication successful")
    if ttl:
        print(f"Token TTL: {ttl} seconds")

    try:
        version = create_version(args.package, args.whats_new, jwe)
    except Exception as e:
        print(f"Ошибка создания версии: {e}")
        return 1

    print(f"Version created: {version}")

    if args.sleep > 0:
        print(f"Waiting {args.sleep} seconds for version to be processed...")
        time.sleep(args.sleep)

    file_size = os.path.getsize(artifact_path)
    file_name = os.path.basename(artifact_path)
    print("=== Upload Information ===")
    # Ограничим вывод токена для безопасности
    token_prefix = (jwe or "")[:20]
    print(f"File name: {file_name}")
    print(f"File size: {file_size} bytes ({round(file_size / (1024*1024), 2)} MB)")
    print(f"Token (first 20 chars): {token_prefix}...")
    print("==========================")

    try:
        result = upload_binary(args.package, version, artifact_path, jwe)
    except Exception as e:
        print(f"Ошибка при загрузке файла: {e}")
        return 1

    print("Upload Response:")
    try:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except Exception:
        print(str(result))

    if args.send_for_moderation:
        print("Отправляю черновик версии на модерацию (commit)...")
        try:
            commit_resp = commit_version(
                package_name=args.package,
                version=version,
                jwe=jwe,
                priority_update=args.priority_update,
            )
        except Exception as e:
            print(f"Ошибка при отправке на модерацию: {e}")
            return 1

        print("Commit Response:")
        try:
            print(json.dumps(commit_resp, ensure_ascii=False, indent=2))
        except Exception:
            print(str(commit_resp))

    return 0


if __name__ == "__main__":
    sys.exit(main())


