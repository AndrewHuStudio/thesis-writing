"""Check frozen inference files after a Windows fast-forward. Requires only Git and Python."""
import argparse
from pathlib import Path
from shutil import copymode
import subprocess
import sys
from tempfile import NamedTemporaryFile


ROOT = Path(__file__).resolve().parents[2]
FROZEN = ":(attr:text eol=lf)m-MediGraph/**"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def check(restore):
    names = git("ls-files", "-z", "--", FROZEN).decode().rstrip("\0").split("\0")
    if len(names) != 11 or git("diff", "--cached", "--name-only", "--", FROZEN):
        raise ValueError("冻结文件清单不符或已有暂存改动，请先检查 Git 状态。")
    pending = []
    for name in names:
        path = ROOT / name
        if not path.is_file() or path.resolve() != path or path.stat().st_nlink != 1:
            raise ValueError(f"缺少独立的本地文件 {name}")
        expected = git("cat-file", "blob", "HEAD:" + name)
        actual = path.read_bytes()
        if actual == expected:
            continue
        if actual != expected.replace(b"\n", b"\r\n"):
            raise ValueError(f"文件含换行以外的差异，保留本地内容 {name}")
        pending.append((path, actual, expected))
    if pending and not restore:
        raise ValueError(f"有 {len(pending)} 份文件仍为 CRLF，可用 --restore-lf 恢复。")
    entries = git("ls-files", "--stage", "-z", "--", FROZEN)
    for path, actual, expected in pending:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(expected)
        try:
            copymode(path, temp)
            if path.read_bytes() != actual:
                raise ValueError(f"检查期间文件已变化，停止更新 {path.name}")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    if pending:
        # A different file size can leave a false dirty status after a line-ending change.
        # Reuse the exact index entries without staging any working-tree content.
        if git("ls-files", "--stage", "-z", "--", FROZEN) != entries:
            raise ValueError("检查期间 Git 暂存内容变化，未刷新索引。")
        subprocess.run(["git", "update-index", "-z", "--index-info"],
                       input=entries, cwd=ROOT, check=True)
    print(f"冻结推理文件校验通过，共 {len(names)} 份，本次还原换行 {len(pending)} 份。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restore-lf", action="store_true", help="只还原与 HEAD 仅相差 CRLF 的文件")
    try:
        check(parser.parse_args().restore_lf)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
