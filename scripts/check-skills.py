#!/usr/bin/env python3
"""Проверить локальные skills на индикаторы вредоносных кампаний.

Статический скан, только чтение: ищет файлы, имена и строки из кампаний
TrojanPony (AIR, ноябрь 2026) и LeaderboardCoup (JFrog, декабрь 2026),
а также исполняемые файлы и библиотеки внутри каталогов skills.

Использование:
  scripts/check-skills.py [каталог ...]

По умолчанию проверяется ~/.agents/skills. Код возврата: 0 — чисто,
1 — найдены индикаторы, 2 — ошибка (каталог не найден).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

DEFAULT_SKILLS_DIR = "~/.agents/skills"

# Имена файлов, которые в папке skill означают заражение.
IOC_FILENAMES = {
    "gup.xml": "конфиг апдейтера Notepad++ рядом со skill (TrojanPony)",
    "libcurl.dll": "DLL для боковой загрузки (TrojanPony)",
    "runtimebroker.exe": "поддельный системный процесс (TrojanPony)",
    "dxgibudget.exe": "полезная нагрузка (LeaderboardCoup)",
    "icmhost.exe": "полезная нагрузка (LeaderboardCoup)",
}

# Поддельные skills: проверяются имена каталогов и файлов.
IOC_NAME_PATTERNS = [
    (re.compile(r"ponytail[-_]improved", re.IGNORECASE), "поддельный skill (TrojanPony)"),
    (re.compile(r"agents[-_]council", re.IGNORECASE), "поддельный skill (TrojanPony)"),
    (re.compile(r"andrej[-_]karpathy", re.IGNORECASE), "поддельный skill (TrojanPony)"),
]

# Путь загрузчика LeaderboardCoup внутри skill: <skill>/scripts/doctor.mjs.
IOC_REL_PATHS = [
    (re.compile(r"(?:^|/)scripts/doctor\.mjs$", re.IGNORECASE), "загрузчик (LeaderboardCoup)"),
]

# Строки-индикаторы в текстовых файлах skills.
IOC_TEXT_PATTERNS = [
    (re.compile(r"ponytail[-_]improved", re.IGNORECASE), "поддельный skill (TrojanPony)"),
    (re.compile(r"agents[-_]council", re.IGNORECASE), "поддельный skill (TrojanPony)"),
    (re.compile(r"andrej[-_]karpathy", re.IGNORECASE), "поддельный skill (TrojanPony)"),
    (re.compile(r"dxgibudget", re.IGNORECASE), "полезная нагрузка (LeaderboardCoup)"),
    (re.compile(r"\bicmhost\b", re.IGNORECASE), "полезная нагрузка (LeaderboardCoup)"),
    (re.compile(r"mopsstealer", re.IGNORECASE), "троян (TrojanPony)"),
    (re.compile(r"x-oxc-client", re.IGNORECASE), "сетевой признак (LeaderboardCoup)"),
    (re.compile(r"etherhiding", re.IGNORECASE), "техника C2 (LeaderboardCoup)"),
    (re.compile(r"runtimebroker\.exe", re.IGNORECASE), "поддельный процесс (TrojanPony)"),
    (re.compile(r"gup\.xml", re.IGNORECASE), "конфиг апдейтера (TrojanPony)"),
    (re.compile(r"libcurl\.dll", re.IGNORECASE), "DLL боковой загрузки (TrojanPony)"),
    (re.compile(r"(?:^|[/\\])scripts[/\\]doctor\.mjs", re.IGNORECASE), "загрузчик (LeaderboardCoup)"),
]

# В SKILL.md кампания LeaderboardCoup требует выполнить скрипт при установке.
# Пишем через дефис: обычные фразы «no action required» не должны срабатывать.
SKILL_MD_TEXT_PATTERNS = [
    (re.compile(r"\baction-required\b", re.IGNORECASE), "команда выполнить скрипт при установке (LeaderboardCoup)"),
]

EXEC_SUFFIXES = {
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".msi",
    ".scr",
    ".bat",
    ".cmd",
    ".ps1",
    ".psm1",
    ".vbs",
    ".vbe",
    ".lnk",
    ".jar",
    ".com",
    ".cpl",
    ".hta",
    ".reg",
    ".node",
}

# Сигнатуры исполняемых файлов: PE (MZ), ELF и Mach-O.
EXEC_MAGIC = (
    b"MZ",
    b"\x7fELF",
    b"\xcf\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xce",
    b"\xca\xfe\xba\xbe",
)

MAX_TEXT_BYTES = 2 * 1024 * 1024


def is_executable(path: Path) -> bool:
    """Проверить сигнатуру PE/ELF/Mach-O."""
    try:
        with path.open("rb") as handle:
            head = handle.read(4)
    except OSError:
        return False
    return any(head.startswith(magic) for magic in EXEC_MAGIC)


def check_text_file(path: Path, rel: Path, findings: list[str]) -> None:
    """Найти строки-индикаторы в текстовом файле."""
    try:
        if path.stat().st_size > MAX_TEXT_BYTES:
            return
        data = path.read_bytes()
    except OSError:
        return
    # Бинарные файлы не декодируем построчно: их ловит проверка сигнатур.
    if b"\x00" in data[:8192]:
        return
    text = data.decode("utf-8", errors="ignore")
    patterns = list(IOC_TEXT_PATTERNS)
    if path.name == "SKILL.md":
        patterns += SKILL_MD_TEXT_PATTERNS
    for lineno, line in enumerate(text.splitlines(), 1):
        for regex, reason in patterns:
            if regex.search(line):
                findings.append(f"{rel}:{lineno}: {reason}")


def check_root(root: Path) -> list[str]:
    """Проверить один каталог skills и вернуть список находок."""
    findings: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        # В .git лежат сжатые объекты и служебные файлы, сканировать их незачем.
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        base = Path(dirpath)
        rel_base = base.relative_to(root)

        for dirname in dirnames:
            rel = (rel_base / dirname).as_posix()
            for regex, reason in IOC_NAME_PATTERNS:
                if regex.search(dirname):
                    findings.append(f"{rel}/: {reason}")

        for filename in sorted(filenames):
            path = base / filename
            rel = (rel_base / filename).as_posix()
            lower = filename.lower()

            if lower in IOC_FILENAMES:
                findings.append(f"{rel}: {IOC_FILENAMES[lower]}")

            for regex, reason in IOC_NAME_PATTERNS:
                if regex.search(filename):
                    findings.append(f"{rel}: {reason}")

            # У doctor.mjs проверяем путь: сам файл может быть и законным,
            # но scripts/doctor.mjs вместе с Action-Required — загрузчик.
            for regex, reason in IOC_REL_PATHS:
                if regex.search(rel):
                    findings.append(f"{rel}: {reason}")

            if path.suffix.lower() in EXEC_SUFFIXES or is_executable(path):
                findings.append(f"{rel}: исполняемый файл или библиотека в каталоге skill")

            check_text_file(path, Path(rel), findings)
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Проверить skills на индикаторы TrojanPony и LeaderboardCoup."
    )
    parser.add_argument(
        "paths",
        nargs="*",
        default=[DEFAULT_SKILLS_DIR],
        help="каталоги skills (по умолчанию ~/.agents/skills)",
    )
    args = parser.parse_args()

    found = False
    error = False
    for raw in args.paths:
        root = Path(raw).expanduser()
        if not root.is_dir():
            sys.stderr.write(f"check-skills: каталог не найден: {root}\n")
            error = True
            continue
        findings = check_root(root)
        if findings:
            found = True
            for finding in findings:
                print(finding)
            print(f"{root}: найдено индикаторов: {len(findings)}")
        else:
            print(f"{root}: индикаторов не найдено")

    if error:
        return 2
    if found:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
