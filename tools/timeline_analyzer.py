#!/usr/bin/env python3
"""
timeline_analyzer.py — timeline CSV 分析工具

用途：分析 verifier 产出的时间线 CSV（含 DO/AO 通道序列），
支持状态变化事件表、统计摘要、两个 CSV 对比。

CSV 格式（verifier/sim_output/timeline_*.csv）：
    tick,time_us,do1_0,...,do1_15,do2_0,...,do2_7,ao_0,...,ao_7

DO 通道命名：do1_X (X=0..15) + do2_X (X=0..7)，共 24 路
AO 通道命名：ao_X (X=0..7)，共 8 路

用法示例：
    # 查看指定通道的状态变化事件
    python tools/timeline_analyzer.py sim_output/timeline_t3.csv --channels 0,5,7

    # 仅关注 DO 通道
    python tools/timeline_analyzer.py sim_output/timeline_t3.csv --kind DO --channels 0,1,2

    # 仅关注 AO 通道
    python tools/timeline_analyzer.py sim_output/timeline_t3.csv --kind AO --channels 0,1

    # 统计摘要
    python tools/timeline_analyzer.py sim_output/timeline_t3.csv --summary

    # 统计摘要 + 指定通道
    python tools/timeline_analyzer.py sim_output/timeline_t3.csv --summary --channels 0,1

    # 对比两个 CSV
    python tools/timeline_analyzer.py sim_output/timeline_t3.csv --diff sim_output/timeline_new.csv
"""

import argparse
import csv
import sys
from collections import defaultdict


# ──────────────────────────── 通道映射 ────────────────────────────

def _parse_csv_header(header_line: str) -> dict:
    """解析 CSV 头部，返回 {列名: 索引} 字典。"""
    return {col.strip(): i for i, col in enumerate(header_line.split(','))}


def _channel_to_colnames(kind: str, channel_idx: int) -> list:
    """将逻辑通道号映射到 CSV 列名。

    - kind='DO': 先匹配 do1_X（X=0..15，编号0-15），再匹配 do2_X（X=0..7，编号16-23）
    - kind='AO': 匹配 ao_X（X=0..7，编号0-7）
    """
    if kind == 'DO':
        if 0 <= channel_idx <= 15:
            return [f'do1_{channel_idx}']
        elif 16 <= channel_idx <= 23:
            return [f'do2_{channel_idx - 16}']
        else:
            return []
    elif kind == 'AO':
        if 0 <= channel_idx <= 7:
            return [f'ao_{channel_idx}']
        else:
            return []
    return []


def _get_kind_from_col(colname: str) -> str:
    """从列名推断类型。"""
    if colname.startswith('do'):
        return 'DO'
    elif colname.startswith('ao'):
        return 'AO'
    return ''


def _all_channels_for_kind(kind: str) -> list:
    """返回某 kind 下所有通道编号列表。"""
    if kind == 'DO':
        return list(range(0, 24))  # 0-15 来自 do1, 16-23 来自 do2
    elif kind == 'AO':
        return list(range(0, 8))
    return []


def _get_all_column_names(header: dict) -> tuple:
    """返回 (tick_idx, time_idx, do_colnames, ao_colnames)。"""
    do_cols = sorted([c for c in header if c.startswith('do1_') or c.startswith('do2_')])
    ao_cols = sorted([c for c in header if c.startswith('ao_')])
    tick_idx = header.get('tick', 0)
    time_idx = header.get('time_us', 1)
    return tick_idx, time_idx, do_cols, ao_cols


# ──────────────────────────── 功能函数 ────────────────────────────

