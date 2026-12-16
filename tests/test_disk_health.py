#!/usr/bin/env python3
"""tests/test_disk_health.py — disk_health 的盘识别回归。

钉住三件事：
  1. 数据盘按 /vol1 挂载关系识别，不写死 sdb..sdg（换卡后盘符会重排）；
  2. /vol1 没挂载时按「非系统盘 + LVM2_member 分区」兜底；盘拔光时数据盘为空；
  3. 跨快照比较按序列号认盘，不按 sdX 名字。
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from tools import disk_health as dh  # noqa: E402

ok = 0
fail = 0


def chk(cond, msg):
    global ok, fail
    if cond:
        ok += 1
        print(f'  ok  {msg}')
    else:
        fail += 1
        print(f'FAIL  {msg}')


def part(name, fstype=None, mountpoint=None, children=None):
    return {'name': name, 'type': 'part', 'fstype': fstype,
            'mountpoint': mountpoint, 'children': children or []}


def disk(name, children):
    return {'name': name, 'type': 'disk', 'children': children}


def lvm(name, mount=None):
    return {'name': name, 'type': 'lvm', 'mountpoint': mount}


SYS = disk('sdb', [
    part('sdb1', 'vfat', '/boot/efi'),
    part('sdb2', 'ext4', '/'),
    part('sdb3', 'linux_raid_member', None, [
        {'name': 'md0', 'type': 'raid1', 'children': [lvm('trim_sys-0', '/vol2')]},
    ]),
])


def data_disk(name, mount='/vol1'):
    return disk(name, [part(name + '1', 'LVM2_member', None, [lvm('trim_data-0', mount)])])


def main():
    devs = [data_disk('sda'), SYS, data_disk('sdc'), data_disk('sdd')]
    sysd, datad = dh._collect_disks(devs)
    chk(sysd == ['sdb'], f'系统盘按 / 识别：{sysd}')
    chk(datad == ['sda', 'sdc', 'sdd'], f'数据盘按 /vol1 识别，不认盘符：{datad}')

    unmounted = [data_disk('sda', None), SYS, data_disk('sdc', None)]
    sysd, datad = dh._collect_disks(unmounted)
    chk(sysd == ['sdb'] and datad == ['sda', 'sdc'],
        f'/vol1 未挂载时用 LVM2_member 兜底：{datad}')

    sysd, datad = dh._collect_disks([SYS])
    chk(sysd == ['sdb'] and datad == [], '盘拔光时只剩系统盘，数据盘为空')

    prev = {'disks': {
        'sdg': {'serial': 'AY2077896', 'icrc': 5065},
        'sdd': {'serial': 'AY2077887', 'icrc': 25},
    }}
    chk(dh._prev_icrc(prev, {'name': 'sdd', 'serial': 'AY2077896', 'icrc': 5071}) == 5065,
        '换卡后 sdg→sdd，按序列号仍对回原来的盘')
    chk(dh._prev_icrc(prev, {'serial': 'NEW', 'icrc': 0}) is None,
        '新盘没有旧基线，不拿别人的数比较')
    chk(dh._prev_icrc({'disks': {'sda': {'icrc': 0}}}, {'serial': 'AY2077896'}) is None,
        '旧格式快照没有序列号，不按设备名乱比')

    print(f'\n{ok} 通过 / {fail} 失败')
    print('== DISK_HEALTH: OK ==' if fail == 0 else '== DISK_HEALTH: FAIL ==')
    return 1 if fail else 0


if __name__ == '__main__':
    sys.exit(main())
