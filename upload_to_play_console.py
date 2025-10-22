#!/usr/bin/env python3
"""
Кроссплатформенная загрузка в Google Play Console (Android Publisher API).

Повторяет логику Tools/upploadPlayConsole.ps1:
1) Генерация access token по Service Account JSON (через googleJwtGenerator.py)
2) Создание edit
3) Загрузка .aab (или .apk) через upload endpoint (uploadType=media)
4) Привязка к треку с release notes
5) Коммит edit

Пример:
  python Tools/upload_to_play_console.py \
    --service-account Tools/technoupr-dfb66-0a5a5470f754.json \
    --package ru.tehnoupr.client \
    --aab Tools/ru.tehnoupr.client-Signed.aab \
    --track internal \
    --status completed \
    --notes "Bug fixes and improvements" \
    --lang ru-RU

Зависимости: google-auth*, requests
"""

import argparse
import json
import os
import sys
from typing import Optional, Tuple

import requests


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def generate_access_token(service_account_json_path: str, verbose: bool = False) -> Tuple[str, Optional[str]]:
    """
    Получает токен доступа из Service Account JSON, используя локальный модуль googleJwtGenerator.py.
    Возвращает (access_token, expiry_iso8601_str | None)
    """
    gen_path = os.path.join(SCRIPT_DIR, "googleJwtGenerator.py")
    if not os.path.exists(gen_path):
        raise FileNotFoundError(f"googleJwtGenerator.py не найден: {gen_path}")

    sys.path.insert(0, SCRIPT_DIR)
    try:
        import googleJwtGenerator  # type: ignore
        token, expiry = googleJwtGenerator.generate_jwt_token(service_account_json_path, None, verbose)  # type: ignore
        expiry_str = None
        try:
            if expiry is not None:
                expiry_str = getattr(expiry, "isoformat", lambda: str(expiry))() + "Z"
        except Exception:
            expiry_str = None
        return token, expiry_str
    finally:
        if SCRIPT_DIR in sys.path:
            try:
                sys.path.remove(SCRIPT_DIR)
            except ValueError:
                pass


def create_edit(package_name: str, access_token: str) -> str:
    url = f"https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{package_name}/edits"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    resp = requests.post(url, headers=headers, timeout=30)
    try:
        data = resp.json()
    except Exception:
        raise RuntimeError(f"Некорректный ответ при создании edit: HTTP {resp.status_code} - {resp.text}")
    if not resp.ok or "id" not in data:
        raise RuntimeError(f"Ошибка создания edit: {json.dumps(data, ensure_ascii=False)}")
    return str(data["id"])


def upload_artifact(package_name: str, edit_id: str, file_path: str, access_token: str) -> int:
    file_ext = os.path.splitext(file_path)[1].lower()
    if file_ext == ".aab":
        endpoint = "bundles"
    elif file_ext == ".apk":
        endpoint = "apks"
    else:
        raise ValueError("Поддерживаются только файлы .aab или .apk")

    url = (
        f"https://androidpublisher.googleapis.com/upload/androidpublisher/v3/applications/"
        f"{package_name}/edits/{edit_id}/{endpoint}?uploadType=media"
    )
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/octet-stream",
    }

    with open(file_path, "rb") as f:
        resp = requests.post(url, headers=headers, data=f, timeout=600)

    try:
        data = resp.json()
    except Exception:
        raise RuntimeError(f"Некорректный ответ при загрузке {endpoint}: HTTP {resp.status_code} - {resp.text}")

    if not resp.ok or "versionCode" not in data:
        raise RuntimeError(f"Ошибка загрузки {endpoint}: {json.dumps(data, ensure_ascii=False)}")
    return int(data["versionCode"])  # Google API возвращает число


def assign_to_track(package_name: str, edit_id: str, track: str, version_code: int, status: str,
                    language: str, notes: str, access_token: str) -> None:
    url = f"https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{package_name}/edits/{edit_id}/tracks/{track}"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    body = {
        "releases": [
            {
                "versionCodes": [version_code],
                "status": status,
                "releaseNotes": [
                    {"language": language, "text": notes}
                ],
            }
        ]
    }
    resp = requests.put(url, headers=headers, json=body, timeout=30)
    if not resp.ok:
        try:
            data = resp.json()
        except Exception:
            data = {"status_code": resp.status_code, "text": resp.text}
        raise RuntimeError(f"Ошибка назначения трека: {json.dumps(data, ensure_ascii=False)}")


