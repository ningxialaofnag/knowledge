#!/bin/sh
# extlib 定时采集 —— 一行 crontab（独立进程，不占 DSH 主进程）。
#
# 安装：crontab -e，粘入下面这一行即可。每 10 分钟调一次 --if-due，
# 到没到点由 data/extlib/state.json 的 schedule 决定，支持四种频率：
#   {"schedule": {"enabled": true, "freq": "weekly",  "weekday": 6, "hour": 1, "minute": 0}}
#   {"schedule": {"enabled": true, "freq": "daily",   "hour": 2, "minute": 30}}
#   {"schedule": {"enabled": true, "freq": "monthly", "monthday": 1, "hour": 3, "minute": 0}}
#   {"schedule": {"enabled": true, "freq": "interval","interval_hours": 12}}
# **时间由 data/extlib/state.json 的 schedule 控制，改页面即可，不用改这里。**
# 每个库还能单独设「只手动采集」（该库不跟定时跑）。
# weekday 用 Python 口径：0=周一 … 6=周日；缺省 6/1/0 即「每周日 01:00」。
#
# 仓库若不在 /vol2/@appdata/trim.openclaw/rag-stack，把 cd 后面的路径改成实际位置。
*/10 * * * * cd /vol2/@appdata/trim.openclaw/rag-stack && ./venv/bin/python -m extlib.collector --if-due --trigger cron >> logs/extlib_cron.log 2>&1
