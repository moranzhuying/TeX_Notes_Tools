"""只读子进程探针，验证面板可以传递含空格的 Unicode 参数并捕获输出。"""

import sys


def main():
    if sys.argv[1:] != ["探针 参数"]:
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    print("panel-probe-ok: " + sys.argv[1])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
