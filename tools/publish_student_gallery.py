"""Publish the public gallery using GitHub Release assets and GitHub Pages."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from shutil import copy2
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import ZipFile

from update_student_gallery import GALLERY_FOLDER, SITE_ROOT, gallery_files, update_gallery

REPO = "Xidian-ICTT-GZ/Xidian-ICTT-GZ.github.io"
SITE = "https://xidian.work"
ARCHIVE_NAME = "student-gallery.zip"
VERSION_PREFIX = "site-gallery-"
ASSET_PATH = re.compile(r"(?:photos|thumbnails)/[0-9a-f]{24}\.jpg")


def published_sources(offline):
    record = GALLERY_FOLDER / ".gallery-published.json"
    if record.is_file():
        return json.loads(record.read_text(encoding="utf-8")), {}
    if offline:
        return {}, {}

    print("首次运行，正在对照线上已发布的图廊…", flush=True)
    request = Request(f"{SITE}/gallery/gallery.json", headers={"Cache-Control": "no-cache"})
    try:
        with urlopen(request, timeout=30) as response:
            entries = json.load(response)["photos"]
        legacy = {entry["src"]: entry["thumbnail"] for entry in entries}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f"无法核对线上图廊，未处理本地照片。请稍后重试：{error}") from error
    return {}, legacy


def save_published_sources(fingerprints):
    with TemporaryDirectory(dir=GALLERY_FOLDER, prefix=".publish-") as staging:
        record = Path(staging) / ".gallery-published.json"
        record.write_text(json.dumps(fingerprints, ensure_ascii=False), encoding="utf-8")
        record.replace(GALLERY_FOLDER / record.name)


def apply_compression(changes, version):
    if not changes:
        return
    backups = GALLERY_FOLDER / ".originals" / version
    backups.mkdir(parents=True, exist_ok=False)
    for source, target, staged, original_hash in changes:
        if hashlib.sha256(source.read_bytes()).hexdigest() != original_hash:
            raise ValueError(f"处理期间照片已变动，请重试：{source.name}")
        if target != source and target.exists():
            raise ValueError(f"目标文件已存在，请先重命名：{target.name}")
        backup = backups / source.relative_to(GALLERY_FOLDER)
        backup.parent.mkdir(parents=True, exist_ok=True)
        copy2(source, backup)
    print(f"原图已备份到 {backups}", flush=True)
    for source, target, staged, _ in changes:
        staged.replace(target)
        if target != source:
            source.unlink()


def pack_gallery(destination, version, *, publish_local=False):
    try:
        from PIL import Image
        from gallery_photos import asset_name, prepare_photo
    except ImportError as error:
        raise ValueError("请先安装 Pillow：python3 -m pip install Pillow") from error

    if not GALLERY_FOLDER.is_dir():
        raise ValueError(f"找不到照片目录：{GALLERY_FOLDER}")

    previous, legacy = published_sources(offline=not publish_local)
    photos, changes = [], []
    fingerprints, verified = {}, {}
    # Stage on the same volume for atomic replacement. Hidden directories are
    # excluded from gallery_files, including backups and the local preview cache.
    with TemporaryDirectory(prefix=".prepare-", dir=GALLERY_FOLDER if publish_local else None) as temp:
        with ZipFile(destination, "w") as archive:
            for source, metadata in gallery_files(GALLERY_FOLDER):
                relative = source.relative_to(GALLERY_FOLDER)
                try:
                    digest = hashlib.sha256(source.read_bytes()).hexdigest()
                    known = previous.get(relative.as_posix()) == digest
                    large, preview, data, changed = prepare_photo(source, relative, known, legacy)
                    target = source
                    if data is not None:
                        if source.suffix.lower() not in {".jpg", ".jpeg"}:
                            target = source.with_suffix(".jpg")
                            if target.exists() or target in verified:
                                raise ValueError(f"请先解决同名文件冲突：{target.name}")
                        staged = Path(temp) / f"{len(changes)}.jpg"
                        staged.write_bytes(data)
                        changes.append((source, target, staged, digest))
                        digest = hashlib.sha256(data).hexdigest()
                        print(f"{relative}：{metadata.st_size:,} → {len(data):,} 字节", flush=True)
                    if changed:
                        verified[target] = preview
                except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
                    raise ValueError(f"照片处理失败（{relative}）：{error}") from error

                fingerprints[target.relative_to(GALLERY_FOLDER).as_posix()] = digest
                name = asset_name(target.relative_to(GALLERY_FOLDER), large, preview)
                src, thumbnail = f"photos/{name}", f"thumbnails/{name}"
                archive.writestr(src, large)
                archive.writestr(thumbnail, preview)
                photos.append({"src": src, "thumbnail": thumbnail, "alt": target.stem})
            archive.writestr("gallery.json", json.dumps({"version": version, "photos": photos}, ensure_ascii=False))

        if publish_local:
            apply_compression(changes, version)
            update_gallery(verified_thumbnails=verified)
    print(f"检查 {len(verified)} 张，压缩 {len(changes)} 张，已发布且未变动 {len(photos) - len(verified)} 张。")
    print(f"已打包 {len(photos)} 张照片，发布包 {destination.stat().st_size / 2**20:.1f} MiB。", flush=True)
    return fingerprints


def extract_gallery(source, destination, version):
    with ZipFile(source) as archive:
        manifest = json.loads(archive.read("gallery.json"))
        if manifest["version"] != version:
            raise ValueError("图廊索引版本与 Release 标签不一致。")

        files = ["gallery.json"]
        for photo in manifest["photos"]:
            src, thumbnail = photo["src"], photo["thumbnail"]
            if (not ASSET_PATH.fullmatch(src) or not ASSET_PATH.fullmatch(thumbnail)
                    or not src.startswith("photos/") or not thumbnail.startswith("thumbnails/")):
                raise ValueError("图廊发布包含有无效路径。")
            files.extend((src, thumbnail))

        if sorted(archive.namelist()) != sorted(set(files)) or len(files) != len(set(files)):
            raise ValueError("图廊发布包的照片与索引不匹配。")
        for filename in files:
            target = destination / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(filename) as entry, target.open("wb") as result:
                while block := entry.read(256 * 1024):
                    result.write(block)


def github_token():
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        return token

    result = subprocess.run(
        ["git", "credential", "fill"],
        input=f"protocol=https\nhost=github.com\npath={REPO}.git\n\n",
        text=True, capture_output=True, cwd=SITE_ROOT,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        check=False,
    )
    for line in result.stdout.splitlines():
        if line.startswith("password="):
            return line.partition("=")[2]
    raise ValueError("找不到可用的 GitHub 登录凭据。请配置 Git 的 GitHub 登录或 GH_TOKEN。")


def github_request(token, url, method, payload, content_type="application/json", length=None):
    if isinstance(payload, dict):
        payload = json.dumps(payload).encode("utf-8")
    headers = {"Accept": "application/vnd.github+json", "Content-Type": content_type}
    if length is not None:
        headers["Content-Length"] = str(length)
    request = Request(url, data=payload, method=method, headers=headers)
    request.add_unredirected_header("Authorization", f"Bearer {token}")
    try:
        with urlopen(request, timeout=90) as response:
            body = response.read()
            return json.loads(body) if body else None
    except HTTPError as error:
        try:
            message = json.load(error).get("message", error.reason)
        except ValueError:
            message = error.reason
        raise ValueError(f"GitHub API 返回 {error.code}：{message}") from error


def publish(archive, version, count, token):
    releases = f"https://api.github.com/repos/{REPO}/releases"
    draft = github_request(token, releases, "POST", {
        "tag_name": version,
        "name": f"团队影像 · {version.removeprefix(VERSION_PREFIX)}",
        "body": f"西电团队图廊发布包，共 {count} 张照片，含公开大图、缩略图和索引。",
        "draft": True,
        "make_latest": "false",
    })
    release = f"{releases}/{draft['id']}"
    upload = f"https://uploads.github.com/repos/{REPO}/releases/{draft['id']}/assets?"
    upload += urlencode({"name": ARCHIVE_NAME})
    with archive.open("rb") as source:
        asset = github_request(token, upload, "POST", source, "application/zip", archive.stat().st_size)
    if asset["state"] != "uploaded" or asset["size"] != archive.stat().st_size:
        raise ValueError(f"Release 附件校验失败，草稿仍保留在 {draft['html_url']}")
    published = github_request(token, release, "PATCH", {"draft": False, "make_latest": "false"})
    print(f"已发布 Release：{published['html_url']}", flush=True)
    workflow = f"https://api.github.com/repos/{REPO}/actions/workflows/pages.yml/dispatches"
    github_request(token, workflow, "POST", {"ref": "main"})


def wait_for_site(version):
    deadline = monotonic() + 300
    attempt = 0
    while monotonic() < deadline:
        attempt += 1
        query = urlencode({"version": version, "check": attempt})
        request = Request(f"{SITE}/gallery/gallery.json?{query}", headers={"Cache-Control": "no-cache"})
        try:
            with urlopen(request, timeout=10) as response:
                if json.load(response).get("version") == version:
                    print(f"线上图廊已更新：{SITE}/students.html")
                    return
        except (URLError, TimeoutError, ValueError):
            pass
        sleep(5)
    raise ValueError(f"Release 已发布，五分钟内尚未读到线上新版本。请查看 https://github.com/{REPO}/actions")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pack-only", type=Path, metavar="ZIP")
    mode.add_argument("--extract", nargs=3, metavar=("ZIP", "DIRECTORY", "VERSION"))
    parser.add_argument("--no-wait", action="store_true", help="Publish without waiting for the public Pages update")
    args = parser.parse_args()
    version = VERSION_PREFIX + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%fZ")

    try:
        if args.extract:
            archive, destination, version = args.extract
            extract_gallery(Path(archive), Path(destination), version)
        elif args.pack_only:
            pack_gallery(args.pack_only, version)
            print(f"图廊包版本：{version}")
        else:
            token = github_token()
            with TemporaryDirectory() as temporary:
                archive = Path(temporary) / ARCHIVE_NAME
                fingerprints = pack_gallery(archive, version, publish_local=True)
                publish(archive, version, len(fingerprints), token)
                save_published_sources(fingerprints)
            if not args.no_wait:
                wait_for_site(version)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
