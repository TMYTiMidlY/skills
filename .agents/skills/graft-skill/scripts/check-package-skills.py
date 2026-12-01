#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Verify locked skill archives and check official sources for newer releases.

Exit 0 means all locks verified with no newer release observed, 1 means a
candidate was verified, and 2 means an input, source, or integrity check failed.
Without a CDN candidate URL, only the locked CDN artifact can be verified.
"""

import argparse
import base64
import gzip
import hashlib
import io
import json
import re
import stat
import sys
import tarfile
import tempfile
import zipfile
import zlib
from dataclasses import dataclass
from itertools import takewhile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

ROOT = Path(__file__).resolve().parents[4]
NPM_HOST = "registry.npmjs.org"
CDN_HOST = "fe-static.xhscdn.com"
MAX_DOWNLOAD = 20 * 1024 * 1024
MAX_UNPACKED = 64 * 1024 * 1024
MAX_ENTRIES = 4096
STABLE_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
DEVICE_NAME = re.compile(r"(?:aux|con|nul|prn|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?", re.I)


def version_key(value):
    if not isinstance(value, str) or not STABLE_VERSION.fullmatch(value):
        raise ValueError("expected a stable major.minor.patch release version")
    return tuple(map(int, value.split(".")))


def official_path(url, host):
    if not isinstance(url, str) or not re.fullmatch(r"[A-Za-z0-9._:/-]+", url):
        raise ValueError("expected a public HTTPS URL without credentials, query, or fragment")
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != host:
        raise ValueError(f"expected a public HTTPS URL on {host}")
    return parsed.path


class OfficialRedirect(HTTPRedirectHandler):
    def __init__(self, host):
        self.host = host

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        official_path(newurl, self.host)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, host):
    official_path(url, host)
    try:
        with build_opener(OfficialRedirect(host)).open(url, timeout=30) as response:
            data = response.read(MAX_DOWNLOAD + 1)
    except HTTPError as error:
        raise ValueError(f"{host} returned HTTP {error.code}") from error
    except URLError as error:
        raise ValueError(f"could not reach {host} ({type(error.reason).__name__})") from error
    if len(data) > MAX_DOWNLOAD:
        raise ValueError("download exceeds size limit")
    return data


def archive_path(name, is_dir=False):
    if is_dir:
        name = name.removesuffix("/")
    parts = tuple(name.split("/"))
    if (
        len(name) > 1024
        or len(parts) > 32
        or any(not part or part.endswith((" ", ".")) or DEVICE_NAME.fullmatch(part) for part in parts)
        or any(part.casefold() == ".git" for part in parts)
        or any(ord(char) < 32 or char in "\\:" for char in name)
    ):
        raise ValueError("archive contains an unsafe path")
    return parts


@dataclass(frozen=True)
class Member:
    name: str
    is_dir: bool
    mode: int
    size: int
    info: tarfile.TarInfo | zipfile.ZipInfo


def tar_members(archive):
    for info in archive:
        if not (info.isfile() or info.isdir()) or info.issparse():
            raise ValueError("tar contains a link, special file, or sparse file")
        yield Member(info.name, info.isdir(), info.mode, info.size, info)


def zip_members(archive):
    for info in archive.infolist():
        mode = info.external_attr >> 16 if info.create_system == 3 else 0
        file_type = stat.S_IFMT(mode)
        if (
            file_type not in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG)
            or info.flag_bits & 1
            or info.filename != info.orig_filename
        ):
            raise ValueError("ZIP contains a link, special file, encrypted entry, or invalid name")
        yield Member(info.orig_filename, info.is_dir(), mode, info.file_size, info)


def checked_members(members):
    entries = {}
    total = 0
    for member in members:
        path = archive_path(member.name, member.is_dir)
        total += member.size
        if len(entries) >= MAX_ENTRIES or total > MAX_UNPACKED or member.size < 0:
            raise ValueError("archive exceeds file count or unpacked size limit")
        if path in entries:
            raise ValueError("archive contains a duplicate path")
        entries[path] = member
    for path in entries:
        for index in range(1, len(path)):
            parent = entries.get(path[:index])
            if parent and not parent.is_dir:
                raise ValueError("archive uses a file as a directory")
    return entries


def read_member(open_member, member):
    with open_member(member.info) as stream:
        data = stream.read(member.size + 1)
    if len(data) != member.size:
        raise ValueError("archive member size differs from its header")
    return data


def minitool_skill_version(text):
    lines = text.splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError("CDN SKILL.md has no frontmatter")
    frontmatter = lines[1:lines.index("---", 1)]
    sections = [i for i, line in enumerate(frontmatter) if line.rstrip() == "metadata:"]
    if len(sections) != 1:
        raise ValueError("CDN SKILL.md has no unique metadata mapping")
    section = frontmatter[sections[0] + 1:]
    metadata = [line for line in takewhile(lambda line: line.startswith(" ") or not line.strip(), section)
                if line.strip() and not line.lstrip().startswith("#")]
    indent = min((len(line) - len(line.lstrip(" ")) for line in metadata), default=0)
    versions = [line.split(":", 1)[1].strip() for line in metadata if line[indent:].startswith("version:")]
    if len(versions) != 1:
        raise ValueError("CDN SKILL.md has no unique metadata.version")
    value = versions[0]
    return value[1:-1] if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'" else value


def check_contents(lock, name, version, members, open_member, work_dir, label):
    root = archive_path(lock["archive_subdir"])
    skill_file = root + ("SKILL.md",)
    npm = lock["source_kind"] == "npm"
    manifest_path = ("package", "package.json") if npm else root + ("skill-package.json",)
    for required in (skill_file, manifest_path):
        if required not in members or members[required].is_dir:
            raise ValueError("archive is missing the skill or release metadata at its expected path")
    manifest = json.loads(read_member(open_member, members[manifest_path]))
    if manifest["name"] != (lock["package"] if npm else name) or manifest["version"] != version:
        raise ValueError("archive name or version differs from its source metadata")
    if not npm and (
        manifest["format"] != "cursor-skill-zip-v1"
        or minitool_skill_version(read_member(open_member, members[skill_file]).decode("utf-8")) != version
    ):
        raise ValueError("CDN package format or SKILL.md version differs from its release metadata")

    output = Path(tempfile.mkdtemp(prefix=f"{name}-{label}-", dir=work_dir)) if work_dir else None
    for path, member in members.items():
        if path[:len(root)] != root or path == root:
            continue
        target = output.joinpath(*path[len(root):]) if output else None
        if member.is_dir:
            if target:
                target.mkdir(parents=True, exist_ok=True)
            continue
        data = read_member(open_member, member)
        if target:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)
            target.chmod(0o644 | (member.mode & 0o111))
    if output:
        print(f"  {label} skill extracted to {output}")


def verify_archive(lock, name, version, url, work_dir, *, locked=False, integrity=None):
    npm = lock["source_kind"] == "npm"
    data = download(url, NPM_HOST if npm else CDN_HOST)
    digest = hashlib.sha256(data).hexdigest()
    if locked and digest != lock["sha256"]:
        raise ValueError(f"locked SHA-256 mismatch (received {digest})")
    if npm:
        sri = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")
        if sri != integrity:
            raise ValueError("npm SHA-512 SRI mismatch")

    label = "locked" if locked else "candidate"
    if npm:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as compressed:
            unpacked = compressed.read(MAX_UNPACKED + 1)
        if len(unpacked) > MAX_UNPACKED:
            raise ValueError("tar stream exceeds unpacked size limit")
        with tarfile.open(fileobj=io.BytesIO(unpacked), mode="r:") as archive:
            members = checked_members(tar_members(archive))
            check_contents(lock, name, version, members, archive.extractfile, work_dir, label)
    else:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = checked_members(zip_members(archive))
            check_contents(lock, name, version, members, archive.open, work_dir, label)
    print(f"  {label} {version} SHA-256 {digest}")


def npm_dist(packument, package, version):
    entry = packument["versions"][version]
    if entry["name"] != package or entry["version"] != version:
        raise ValueError("npm version metadata has an unexpected name or version")
    url, integrity = entry["dist"]["tarball"], entry["dist"]["integrity"]
    if official_path(url, NPM_HOST) != f"/{package}/-/{package}-{version}.tgz":
        raise ValueError("npm tarball URL does not match the selected release")
    if not isinstance(integrity, str) or not re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", integrity):
        raise ValueError("npm version metadata has no valid SHA-512 SRI")
    return url, integrity


def check_npm(name, lock, work_dir):
    package, version = lock["package"], lock["version"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", package):
        raise ValueError("expected an unscoped npm package name")
    packument = json.loads(download(f"https://{NPM_HOST}/{package}", NPM_HOST))
    url, integrity = npm_dist(packument, package, version)
    if url != lock["url"] or integrity != lock["dist_integrity"]:
        raise ValueError("npm tarball URL or SRI for the locked version changed")
    verify_archive(lock, name, version, url, work_dir, locked=True, integrity=integrity)
    latest = packument["dist-tags"]["latest"]
    if version_key(latest) < version_key(version):
        raise ValueError("npm latest tag points to a version older than the lock")
    if latest == version:
        print(f"{name}: up-to-date (npm latest {latest})")
        return False
    url, integrity = npm_dist(packument, package, latest)
    verify_archive(lock, name, latest, url, work_dir, integrity=integrity)
    print(f"{name}: candidate (npm latest {latest}; SRI {integrity})")
    return True


def cdn_version(name, url):
    path = official_path(url, CDN_HOST)
    match = re.fullmatch(rf"/minitool/[0-9]+/{re.escape(name)}-([0-9.]+)\.skill", path)
    if not match:
        raise ValueError("CDN URL must be the public versioned .skill download from Builder Hub")
    version_key(match[1])
    return match[1]


def check_cdn(name, lock, release_url, work_dir):
    version = lock["version"]
    if cdn_version(name, lock["url"]) != version:
        raise ValueError("locked CDN URL version differs from the manifest")
    verify_archive(lock, name, version, lock["url"], work_dir, locked=True)
    if release_url is None:
        print(f"{name}: source-unverified (locked {version} verified; supply a Builder Hub release URL)")
        return False
    release = cdn_version(name, release_url)
    if version_key(release) < version_key(version):
        raise ValueError("provided CDN release is older than the lock")
    if release == version:
        if release_url != lock["url"]:
            verify_archive(lock, name, release, release_url, work_dir, locked=True)
        print(f"{name}: up-to-date (provided CDN release {release} matches lock)")
        return False
    verify_archive(lock, name, release, release_url, work_dir)
    print(f"{name}: candidate (provided CDN release {release}; compare before updating the lock)")
    return True


def check_readme(name, lock, readme):
    prefix = f"| [{name}](skills/{name}/SKILL.md) | "
    sources = [line[len(prefix):].split(" | ", 1)[0] for line in readme.splitlines() if line.startswith(prefix)]
    if len(sources) != 1 or not re.fullmatch(r"\[[^\]]+\]\(" + re.escape(lock["url"]) + r"\)", sources[0]):
        raise ValueError("README source link does not match package-skills.json")
    if not re.search(r"(?<![0-9.])" + re.escape(lock["version"]) + r"(?![0-9.])", sources[0].split("](", 1)[0]):
        raise ValueError("README source label does not include the locked version")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--skill", help="check only this skill from package-skills.json")
    parser.add_argument("--release-url", help="public CDN artifact URL from the current Builder Hub prompt")
    parser.add_argument("--work-dir", type=Path, help="existing work directory for isolated extracted trees")
    args = parser.parse_args()

    try:
        locks = json.loads((ROOT / "package-skills.json").read_text(encoding="utf-8"))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        if not isinstance(locks, dict) or not locks:
            raise ValueError("package-skills.json must contain a nonempty object")
        if args.skill and args.skill not in locks:
            raise ValueError("--skill is not listed in package-skills.json")
        selected = {args.skill: locks[args.skill]} if args.skill else locks
        cdn = [name for name, lock in selected.items() if lock.get("source_kind") == "cdn"]
        if args.release_url is not None:
            if len(cdn) != 1:
                raise ValueError("--release-url requires selecting exactly one CDN skill")
            cdn_version(cdn[0], args.release_url)
        if args.work_dir and not args.work_dir.is_dir():
            raise ValueError("--work-dir must be an existing directory")
    except (OSError, ValueError, AttributeError) as error:
        parser.error(str(error))

    result = 0
    for name, lock in selected.items():
        try:
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
                raise ValueError("invalid skill name in package-skills.json")
            version_key(lock["version"])
            if not re.fullmatch(r"[0-9a-f]{64}", lock["sha256"]):
                raise ValueError("invalid locked SHA-256")
            check_readme(name, lock, readme)
            if lock["source_kind"] == "npm":
                candidate = check_npm(name, lock, args.work_dir)
            elif lock["source_kind"] == "cdn":
                candidate = check_cdn(name, lock, args.release_url, args.work_dir)
            else:
                raise ValueError("unsupported source_kind")
            result = max(result, int(candidate))
        except (OSError, ValueError, KeyError, TypeError, EOFError, tarfile.TarError, zipfile.BadZipFile,
                NotImplementedError, zlib.error) as error:
            print(f"{name}: error: {error}", file=sys.stderr)
            result = 2
    return result


if __name__ == "__main__":
    raise SystemExit(main())