def commit_edit(package_name: str, edit_id: str, access_token: str) -> dict:
    # POST .../edits/{editId}:commit
    url = f"https://androidpublisher.googleapis.com/androidpublisher/v3/applications/{package_name}/edits/{edit_id}:commit"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    resp = requests.post(url, headers=headers, timeout=30)
    try:
        data = resp.json()
    except Exception:
        raise RuntimeError(f"Некорректный ответ при коммите: HTTP {resp.status_code} - {resp.text}")
    if not resp.ok:
        raise RuntimeError(f"Ошибка коммита: {json.dumps(data, ensure_ascii=False)}")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description="Загрузка .aab/.apk в Google Play Console")
    parser.add_argument("--service-account", dest="service_account", default="",
                        help="Путь к Service Account JSON. Если пусто, возьмется файл по умолчанию в Tools/")
    parser.add_argument("--package", default="ru.tehnoupr.client", help="Имя пакета")
    parser.add_argument("--aab", dest="artifact", default="",
                        help="Путь к .aab/.apk. По умолчанию Tools/<package>-Signed.aab")
    parser.add_argument("--track", default="internal", help="Трек: internal|alpha(=closed)|beta(=open)|production|both")
    parser.add_argument("--status", default="completed", help="Статус релиза: draft|completed")
    parser.add_argument("--notes", default="Bug fixes and improvements", help="Текст release notes")
    parser.add_argument("--lang", default="ru-RU", help="Язык release notes (напр. ru-RU)")
    parser.add_argument("--version-code", dest="version_code", type=int, default=None,
                        help="Использовать существующий versionCode и пропустить загрузку файла")
    # Доп. флаги для одновременного создания релизов в нескольких треках
    parser.add_argument("--create-internal", action="store_true",
                        help="Дополнительно создать релиз во внутреннем тестировании (internal)")
    parser.add_argument("--create-closed", action="store_true",
                        help="Дополнительно создать релиз в закрытом тестировании (closed/alpha) и отправить на модерацию при status=completed")
    parser.add_argument("--internal-status", default=None,
                        help="Переопределить статус для internal: draft|completed")
    parser.add_argument("--closed-status", default=None,
                        help="Переопределить статус для closed(alpha): draft|completed")
    parser.add_argument("--closed-notes", default=None,
                        help="Переопределить release notes для closed(alpha)")
    parser.add_argument("--closed-lang", default=None,
                        help="Переопределить язык release notes для closed(alpha)")
    parser.add_argument("--verbose", action="store_true", help="Подробный вывод при генерации токена")

    args = parser.parse_args()

    # Defaults
    service_account = args.service_account or os.path.join(SCRIPT_DIR, "technoupr-dfb66-0a5a5470f754.json")
    if not os.path.exists(service_account):
        print(f"Error: Service account JSON file not found at path: {service_account}")
        return 1

    artifact_required = args.version_code is None
    artifact_path = args.artifact or os.path.join(SCRIPT_DIR, f"{args.package}-Signed.aab")
    if artifact_required:
        if not os.path.exists(artifact_path):
            print(f"Error: AAB/APK file not found at path: {artifact_path}")
            return 1

    print("Starting Google Play Console upload process...")
    print(f"Package Name: {args.package}")
    print(f"Track: {args.track}")
    if artifact_required:
        print(f"Using file: {artifact_path}")
    else:
        print(f"Using provided version code: {args.version_code}")

    # 1) Access token
    try:
        access_token, expiry_str = generate_access_token(service_account, args.verbose)
    except Exception as e:
        print(f"Failed to generate access token: {e}")
        return 1
    print("JWT token generated successfully")

    # 2) Create edit
    try:
        edit_id = create_edit(args.package, access_token)
    except Exception as e:
        print(f"Error creating edit: {e}")
        return 1
    print(f"Edit created with ID: {edit_id}")

    # 3) Upload artifact (optional)
    if args.version_code is not None:
        version_code = int(args.version_code)
        print("Skipping upload step - using provided version code")
        print(f"Version code: {version_code}")
    else:
        try:
            version_code = upload_artifact(args.package, edit_id, artifact_path, access_token)
        except Exception as e:
            print(f"Exception during upload: {e}")
            return 1
        print("Artifact uploaded successfully")
        print(f"Version code: {version_code}")

    # 4) Assign to track(s)
    def normalize_track_name(track_value: str) -> str:
        tv = (track_value or "").strip().lower()
        if tv == "closed":
            return "alpha"  # API использует alpha для закрытого тестирования
        if tv == "open":
            return "beta"   # API использует beta для открытого тестирования
        return tv

    requested_track = normalize_track_name(args.track)

    tracks_to_assign = []  # type: ignore[var-annotated]
    if requested_track and requested_track != "both":
        tracks_to_assign.append(requested_track)
    # Явные флаги
    if args.create_internal or requested_track == "both":
        tracks_to_assign.append("internal")
    if args.create_closed or requested_track == "both":
        tracks_to_assign.append("alpha")
    # Уберем дубликаты, сохраняя порядок
    seen = set()
    unique_tracks = []
    for t in tracks_to_assign:
        if t not in seen and t:
            unique_tracks.append(t)
            seen.add(t)

    if not unique_tracks:
        unique_tracks = ["internal"]

    print("Assigning release to tracks:", ", ".join(unique_tracks))

    try:
        for track_name in unique_tracks:
            if track_name == "internal":
                status = (args.internal_status or args.status) or "completed"
                lang = args.lang
                notes = args.notes
            elif track_name == "alpha":
                status = (args.closed_status or args.status) or "completed"
                lang = args.closed_lang or args.lang
                notes = args.closed_notes or args.notes
            else:
                status = args.status
                lang = args.lang
                notes = args.notes

            print(f" -> {track_name}: status={status}")
            assign_to_track(
                args.package,
                edit_id,
                track_name,
                version_code,
                status,
                lang,
                notes,
                access_token,
            )
    except Exception as e:
        print(f"Error assigning to track(s): {e}")
        return 1
    print("Track assignment successful")

    # 5) Commit
    try:
        commit = commit_edit(args.package, edit_id, access_token)
    except Exception as e:
        print(f"Error committing changes: {e}")
        return 1
    print("Changes committed successfully")
    try:
        print("\nRelease details:")
        print(json.dumps(commit, ensure_ascii=False, indent=2))
    except Exception:
        pass

    print("\n=== Upload completed successfully ===")
    print(f"Package: {args.package}")
    print(f"Version code: {version_code}")
    print(f"Track: {args.track}")
    print(f"Status: {args.status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())


