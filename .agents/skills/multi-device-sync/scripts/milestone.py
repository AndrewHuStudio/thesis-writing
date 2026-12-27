"""Preview and publish one reviewed milestone from the repository root."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from receive import DEFAULT_REMOTE, git, git_path


BLOCKED = re.compile(
    r'(^|/)(s-门诊平面生成系统|\.git|\.venv|venv|node_modules|__pycache__|'
    r'logs?|cache|\.cache|tmp|temp|runtime|临时核对)(/|$)|'
    r'(^|/)(\.env|~\$|id_rsa|id_ed25519|\.npmrc|\.netrc)|'
    r'credentials?|secrets?|password|api[_-]?key|私钥|密钥|患者名单|病历|'
    r'\.(key|pem|pfx|p12|db|sqlite3?|log|tmp|bak|pyc|zip|7z|rar)$', re.I)
SECRET = re.compile(
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----|github_pat_[\w]{20,}|gh[pousr]_\w{20,}|'
    r'sk-[\w-]{20,}|AKIA[A-Z0-9]{16}|'
    r'(?:password|token|api[_-]?key|secret)\s*[:=]\s*["\x27]?[\w./+=-]{12,}', re.I)


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def check_file(root, name):
    path = root / name
    require(name and not Path(name).drive and not Path(name).is_absolute()
            and not any(c in name for c in '\\:\r\n\t')
            and all(p not in ('', '.', '..') for p in name.split('/'))
            and not BLOCKED.search(name), f'路径不允许自动同步 {name}')
    require(path.is_file() and not path.is_symlink()
            and path.resolve() == path, f'仅支持实际文件，不能删除或使用链接 {name}')
    size = path.stat().st_size
    if size > 50 * 1024**2:
        require(git(root, 'check-attr', 'filter', '--', name).endswith(': lfs'),
                f'大文件需先配置 LFS {name}')
    with path.open('rb') as f:
        if b'\0' not in f.read(8192):
            f.seek(0)
            tail = ''
            for block in iter(lambda: f.read(65536), b''):
                data = tail + block.decode('utf-8', errors='replace')
                require(not SECRET.search(data), f'疑似敏感信息 {name}')
                tail = data[-256:]


def check_remote(root):
    for opts in ([], ['--push']):
        require(git(root, 'remote', 'get-url', *opts, '--all', 'origin') == DEFAULT_REMOTE,
                'origin 必须只指向指定的 GitHub 仓库')
    require(git(root, 'config', '--default=false', '--bool', 'remote.origin.mirror')
            == 'false', '禁止镜像推送')


def remote_head(root, ref):
    line = git(root, 'ls-remote', '--refs', 'origin', ref)
    return line.split()[0] if line else None


def check_base(root, branch, base):
    require(git(root, 'symbolic-ref', '--short', 'HEAD') == branch
            and git(root, 'rev-parse', 'HEAD') == base, '分支或 HEAD 有变化')
    require(not git(root, 'diff', '--cached', '--name-only'), '已有暂存内容')
    require(not any(git_path(root, x).exists() for x in
                    ('MERGE_HEAD', 'rebase-merge', 'rebase-apply', 'CHERRY_PICK_HEAD',
                     'REVERT_HEAD', 'sequencer', 'index.lock', 'BISECT_START')),
            '存在未完成的 Git 操作')
    check_remote(root)
    ref = 'refs/heads/' + branch
    tip = remote_head(root, ref)
    if not tip and branch != 'main':
        ref = 'refs/heads/main'
    git(root, 'fetch', '--no-tags', 'origin', ref)
    require(git(root, 'rev-parse', 'FETCH_HEAD') == base,
            '本地与远端起点不同，暂停并检查未同步提交')
    return tip


@contextmanager
def isolated_index(root):
    with tempfile.TemporaryDirectory() as d:
        os.environ['GIT_INDEX_FILE'] = str(Path(d) / 'index')
        try:
            git(root, 'read-tree', 'HEAD')
            yield
        finally:
            del os.environ['GIT_INDEX_FILE']


def stage(root, files):
    git(root, '--literal-pathspecs', 'add', '--', *files)
    changed = git(root, 'diff', '--cached', '--no-renames', '--name-only', '-z')
    require(changed and set(changed.rstrip('\0').split('\0')) == set(files),
            '实际改动与文件清单不一致')
    git(root, 'diff', '--cached', '--check')
    return git(root, 'write-tree')


def publish(root, args):
    require('GIT_INDEX_FILE' not in os.environ and
            Path(git(root, 'rev-parse', '--show-toplevel')).resolve() == root,
            '请在项目根目录使用正常 Git 环境')
    with git_path(root, 'multi-device-sync.lock').open('x') as lock:
        try:
            return run_locked(root, args)
        finally:
            lock.close()
            Path(lock.name).unlink(missing_ok=True)


def run_locked(root, args):
    branch, base = args.branch, args.base
    require(args.message.strip() and '\n' not in args.message
            and not SECRET.search(args.message), '请检查提交说明')
    tip = check_base(root, branch, base)
    git(root, 'lfs', 'version')
    for name in args.files:
        check_file(root, name)
    with isolated_index(root):
        tree = stage(root, args.files)
        print(git(root, '-c', 'core.quotePath=false', 'diff', '--cached', '--stat'))
    if not args.approved_tree:
        print(f'预览完成，尚未提交。tree={tree}')
        return
    require(tree == args.approved_tree and args.verified_public, '内容变化或未完成公开审查和验收')
    require(check_base(root, branch, base) == tip, '远端有变化')
    require(stage(root, args.files) == tree, '暂存内容变化，暂停')
    git(root, 'commit', '-m', args.message)
    head = git(root, 'rev-parse', 'HEAD')
    print(f'本地已提交 {head}')
    require(git(root, 'show', '-s', '--format=%T %P', head) == f'{tree} {base}'
            and git(root, 'symbolic-ref', '--short', 'HEAD') == branch,
            '提交与审查结果不符，未推送')
    git(root, 'lfs', 'fsck', head)
    ref = 'refs/heads/' + branch
    check_remote(root)
    require(remote_head(root, ref) == tip, '远端已变化，保留本地提交')
    git(root, '-c', 'push.followTags=false', 'push', 'origin', f'{head}:{ref}')
    print('推送命令已完成，正在核对远端')
    git(root, 'fetch', '--no-tags', 'origin', ref)
    require(remote_head(root, ref) == head == git(root, 'rev-parse', 'HEAD')
            and git(root, 'rev-list', '--left-right', '--count', 'HEAD...FETCH_HEAD')
            .split() == ['0', '0'], '远端校验未通过')
    print(f'远端已核实 {branch} {head}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--branch', required=True)
    parser.add_argument('--base', required=True)
    parser.add_argument('-m', '--message', required=True)
    parser.add_argument('--approved-tree')
    parser.add_argument('--verified-public', action='store_true')
    parser.add_argument('files', nargs='+')
    try:
        publish(Path.cwd().resolve(), parser.parse_args())
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f'同步暂停，请检查本地与远端状态。{exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
