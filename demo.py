"""用原来的打卡与日历逻辑生成独立预览，不读写正式记录。"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))
from storage import create_period, empty_data, upsert_record
from render import render_period_html

period = create_period(empty_data(), "星图练习", "2030-01-07", "2030-01-13", "2030-01-12")
upsert_record(period, "2030-01-08", 1.5, "green", "画完第一张星图")
page = Path(__file__).with_name("demo.html")
page.write_text(render_period_html(period), encoding="utf-8")
print(page.name)
