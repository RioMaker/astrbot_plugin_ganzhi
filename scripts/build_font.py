"""Subset OFL Noto CJK fonts (static or variable-weight) to the plugin's display vocabulary."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from lunar_python.util import LunarUtil

ROOT = Path(__file__).resolve().parents[1]
FONTS_DIR = ROOT / "assets" / "fonts"

DEFAULT_SERIF_SOURCES = (
    Path(r"C:\Windows\Fonts\NotoSerifSC-VF.ttf"),
    Path("/usr/share/fonts/truetype/noto/NotoSerifSC-VF.ttf"),
)
DEFAULT_SANS_SOURCES = (
    Path(r"C:\Windows\Fonts\NotoSansSC-VF.ttf"),
    Path("/usr/share/fonts/truetype/noto/NotoSansSC-VF.ttf"),
)

EXTRA_VOCABULARY = (
    "闰正冬腊月初十廿卅一二三四五六七八九零〇年月日时岁男乾女坤"
    "甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥"
    "长生沐浴冠带临官帝旺衰病死墓绝胎养"
    "比肩劫财食神伤官偏财正财七杀正官偏印正印日主"
    "▲▼·—–「」『』（）/+-|%·:：、。，；！？★→←↔"
)


def _find_default_source(candidates: tuple[Path, ...]) -> Path | None:
    for p in candidates:
        if p.is_file():
            return p
    return None


def collect_vocabulary(root: Path = ROOT) -> str:
    """Collect the finite character set across source files, LunarUtil.NAYIN, and Bazi symbols."""
    chars: set[str] = {chr(x) for x in range(32, 127)}
    chars.update(EXTRA_VOCABULARY)
    for nayin in LunarUtil.NAYIN.values():
        chars.update(nayin)

    for path in root.rglob("*"):
        rel_parts = path.relative_to(root).parts
        if any(part.startswith(".") or part == "__pycache__" for part in rel_parts):
            continue
        if path.is_file() and path.suffix in {".py", ".json", ".md"}:
            chars.update(path.read_text(encoding="utf-8"))

    return "".join(sorted(chars))


def _rename_font(font: TTFont, family_name: str):
    for name in font["name"].names:
        if name.nameID in (1, 3, 4, 6, 16):
            try:
                name.string = family_name.encode(name.getEncoding())
            except Exception:
                name.string = family_name.encode("utf-16-be")
    if "CFF " in font:
        cff = font["CFF "].cff
        cff.fontNames = [family_name]
        cff.topDictIndex[0].FullName = family_name
        cff.topDictIndex[0].FamilyName = family_name


def subset_font(
    source: Path,
    dest: Path,
    family_name: str,
    text: str,
    *,
    preserve_variable: bool = False,
) -> dict:
    """Subset a static or variable-weight OTF/TTF font and return provenance metadata."""
    font = TTFont(source)
    options = subset.Options()
    options.name_legacy = True
    options.name_languages = [0x409]
    if preserve_variable:
        options.layout_features = ["*"]
        options.name_IDs = ["*"]
    else:
        options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14, 16, 17]

    sub = subset.Subsetter(options=options)
    sub.populate(text=text)
    sub.subset(font)
    _rename_font(font, family_name)

    dest.parent.mkdir(parents=True, exist_ok=True)
    font.save(dest)
    return {
        "source_file": source.name,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "output_sha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
        "output_bytes": dest.stat().st_size,
        "license": "SIL Open Font License 1.1; see LICENSE.txt",
        "modification": (
            f"Subset of display vocabulary{' (wght variable axis preserved)' if preserve_variable else ''}, "
            f"renamed {family_name}; original font copyright retained in font metadata."
        ),
    }


def _load_provenance(prov_path: Path) -> dict:
    if prov_path.is_file():
        try:
            return json.loads(prov_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, default=None, help="Static source font to build GanzhiSans.otf"
    )
    parser.add_argument(
        "--serif-source", type=Path, default=None, help="Variable serif font to build BaziSerif.ttf"
    )
    parser.add_argument(
        "--sans-source", type=Path, default=None, help="Variable sans font to build BaziSans.ttf"
    )
    args = parser.parse_args()

    text = collect_vocabulary(ROOT)
    prov_path = FONTS_DIR / "provenance.json"
    info = _load_provenance(prov_path)
    fonts_meta = info.get("fonts", {}) if isinstance(info.get("fonts"), dict) else {}

    built_any = False

    if args.source is not None:
        dest = FONTS_DIR / "GanzhiSans.otf"
        meta = subset_font(args.source, dest, "GanzhiSans", text, preserve_variable=False)
        info.update(
            {
                "source": "https://github.com/notofonts/noto-cjk/blob/main/Sans/OTF/SimplifiedChinese/NotoSansCJKsc-Regular.otf",
                "source_sha256": meta["source_sha256"],
                "output_sha256": meta["output_sha256"],
                "output_bytes": meta["output_bytes"],
                "license": meta["license"],
                "modification": meta["modification"],
            }
        )
        fonts_meta["GanzhiSans.otf"] = {
            "source": info["source"],
            **meta,
        }
        print(f"Font GanzhiSans.otf: {dest.stat().st_size} bytes")
        built_any = True

    serif_src = args.serif_source or (
        None if args.source is not None else _find_default_source(DEFAULT_SERIF_SOURCES)
    )
    sans_src = args.sans_source or (
        None if args.source is not None else _find_default_source(DEFAULT_SANS_SOURCES)
    )

    if serif_src is not None:
        dest = FONTS_DIR / "BaziSerif.ttf"
        meta = subset_font(serif_src, dest, "BaziSerif", text, preserve_variable=True)
        fonts_meta["BaziSerif.ttf"] = {
            "source": "https://github.com/notofonts/noto-cjk/tree/main/Serif/Variable/TTF",
            **meta,
        }
        print(f"Font BaziSerif.ttf: {dest.stat().st_size} bytes")
        built_any = True

    if sans_src is not None:
        dest = FONTS_DIR / "BaziSans.ttf"
        meta = subset_font(sans_src, dest, "BaziSans", text, preserve_variable=True)
        fonts_meta["BaziSans.ttf"] = {
            "source": "https://github.com/notofonts/noto-cjk/tree/main/Sans/Variable/TTF",
            **meta,
        }
        print(f"Font BaziSans.ttf: {dest.stat().st_size} bytes")
        built_any = True

    if not built_any:
        raise SystemExit(
            "No font sources found. Pass --source, --serif-source, and/or --sans-source."
        )

    info["fonts"] = fonts_meta
    prov_path.parent.mkdir(parents=True, exist_ok=True)
    prov_path.write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