def print_events(csv_path: str, channels=None, kind=None):
    """打印指定通道的状态变化事件表（逐行流式处理）。"""
    with open(csv_path, 'r', encoding='utf-8-sig') as f:
        header_line = f.readline()
        header = _parse_csv_header(header_line)
        tick_idx, time_idx, do_cols, ao_cols = _get_all_column_names(header)

        # 确定要分析的列
        target_cols = []
        all_do_map = {}   # logical_idx -> colname
        all_ao_map = {}

        for i, cname in enumerate(do_cols):
            if cname.startswith('do1_'):
                ch = int(cname[4:])
            else:
                ch = int(cname[4:]) + 16
            all_do_map[ch] = {'col': cname, 'pos': header[cname]}

        for i, cname in enumerate(ao_cols):
            ch = int(cname[3:])
            all_ao_map[ch] = {'col': cname, 'pos': header[cname]}

        # 过滤目标通道
        if kind is None:
            # 不过滤 kind，分析所有用户指定的通道
            if channels is not None:
                sel = [(ch, all_do_map.get(ch), all_ao_map.get(ch))
                       for ch in channels if ch in all_do_map or ch in all_ao_map]
            else:
                # 默认分析所有有变化的通道
                sel = [(ch, info) for ch, info in all_do_map.items()] + \
                      [(ch, info) for ch, info in all_ao_map.items()]
        elif kind == 'DO':
            if channels:
                sel = [(ch, all_do_map.get(ch)) for ch in channels
                       if ch in all_do_map]
            else:
                sel = list(all_do_map.items())
        elif kind == 'AO':
            if channels:
                sel = [(ch, all_ao_map.get(ch)) for ch in channels
                       if ch in all_ao_map]
            else:
                sel = list(all_ao_map.items())
        else:
            print(f"错误: 未知 kind='{kind}'")
            return

        # 去重并按通道号排序
        seen = set()
        sel_clean = []
        for item in sel:
            ch = item[0]
            if ch not in seen:
                seen.add(ch)
                sel_clean.append(item)
        sel_clean.sort(key=lambda x: x[0])

        if not sel_clean:
            print("未找到匹配的通道。")
            return

        print(f"{'-'*70}")
        print(f"状态变化事件表: {csv_path}")
        if channels:
            print(f"  通道: {sorted(channels)}")
        if kind:
            print(f"  类型: {kind}")
        print(f"{'-'*70}")
        print(f"{'Tick':>8} {'Time(us)':>12} {'Ch':>4} {'Type':>4} {'Prev':>6} {'New':>8} {'Diff'}")
        print('-' * 70)

        reader = csv.reader(f)
        prev_values = {}  # (kind, ch) -> value
        event_count = 0

        for row_num, row in enumerate(reader, start=2):
            tick_val = row[tick_idx] if len(row) > tick_idx else '?'
            time_val = row[time_idx] if len(row) > time_idx else '?'

            for ch, info in sel_clean:
                pos = info['pos']
                if pos >= len(row):
                    continue
                val_str = row[pos].strip()
                try:
                    val_float = float(val_str)
                except ValueError:
                    continue

                # DO: 二值比较；AO: 浮点比较
                key = ('DO' if ch < 24 else 'AO', ch)
                if key not in prev_values:
                    prev_values[key] = val_float
                    continue

                old = prev_values[key]
                # 容差判断
                if abs(old - val_float) > 1e-9:
                    ch_type = 'DO' if ch < 24 else 'AO'
                    evt = "[UP]" if val_float > old else "[DN]"
                    print(f"{tick_val:>8} {time_val:>12} {ch:>4} {ch_type:>4} "
                          f"{old:>6.3g} {val_float:>8.3g} {evt}")
                    event_count += 1
                    prev_values[key] = val_float

        print(f"\n总计 {event_count} 个状态变化事件。")


