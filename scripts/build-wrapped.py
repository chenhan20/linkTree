#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build-wrapped.py —— 年度回顧（Wrapped 風）的資料 → data/wrapped-<year>.json

wrapped.html 只讀這份 json，不自己算。數字全部從現有資料推：
  - data/fit/_activities.json   intervals 活動清單（次數、時數、距離、爬升、熱量、時段、星期）
  - data/fit/_wellness.json     CTL（有未來日推算值，一律切到今天為止）
  - data/strava.json segments   ITT 成績（年度最常爬的坡、今年最佳 vs 生涯最佳）

年底（12/31）重跑一次就是最終版；年中跑是「到今天為止」，頁面會標截止日。
Rouvy 自己上傳的那份不在 intervals 清單裡，所以不會重複算。

用法：
  python3 scripts/build-wrapped.py            # 今年
  python3 scripts/build-wrapped.py --year 2026
"""
import argparse
import json
import os
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ACTS = os.path.join(ROOT, "data", "fit", "_activities.json")
WELL = os.path.join(ROOT, "data", "fit", "_wellness.json")
STRAVA = os.path.join(ROOT, "data", "strava.json")

RIDE = {"Ride", "VirtualRide", "GravelRide", "MountainBikeRide", "EBikeRide"}
RUN = {"Run", "VirtualRun", "TrailRun"}
SWIM = {"Swim", "OpenWaterSwim"}
LIFT = {"WeightTraining", "Workout", "Crossfit"}

# 他的爬坡路段（全段，不含 1/4、上半這類子段；河濱平路不算「爬坡」）
CLIMBS = [
    ("中社路ITT", "中社路"),
    ("劍南路（北安側）ITT", "劍南路 北安側"),
    ("劍中劍ITT", "劍中劍"),
    ("劍南路（至善側）ITT", "劍南路 至善側"),
    ("露營場接風櫃嘴 全段", "露營場接風櫃嘴"),
    ("風櫃嘴ITT", "風櫃嘴"),
    ("碧山露營場ITT", "碧山露營場"),
    ("南深路ITT", "南深路"),
]

TAIPEI101_M = 508
EVEREST_M = 8849
CHICKEN_KCAL = 600       # 一塊大雞排約 600 kcal
WEEKDAY = "一二三四五六日"


def mmss(sec):
    sec = int(round(sec))
    h, r = divmod(sec, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=date.today().year)
    year = ap.parse_args().year
    today = date.today()
    end = min(today, date(year, 12, 31))
    y = str(year)

    acts = json.load(open(ACTS, encoding="utf-8"))
    acts = list(acts.values()) if isinstance(acts, dict) else acts
    acts = [a for a in acts if a.get("start_date_local", "").startswith(y)]
    acts.sort(key=lambda a: a["start_date_local"])
    for a in acts:
        a["_dt"] = datetime.strptime(a["start_date_local"][:19], "%Y-%m-%dT%H:%M:%S")

    rides = [a for a in acts if a["type"] in RIDE]
    outdoor = [a for a in rides if a["type"] != "VirtualRide"]

    hours = sum((a.get("moving_time") or 0) for a in acts) / 3600
    ride_km = sum((a.get("distance") or 0) for a in rides) / 1000
    elev = sum((a.get("total_elevation_gain") or 0) for a in outdoor)
    kcal = sum((a.get("calories") or 0) for a in acts)

    # 活躍日、連續、最長空窗
    days = sorted({a["_dt"].date() for a in acts})
    streak = best_streak = 1
    streak_end = days[0]
    gap_best = (0, None, None)
    for p, d in zip(days, days[1:]):
        diff = (d - p).days
        if diff == 1:
            streak += 1
            if streak > best_streak:
                best_streak, streak_end = streak, d
        else:
            streak = 1
        if diff - 1 > gap_best[0]:
            gap_best = (diff - 1, p, d)
    # 今天這段空窗也要算進去
    if (end - days[-1]).days > gap_best[0]:
        gap_best = ((end - days[-1]).days, days[-1], None)

    # 時段：騎乘的出門時間
    hour_c = Counter(a["_dt"].hour for a in rides)
    top_hour, top_hour_n = hour_c.most_common(1)[0]
    earliest = min(rides, key=lambda a: a["_dt"].hour * 60 + a["_dt"].minute)
    before7 = sum(1 for a in rides if a["_dt"].hour < 7)
    hour_hist = [hour_c.get(h, 0) for h in range(24)]

    wd_c = Counter(a["_dt"].weekday() for a in rides)
    top_wd, top_wd_n = wd_c.most_common(1)[0]

    longest = max(rides, key=lambda a: a.get("distance") or 0)
    biggest_climb = max(outdoor, key=lambda a: a.get("total_elevation_gain") or 0)

    # 月時數
    month_h = [0.0] * 12
    for a in acts:
        month_h[a["_dt"].month - 1] += (a.get("moving_time") or 0) / 3600
    month_h = [round(h, 1) for h in month_h]
    peak_m = max(range(12), key=lambda i: month_h[i])

    # CTL（切到今天）
    well = json.load(open(WELL, encoding="utf-8"))
    ctl = [(d, v["ctl"]) for d, v in sorted(well.items())
           if d.startswith(y) and d <= end.isoformat() and v.get("ctl") is not None]
    ctl_max = max(ctl, key=lambda x: x[1])
    ctl_min = min(ctl, key=lambda x: x[1])
    ctl_series = [round(v, 1) for d, v in ctl[::7]]

    # 爬坡排行
    segs = {s["name"]: s for s in json.load(open(STRAVA, encoding="utf-8"))["segments"]}
    climbs = []
    for key, label in CLIMBS:
        s = segs.get(key)
        if not s:
            continue
        effs = [e for e in s.get("efforts", []) if e.get("elapsed_sec")]
        this = [e for e in effs if str(e.get("date", "")).startswith(y)]
        if not this:
            continue
        best = min(this, key=lambda e: e["elapsed_sec"])
        pr = min(effs, key=lambda e: e["elapsed_sec"])
        climbs.append({
            "name": label, "count": len(this),
            "best": mmss(best["elapsed_sec"]), "best_date": best.get("date", "")[:10],
            "pr": mmss(pr["elapsed_sec"]), "pr_year": str(pr.get("date", ""))[:4],
            "best_is_pr": best["elapsed_sec"] <= pr["elapsed_sec"],
        })
    climbs.sort(key=lambda c: -c["count"])
    climbs = climbs[:5]

    by_type = Counter(a["type"] for a in acts)
    cross = {
        "lift": sum(by_type[t] for t in LIFT),
        "run": sum(by_type[t] for t in RUN),
        "swim": sum(by_type[t] for t in SWIM),
        "hike": by_type.get("Hike", 0),
        "indoor_ride": by_type.get("VirtualRide", 0),
        "outdoor_ride": len(outdoor),
    }

    # 「年度之最」：今年最滿意的那一趟（12/3 冷水坑；他自己說的，不是演算法挑的）
    moment = None
    for a in outdoor:
        if a["start_date_local"].startswith(f"{y}-12-03"):
            moment = {
                "date": "12/03", "title": "冷水坑",
                "km": round((a.get("distance") or 0) / 1000, 1),
                "elev": round(a.get("total_elevation_gain") or 0),
                "climb_from": 26, "climb_to": 735, "climb_min": 88, "stops": 2,
                "ctl": round(next((v for d, v in ctl if d == f"{y}-12-02"), 14.0), 1),  # 出門那天早上＝前一天收盤
                "quote": "我以為我做不到",
                "profile": [],
            }
            # 海拔剖面：build-recent-from-intervals 補進 strava.json 的 route_stream（第 5 欄是海拔）
            for r in json.load(open(STRAVA, encoding="utf-8")).get("recent_rides", []):
                if r.get("date") == f"{y}-12-03" and r.get("route_stream"):
                    moment["profile"] = [p[4] for p in r["route_stream"] if p[4] is not None]
                    break

    # 騎士人格：用他自己的分布去對號入座，不是星座
    early_share = before7 / len(rides)
    m_per_km = elev / max(1, sum((a.get("distance") or 0) for a in outdoor) / 1000)
    if early_share >= 0.3 and m_per_km >= 10:
        persona = {"name": "天亮前的爬坡怪", "en": "THE DAWN CLIMBER",
                   "lines": [f"{round(early_share*100)}% 的騎乘在 7 點前出門",
                             f"每騎 1 公里爬 {m_per_km:.0f} 公尺",
                             f"最常去的地方是{climbs[0]['name'] if climbs else '山上'}"]}
    elif m_per_km >= 10:
        persona = {"name": "坡道收藏家", "en": "THE HILL HOARDER", "lines": []}
    else:
        persona = {"name": "河濱巡航艦", "en": "THE RIVER CRUISER", "lines": []}

    out = {
        "year": year,
        "through": end.isoformat(),
        "generated": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "totals": {
            "activities": len(acts), "active_days": len(days),
            "hours": round(hours), "minutes": round(hours * 60),
            "ride_km": round(ride_km), "rides": len(rides),
            "elev_m": round(elev), "taipei101": round(elev / TAIPEI101_M),
            "everest": round(elev / EVEREST_M, 1),
            "kcal": round(kcal), "chicken": round(kcal / CHICKEN_KCAL),
        },
        "streak": {"best": best_streak, "end": streak_end.isoformat()},
        "gap": {"days": gap_best[0],
                "from": gap_best[1].isoformat() if gap_best[1] else None,
                "to": gap_best[2].isoformat() if gap_best[2] else None},
        "clock": {"top_hour": top_hour, "top_hour_n": top_hour_n,
                  "earliest": earliest["_dt"].strftime("%H:%M"),
                  "earliest_date": earliest["_dt"].strftime("%m/%d"),
                  "before7": before7, "hist": hour_hist},
        "weekday": {"top": WEEKDAY[top_wd], "top_n": top_wd_n,
                    "hist": [wd_c.get(i, 0) for i in range(7)]},
        "longest": {"date": longest["_dt"].strftime("%m/%d"),
                    "km": round((longest.get("distance") or 0) / 1000),
                    "hours": round((longest.get("moving_time") or 0) / 3600, 1),
                    "elev": round(longest.get("total_elevation_gain") or 0)},
        "biggest_climb_day": {"date": biggest_climb["_dt"].strftime("%m/%d"),
                              "elev": round(biggest_climb.get("total_elevation_gain") or 0)},
        "months": {"hours": month_h, "peak": peak_m + 1, "peak_h": month_h[peak_m]},
        "ctl": {"max": round(ctl_max[1], 1), "max_date": ctl_max[0],
                "min": round(ctl_min[1], 1), "min_date": ctl_min[0], "series": ctl_series},
        "climbs": climbs,
        "cross": cross,
        "moment": moment,
        "persona": persona,
    }
    path = os.path.join(ROOT, "data", f"wrapped-{year}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    t = out["totals"]
    print(f"✅ {os.path.relpath(path, ROOT)}：{t['activities']} 次、{t['hours']} 小時、"
          f"{t['ride_km']} km、爬升 {t['elev_m']} m（到 {end}）")


if __name__ == "__main__":
    main()
