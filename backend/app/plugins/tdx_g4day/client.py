"""通达信官网每日盘后增量包 (g4day) 读取与解析。

这是官网 HTTP 发布的 zip，与 TCP 私有协议的 tdxquant 插件是两条独立数据路。
包内每个市场一对文件：{market}{YYMMDD}.cod（150 字节/条代码表）+ .md1
（512 字节/块行情）。二进制布局来自公开的 tdx2db（MIT）格式说明，本模块按
项目自己的错误/单位/边界契约实现，不复用上游代码。

口径红线：
- 个股 volume 为「股」，项目日 K 契约是「手」，转换在 provider 边界完成；
- amount 为元，直接透传；close<=0 的通达信自编板块指数不是证券，跳过；
- 2022-05-06 起才有北交所文件；此后的包缺北交所文件按格式变化报错；
- 404 明确表示「非交易日 / 当日包未发布 / 超出官网保留范围」，不伪装空数据；
- 代码、序号、名称、价格任一异常都按文件残缺 fail-closed，不返回半张市场。
"""
from __future__ import annotations

import io
import math
import re
import struct
import zipfile
from dataclasses import dataclass
from datetime import date

import httpx

_PACKAGE_URL = "https://www.tdx.com.cn/products/data/data/g4day/{ymd}.zip"
_EARLIEST = date(2021, 8, 16)  # 更早的官网包实测已 404，不静默尝试
_BJ_FIRST = date(2022, 5, 6)
_MARKETS = ("sh", "sz", "bj")
_MIN_PRICED = {"sh": 10000, "sz": 3000, "bj": 50}
_CODE_RE = re.compile(r"[0-9]{6}\Z")
_SUFFIX = {"sh": ".SH", "sz": ".SZ", "bj": ".BJ"}


class TdxG4DayError(RuntimeError):
    """包内容或格式不符合契约，不能作为成功数据发布。"""


class TdxG4DayUnavailableError(ValueError):
    """该交易日没有包（非交易日、未发布或超出保留范围）。"""


@dataclass(frozen=True)
class PackageRow:
    symbol: str
    code: str
    name: str
    trade_date: date
    prev_close: float
    open: float
    high: float
    low: float
    close: float
    volume: int  # 股
    amount: float  # 元


def _file_names(market: str, tag: str) -> tuple[str, str]:
    """tag 为 YYMMDD（调用方已从 YYYYMMDD 截好）。"""
    return f"{market}{tag}.cod", f"{market}{tag}.md1"


def _decode_code(raw: bytes, market: str) -> str:
    try:
        code = raw.decode("ascii").rstrip("\x00 ")
    except UnicodeDecodeError as exc:
        raise TdxG4DayError(f"盘后包 {market} 代码表出现非 ASCII 代码: {raw!r}") from exc
    if not _CODE_RE.fullmatch(code):
        raise TdxG4DayError(f"盘后包 {market} 代码表出现非 6 位数字代码: {code!r}")
    return code


def _decode_name(raw: bytes, market: str, code: str) -> str:
    name = raw.split(b"\x00", 1)[0].strip()
    try:
        text = name.decode("gbk")
    except UnicodeDecodeError as exc:
        raise TdxG4DayError(f"盘后包 {market}{code} 名称不是 GBK 编码") from exc
    if not text:
        raise TdxG4DayError(f"盘后包 {market}{code} 有价格却没有名称")
    return text


def _unpack_quote(block: bytes, market: str, code: str) -> tuple[float, float, float, float, float, int, float]:
    if len(block) != 512:
        raise TdxG4DayError(f"盘后包 {market}{code} 行情块越界")
    prev_close = struct.unpack_from("<d", block, 4)[0]
    open_, high, low, close = struct.unpack_from("<4d", block, 12)
    volume = struct.unpack_from("<Q", block, 56)[0]
    amount = struct.unpack_from("<d", block, 72)[0]
    values = (prev_close, open_, high, low, close, amount)
    if not all(math.isfinite(v) for v in values):
        raise TdxG4DayError(f"盘后包 {market}{code} 行情块含非有限数值")
    return (*values[:5], volume, amount)