def print_summary(csv_path: str, channels=None):
    """统计每个通道的摘要信息（流式处理）。"""
    with open(csv_path, 'r', encoding='utf-8-sig') as f:
        header_line = f.readline()
        header = _parse_csv_header(header_line)
        tick_idx, time_idx, do_cols, ao_cols = _get_all_column_names(header)

        # 收集所有通道数据
        all_do_map = {}
        for cname in do_cols:
            if cname.startswith('do1_'):
                ch = int(cname[4:])
            else:
                ch = int(cname[4:]) + 16
            all_do_map[ch] = header[cname]

        all_ao_map = {}
        for cname in ao_cols:
            ch = int(cname[3:])
            all_ao_map[ch] = header[cname]

        # 确定目标通道
        if channels:
            do_targets = {ch: all_do_map[ch] for ch in channels if ch in all_do_map}
            ao_targets = {ch: all_ao_map[ch] for ch in channels if ch in all_ao_map}
        else:
            do_targets = all_do_map
            ao_targets = all_ao_map

        # 累加器
        do_stats = {ch: {'count': 0, 'high_ticks': 0, 'change': 0, 'prev': None}
                     for ch in do_targets}
        ao_stats = {ch: {'count': 0, 'values': [], 'prev': None, 'change': 0}
                     for ch in ao_targets}

        reader = csv.reader(f)
        first_tick = None
        last_tick = None
        total_rows = 0

        for row in reader:
            total_rows += 1
            if first_tick is None:
                first_tick = row[tick_idx] if len(row) > tick_idx else 0
            last_tick = row[tick_idx] if len(row) > tick_idx else last_tick

            # DO stats
            for ch, col_pos in do_targets.items():
                if col_pos >= len(row):
                    continue
                val = 0
                try:
                    val = float(row[col_pos])
                except ValueError:
                    pass
                do_stats[ch]['count'] += 1
                do_stats[ch]['high_ticks'] += 1 if val >= 0.5 else 0
                if do_stats[ch]['prev'] is not None and abs(val - do_stats[ch]['prev']) > 0.5:
                    do_stats[ch]['change'] += 1
                do_stats[ch]['prev'] = val

            # AO stats
            for ch, col_pos in ao_targets.items():
                if col_pos >= len(row):
                    continue
                try:
                    val = float(row[col_pos])
                except ValueError:
                    continue
                ao_stats[ch]['count'] += 1
                ao_stats[ch]['values'].append(val)
                if ao_stats[ch]['prev'] is not None and abs(val - ao_stats[ch]['prev']) > 1e-9:
                    ao_stats[ch]['change'] += 1
                ao_stats[ch]['prev'] = val

        # 输出
        print(f"{'-'*80}")
        print(f"统计摘要: {csv_path}")
        print(f"  总行数: {total_rows}, Tick 范围: [{first_tick}, {last_tick}]")
        print(f"{'-'*80}")

        if do_targets:
            print("\n--- DO 通道 ---")
            print(f"{'Ch':>4} {'Type':>4} {'Ticks':>7} {'High%':>7} {'Changes':>8} {'Mean':>8} {'Min':>8} {'Max':>8}")
            print('-' * 60)
            for ch in sorted(do_targets.keys()):
                s = do_stats[ch]
                high_pct = s['high_ticks'] / max(s['count'], 1) * 100
                print(f"{ch:>4} {'DO':>4} {s['count']:>7} {high_pct:>6.1f}% {s['change']:>8} "
                      f"{'N/A':>8} {'N/A':>8} {'N/A':>8}")

        if ao_targets:
            print("\n--- AO 通道 ---")
            print(f"{'Ch':>4} {'Type':>4} {'Samples':>8} {'Changes':>8} {'Mean':>10} {'Min':>10} {'Max':>10}")
            print('-' * 60)
            for ch in sorted(ao_targets.keys()):
                vals = ao_stats[ch]['values']
                if vals:
                    mn = min(vals)
                    mx = max(vals)
                    mean = sum(vals) / len(vals)
                else:
                    mn = mx = mean = 0
                print(f"{ch:>4} {'AO':>4} {ao_stats[ch]['count']:>8} "
                      f"{ao_stats[ch]['change']:>8} {mean:>10.4f} {mn:>10.4f} {mx:>10.4f}")

        print(f"{'-'*80}")


