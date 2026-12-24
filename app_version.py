"""Calendar Curator release version. Update this before tagging a release."""
import argparse
import re

__version__ = "1.0.1"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-tag", help="Require a matching release tag")
    args = parser.parse_args()
    if not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", __version__):
        parser.error("Version must be major.minor.patch")
    if args.check_tag is not None and args.check_tag != "v" + __version__:
        parser.error(f"Tag {args.check_tag!r} does not match v{__version__}")
    print(__version__)


if __name__ == "__main__":
    main()