def parse_package(content: bytes, trade_date: date) -> list[PackageRow]:
    """把 zip 字节解析成逐证券原始行；任一市场残缺即抛错，不返回部分市场。"""
    if not content.startswith(b"PK"):
        raise TdxG4DayError("盘后包不是 zip 文件，可能是错误页")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            members = set(archive.namelist())
            return _parse_members(archive, members, trade_date)
    except (zipfile.BadZipFile, EOFError) as exc:
        raise TdxG4DayError(f"盘后包无法解压: {type(exc).__name__}: {exc}") from exc


def _parse_members(archive: zipfile.ZipFile, members: set[str], trade_date: date) -> list[PackageRow]:
    ymd = trade_date.strftime("%Y%m%d")
    rows: list[PackageRow] = []
    for market in _MARKETS:
        cod_name, md1_name = _file_names(market, ymd[2:])
        absent = cod_name not in members or md1_name not in members
        if market == "bj" and trade_date < _BJ_FIRST and absent:
            continue  # 该日官网尚未发布北交所文件；之后缺文件一律视为格式变更
        if absent:
            raise TdxG4DayError(f"盘后包缺少 {cod_name}/{md1_name}，格式可能已变")

        cod = archive.read(cod_name)
        md1 = archive.read(md1_name)
        cod_count, md1_count = len(cod) // 150, len(md1) // 512
        if len(cod) % 150 or len(md1) % 512 or cod_count != md1_count:
            raise TdxG4DayError(
                f"盘后包 {market} 代码表 {cod_count} 条 / 行情块 {md1_count} 块不匹配"
            )

        before = len(rows)
        seen_codes: set[str] = set()
        seen_seq: set[int] = set()
        for offset in range(0, len(cod), 150):
            record = cod[offset:offset + 150]
            code = _decode_code(record[:6], market)
            seq = struct.unpack_from("<H", record, 32)[0]
            if code in seen_codes or seq in seen_seq:
                raise TdxG4DayError(f"盘后包 {market} 出现重复代码或行情序号: {code}/{seq}")
            seen_codes.add(code)
            seen_seq.add(seq)
            block = md1[seq * 512:(seq + 1) * 512]
            prev_close, open_, high, low, close, volume, amount = _unpack_quote(block, market, code)
            if close <= 0:
                continue  # 880/881 等自编板块指数当日无价，不是可交易证券
            name = _decode_name(record[40:72], market, code)
            rows.append(PackageRow(
                symbol=f"{code}{_SUFFIX[market]}", code=code, name=name,
                trade_date=trade_date,
                prev_close=round(prev_close, 4), open=round(open_, 4),
                high=round(high, 4), low=round(low, 4), close=round(close, 4),
                volume=volume, amount=round(amount, 2),
            ))
        priced = len(rows) - before
        if priced < _MIN_PRICED[market]:
            raise TdxG4DayError(
                f"盘后包 {market} 只有 {priced} 条有价记录，低于实测下限 "
                f"{_MIN_PRICED[market]}，文件可能残缺"
            )
    return rows


def fetch_package(trade_date: date, *, timeout: tuple[float, float] = (10, 90)) -> bytes:
    """下载某交易日官网包；404 明确抛不可用，不返回空字节。"""
    if trade_date < _EARLIEST:
        raise TdxG4DayUnavailableError(
            f"{trade_date} 早于官网包保留范围（实测 {_EARLIEST} 起可用）"
        )
    url = _PACKAGE_URL.format(ymd=trade_date.strftime("%Y%m%d"))
    response = httpx.get(url, timeout=timeout, follow_redirects=True)
    if response.status_code == 404:
        raise TdxG4DayUnavailableError(
            f"{trade_date} 没有盘后包：非交易日、当日包尚未发布（通常收盘后数小时），"
            "或已超出官网保留范围"
        )
    response.raise_for_status()
    return response.content
