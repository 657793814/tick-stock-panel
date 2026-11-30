"""模拟盘账户删除 / 回合明细 / 对比盘中估算 契约测试。

删除是破坏性操作 (per CONTRIBUTING §8): 必须覆盖 fail-closed 拒绝、force 强删、
不存在账户、路径穿越防护; 强删后数据目录必须整体消失。
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.paper import router
from app.market_time import cn_today


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.state.repo = SimpleNamespace(
        store=SimpleNamespace(data_dir=tmp_path),
        resolve_asset_type=lambda s: "stock",
    )
    return TestClient(app)


def _mk_account(client: TestClient, acc: str = "del_me", cash: float = 1000000) -> None:
    r = client.post("/api/paper/account", json={"initial_cash": cash, "account_id": acc})
    assert r.status_code == 200


def _exec_binding_path(tmp_path: Path, acc: str) -> Path:
    return tmp_path / "user_data" / "extensions" / "paper_execution" / f"{acc}.json"


def _mk_exec_binding(tmp_path: Path, acc: str) -> Path:
    """模拟 paper_execution 扩展写入的跟单状态文件 (删除账户时须一并清理)。"""
    path = _exec_binding_path(tmp_path, acc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "version": 1,
        "account": acc,
        "snapshot": {"name": "demo", "strategy_id": "s1"},
        "revision": "x",
        "enabled": True,
        "status": "running",
        "message": "",
    }, ensure_ascii=False), encoding="utf-8")
    return path


def test_delete_empty_account(client: TestClient, tmp_path: Path):
    _mk_account(client)
    r = client.delete("/api/paper/account?account=del_me")
    assert r.status_code == 200 and r.json()["ok"] is True
    assert not (tmp_path / "paper" / "accounts" / "del_me").exists()
    ids = {a["id"] for a in client.get("/api/paper/accounts").json()["accounts"]}
    assert "del_me" not in ids


def test_delete_account_cleans_execution_binding(client: TestClient, tmp_path: Path):
    """删除账户须一并清理 paper_execution 绑定状态, 避免残留孤儿绑定 (47>45 漂移)。"""
    _mk_account(client, "with_bind")
    binding = _mk_exec_binding(tmp_path, "with_bind")
    assert binding.exists()
    r = client.delete("/api/paper/account?account=with_bind")
    assert r.status_code == 200 and r.json()["ok"] is True
    assert not binding.exists()


def test_delete_rejected_keeps_execution_binding(client: TestClient, tmp_path: Path):
    """fail-closed 拒绝删除时, 绑定状态文件必须保留 (拒绝时不动任何数据)。"""
    _mk_account(client, "keep_bind")
    fills = tmp_path / "paper" / "accounts" / "keep_bind" / "fills.jsonl"
    fills.parent.mkdir(parents=True, exist_ok=True)
    fills.write_text(json.dumps({
        "seq": 1, "ts": "2026-10-14T10:00:00+08:00", "date": "2026-10-13",
        "order_id": "o1", "symbol": "600519.SH", "asset_type": "stock",
        "side": "buy", "qty": 100, "price": 1500.0, "fee": 5.0, "kind": "fill",
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    assert client.post("/api/paper/rebuild?account=keep_bind").status_code == 200
    binding = _mk_exec_binding(tmp_path, "keep_bind")
    assert client.delete("/api/paper/account?account=keep_bind").status_code == 400
    assert binding.exists()  # 拒绝时绑定状态不能丢
    assert client.delete("/api/paper/account?account=keep_bind&force=true").status_code == 200
    assert not binding.exists()


def test_delete_missing_account_404(client: TestClient):
    r = client.delete("/api/paper/account?account=nope")
    assert r.status_code == 404


def test_delete_rejects_invalid_id(client: TestClient):
    assert client.delete("/api/paper/account?account=../escape").status_code == 400


def test_delete_with_pending_order_requires_force(client: TestClient, tmp_path: Path):
    _mk_account(client)
    assert client.post(
        "/api/paper/orders?account=del_me",
        json={"symbol": "600519.SH", "side": "buy", "qty": 100, "ref_price": 1500.0},
    ).status_code == 200
    r = client.delete("/api/paper/account?account=del_me")
    assert r.status_code == 400 and "force" in r.json()["detail"]
    assert (tmp_path / "paper" / "accounts" / "del_me" / "account.json").exists()  # 拒绝时不动数据

    r = client.delete("/api/paper/account?account=del_me&force=true")
    assert r.status_code == 200
    assert not (tmp_path / "paper" / "accounts" / "del_me").exists()


def test_delete_with_holding_requires_force(client: TestClient, tmp_path: Path):
    """持仓存在时同样 fail-closed; 直接写台账构造持仓 (绕过撮合, 聚焦删除语义)。"""
    _mk_account(client)
    fills = tmp_path / "paper" / "accounts" / "del_me" / "fills.jsonl"
    fills.parent.mkdir(parents=True, exist_ok=True)
    fill = {
        "seq": 1, "ts": "2026-10-14T10:00:00+08:00", "date": "2026-10-13",
        "order_id": "o1", "symbol": "600519.SH", "asset_type": "stock",
        "side": "buy", "qty": 100, "price": 1500.0, "fee": 5.0, "kind": "fill",
    }
    fills.write_text(json.dumps(fill, ensure_ascii=False) + "\n", encoding="utf-8")
    # 物化持仓 (rebuild 由台账重建)
    assert client.post("/api/paper/rebuild?account=del_me").status_code == 200

    r = client.delete("/api/paper/account?account=del_me")
    assert r.status_code == 400 and "持仓" in r.json()["detail"]
    assert client.delete("/api/paper/account?account=del_me&force=true").status_code == 200


def test_batch_delete_empty_accounts(client: TestClient, tmp_path: Path):
    """批量删除: 空账户整批删除成功, 目录消失、榜单刷新。"""
    _mk_account(client, "b1")
    _mk_account(client, "b2")
    r = client.post("/api/paper/accounts/batch-delete", json={"account_ids": ["b1", "b2"], "force": True})
    assert r.status_code == 200 and r.json()["ok"] is True
    assert not (tmp_path / "paper" / "accounts" / "b1").exists()
    assert not (tmp_path / "paper" / "accounts" / "b2").exists()
    ids = {a["id"] for a in client.get("/api/paper/accounts").json()["accounts"]}
    assert "b1" not in ids and "b2" not in ids


def test_batch_delete_cleans_execution_bindings(client: TestClient, tmp_path: Path):
    """批量删除每个账户都须清理对应绑定; 被拒绝账户的绑定保留 (不误删)。"""
    _mk_account(client, "bx1")
    _mk_account(client, "bx2")
    _mk_account(client, "bx_holding")
    fills = tmp_path / "paper" / "accounts" / "bx_holding" / "fills.jsonl"
    fills.parent.mkdir(parents=True, exist_ok=True)
    fills.write_text(json.dumps({
        "seq": 1, "ts": "2026-10-14T10:00:00+08:00", "date": "2026-10-13",
        "order_id": "o1", "symbol": "600519.SH", "asset_type": "stock",
        "side": "buy", "qty": 100, "price": 1500.0, "fee": 5.0, "kind": "fill",
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    assert client.post("/api/paper/rebuild?account=bx_holding").status_code == 200
    b1 = _mk_exec_binding(tmp_path, "bx1")
    b2 = _mk_exec_binding(tmp_path, "bx2")
    bref = _mk_exec_binding(tmp_path, "bx_holding")
    r = client.post("/api/paper/accounts/batch-delete", json={
        "account_ids": ["bx1", "bx2", "nope", "bx_holding"], "force": False,
    })
    assert r.status_code == 200
    assert r.json()["total_deleted"] == 2
    assert r.json()["total_refused"] == 2
    assert not b1.exists() and not b2.exists()
    assert bref.exists()  # 有持仓被拒绝的账户, 绑定状态必须保留


def test_batch_delete_rejects_invalid_id(client: TestClient):
    r = client.post("/api/paper/accounts/batch-delete", json={"account_ids": ["../escape"], "force": True})
    assert r.status_code == 400


def test_batch_delete_with_holdings_requires_force(client: TestClient, tmp_path: Path):
    """有持仓的账户: 非 force 整批拒绝不落盘, force=true 才强删 (fail-closed)。"""
    _mk_account(client, "bh")
    fills = tmp_path / "paper" / "accounts" / "bh" / "fills.jsonl"
    fills.parent.mkdir(parents=True, exist_ok=True)
    fill = {
        "seq": 1, "ts": "2026-10-14T10:00:00+08:00", "date": "2026-10-13",
        "order_id": "o1", "symbol": "600519.SH", "asset_type": "stock",
        "side": "buy", "qty": 100, "price": 1500.0, "fee": 5.0, "kind": "fill",
    }
    fills.write_text(json.dumps(fill, ensure_ascii=False) + "\n", encoding="utf-8")
    client.post("/api/paper/rebuild?account=bh")

    r = client.post("/api/paper/accounts/batch-delete", json={"account_ids": ["bh"], "force": False})
    assert r.status_code == 200
    assert r.json()["total_refused"] == 1
    assert "force" in r.json()["refused"][0]["reason"]
    assert (tmp_path / "paper" / "accounts" / "bh" / "account.json").exists()  # 拒绝时不动数据

    r = client.post("/api/paper/accounts/batch-delete", json={"account_ids": ["bh"], "force": True})
    assert r.status_code == 200 and r.json()["total_deleted"] == 1
    assert not (tmp_path / "paper" / "accounts" / "bh").exists()


def test_batch_delete_missing_account_in_refused(client: TestClient, tmp_path: Path):
    """含不存在账户: 整批不删, 存在于拒绝明细中。"""
    _mk_account(client, "ok")
    r = client.post("/api/paper/accounts/batch-delete", json={"account_ids": ["ok", "nope"], "force": True})
    assert r.status_code == 200
    assert r.json()["total_deleted"] == 1
    assert r.json()["total_refused"] == 1
    assert r.json()["refused"][0]["id"] == "nope"
    assert not (tmp_path / "paper" / "accounts" / "ok" / "account.json").exists()  # 存在的账户按可删规则删掉, 不存在的账户拒绝


def test_rounds_endpoint_empty_and_filled(client: TestClient, tmp_path: Path):
    _mk_account(client)
    assert client.get("/api/paper/rounds?account=del_me").json() == {"rounds": []}

    # 一买一卖 → 一个完整回合
    fills = tmp_path / "paper" / "accounts" / "del_me" / "fills.jsonl"
    fills.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        {"seq": 1, "ts": "2026-10-10T10:00:00+08:00", "date": "2026-10-10", "order_id": "o1",
         "symbol": "600519.SH", "asset_type": "stock", "side": "buy", "qty": 100,
         "price": 100.0, "fee": 5.0, "kind": "fill"},
        {"seq": 2, "ts": "2026-10-13T10:00:00+08:00", "date": "2026-10-13", "order_id": "o2",
         "symbol": "600519.SH", "asset_type": "stock", "side": "sell", "qty": 100,
         "price": 110.0, "fee": 6.0, "kind": "fill"},
    ]
    fills.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")

    rounds = client.get("/api/paper/rounds?account=del_me").json()["rounds"]
    assert len(rounds) == 1
    rt = rounds[0]
    assert rt["symbol"] == "600519.SH"
    assert rt["open_date"] == "2026-10-10" and rt["close_date"] == "2026-10-13"
    assert rt["qty"] == 100
    # 盈亏 = 卖出净额 (110*100-6) - 买入成本 (100*100+5) = 10994 - 10005 = 989
    assert rt["pnl"] == 989.0
    assert rt["holding_days"] == 3


def test_compare_without_quote_service_uses_settled(client: TestClient):
    """无 quote_service (或快照失败) 时 live 字段为空, 定版口径不受影响。"""
    _mk_account(client, "cmp_a")
    rows = client.get("/api/paper/compare").json()["accounts"]
    assert len(rows) == 1
    assert rows[0]["live_total"] is None and rows[0]["estimating"] is False


def test_compare_with_live_snapshot(client: TestClient, tmp_path: Path):
    """当日快照就绪 → live_total 按快照价估算 (盘中口径), 定版字段并存。"""
    _mk_account(client, "cmp_a")
    fills = tmp_path / "paper" / "accounts" / "cmp_a" / "fills.jsonl"
    fills.parent.mkdir(parents=True, exist_ok=True)
    fills.write_text(json.dumps({
        "seq": 1, "ts": "2026-10-13T10:00:00+08:00", "date": "2026-10-13", "order_id": "o1",
        "symbol": "600519.SH", "asset_type": "stock", "side": "buy", "qty": 100,
        "price": 100.0, "fee": 5.0, "kind": "fill",
    }, ensure_ascii=False) + "\n", encoding="utf-8")
    client.post("/api/paper/rebuild?account=cmp_a")

    # mock quote_service: 当日 enriched 快照, 现价 120 → 估算总资产 = 现金 + 100*120
    enriched = pl.DataFrame({"symbol": ["600519.SH"], "raw_close": [120.0]})
    client.app.state.quote_service = SimpleNamespace(get_enriched_today=lambda: (enriched, cn_today()))

    rows = client.get("/api/paper/compare").json()["accounts"]
    assert len(rows) == 1
    row = rows[0]
    assert row["estimating"] is True
    # 现金 1000000 - 10005 = 989995; 市值 100*120 = 12000 → live_total 1001995
    assert row["live_total"] == pytest.approx(1001995.0, abs=0.01)
    assert row["live_pnl_pct"] == pytest.approx(0.1995, abs=0.001)
