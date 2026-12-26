"""Calendar Curator release version. Increase this version to release from main."""
import argparse
import re

__version__ = "1.0.5"


def version_key(version):
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:[.](?:0|[1-9][0-9]*)){2}", version):
        raise ValueError("Version must be major.minor.patch")
    return tuple(map(int, version.split(".")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-tag", help="Require a matching release tag")
    args = parser.parse_args()
    try:
        version_key(__version__)
    except ValueError as exc:
        parser.error(str(exc))
    if args.check_tag is not None and args.check_tag != "v" + __version__:
        parser.error(f"Tag {args.check_tag!r} does not match v{__version__}")
    print(__version__)


if __name__ == "__main__":
    main()