def diff_csv(csv1: str, csv2: str, channels=None):
    """对比两个 CSV 的同一通道序列，找出第一个差异（流式处理）。"""
    def read_stream(path):
        """流式读取 CSV，yield (tick, col_dict_with_values)。"""
        with open(path, 'r', encoding='utf-8-sig') as f:
            header_line = f.readline()
            header = _parse_csv_header(header_line)
            tick_idx = header.get('tick', 0)
            time_idx = header.get('time_us', 1)

            all_do_map = {}
            for cname in header:
                if cname.startswith('do1_'):
                    all_do_map[int(cname[4:]) + 16] = header[cname]
                elif cname.startswith('do2_'):
                    all_do_map[int(cname[4:]) + 16] = header[cname]
                elif cname.startswith('ao_'):
                    all_do_map[int(cname[3:])] = header[cname]
                elif cname.startswith('do1_'):
                    all_do_map[int(cname[4:])] = header[cname]

            reader = csv.reader(f)
            for row in reader:
                tick = row[tick_idx] if len(row) > tick_idx else None
                values = {}
                for logical_ch, col_pos in all_do_map.items():
                    if col_pos < len(row):
                        try:
                            values[logical_ch] = float(row[col_pos])
                        except ValueError:
                            values[logical_ch] = None
                yield tick, values

    stream1 = read_stream(csv1)
    stream2 = read_stream(csv2)

    # 如果用户指定了通道子集，只检查这些通道
    target_set = None
    if channels:
        all_do_map = {}
        with open(csv1, 'r', encoding='utf-8-sig') as f:
            header = _parse_csv_header(f.readline())
            for cname in header:
                if cname.startswith('do1_'):
                    all_do_map[int(cname[4:])] = header[cname]
                elif cname.startswith('do2_'):
                    all_do_map[int(cname[4:]) + 16] = header[cname]
                elif cname.startswith('ao_'):
                    all_do_map[int(cname[3:])] = header[cname]
        target_set = set(ch for ch in channels if ch in all_do_map)

    print(f"{'-'*60}")
    print(f"CSV 对比: {csv1} vs {csv2}")
    if target_set:
        print(f"  检查通道: {sorted(target_set)}")
    print(f"{'-'*60}")

    rows_checked = 0
    found_diff = False

    for r1, r2 in zip(stream1, stream2):
        rows_checked += 1
        tick1, vals1 = r1
        tick2, vals2 = r2

        # tick 不匹配
        if tick1 != tick2:
            print(f"第 {rows_checked} 行发现差异:")
            print(f"  CSV1 tick={tick1}, CSV2 tick={tick2}")
            found_diff = True
            break

        # 通道值不匹配
        check_keys = target_set if target_set else set(vals1.keys())
        for ch in sorted(check_keys):
            v1 = vals1.get(ch)
            v2 = vals2.get(ch)
            if v1 is None or v2 is None:
                continue
            try:
                # DO 用整数比较，AO 用浮点容差
                if ch < 24:
                    if abs(v1 - v2) > 0.5:
                        print(f"第 {rows_checked} 行发现差异:")
                        print(f"  Tick={tick1}, Channel={ch}: CSV1={v1} vs CSV2={v2}")
                        found_diff = True
                        break
                else:
                    if abs(v1 - v2) > 1e-6:
                        print(f"第 {rows_checked} 行发现差异:")
                        print(f"  Tick={tick1}, Channel={ch}: CSV1={v1:.6f} vs CSV2={v2:.6f}")
                        found_diff = True
                        break
            except TypeError:
                if v1 != v2:
                    print(f"第 {rows_checked} 行发现差异:")
                    print(f"  Tick={tick1}, Channel={ch}: CSV1={v1!r} vs CSV2={v2!r}")
                    found_diff = True
                    break

        if found_diff:
            break

    if not found_diff:
        print(f"\n[OK] 前 {rows_checked} 行完全一致，无差异。")
    else:
        print(f"\n[FAIL] 在 {rows_checked} 行处发现第一个差异（见上方）。")


# ──────────────────────────── CLI ────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description='timeline CSV 分析工具 — 分析 DO/AO 时间线序列',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    parser.add_argument('csv', help='时间线 CSV 文件路径')
    parser.add_argument('--channels', type=int, nargs='+', default=None,
                        help='通道号列表（空格分隔，如 --channels 0 5 7）')
    parser.add_argument('--kind', choices=['DO', 'AO'], default=None,
                        help='按类型过滤：DO（数字量，通道 0-23）或 AO（模拟量，通道 0-7）')
    parser.add_argument('--summary', action='store_true',
                        help='输出各通道的统计摘要（变化次数、高电平占比等）')
    parser.add_argument('--diff', metavar='CSV2',
                        help='与另一个 CSV 对比，报告第一个差异')

    args = parser.parse_args()

    # 检查文件是否存在
    import os
    if not os.path.isfile(args.csv):
        print(f"错误: 文件不存在 — {args.csv}", file=sys.stderr)
        sys.exit(1)

    if args.diff:
        if not os.path.isfile(args.diff):
            print(f"错误: 文件不存在 — {args.diff}", file=sys.stderr)
            sys.exit(1)
        diff_csv(args.csv, args.diff, args.channels)
    elif args.summary:
        print_summary(args.csv, args.channels)
    else:
        print_events(args.csv, args.channels, args.kind)


if __name__ == '__main__':
    main()
