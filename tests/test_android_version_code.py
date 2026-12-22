"""Android принимает обновление только с большим versionCode. 03.12: в 0.7.0/0.8.0 номер был сброшен до 1–2,
и APK не ставился поверх выпущенной 0.6.0 (versionCode 41). Номер никогда не опускается ниже выпущенного."""
import re
from pathlib import Path

RELEASED_MAX = 45  # 0.9.0


def test_version_code_never_goes_below_a_released_build():
    text = (Path(__file__).resolve().parents[1] / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    code = int(re.search(r"versionCode\s*=\s*(\d+)", text).group(1))
    assert code > RELEASED_MAX, f"versionCode {code} <= {RELEASED_MAX}: Android откажется ставить поверх выпущенной сборки"
