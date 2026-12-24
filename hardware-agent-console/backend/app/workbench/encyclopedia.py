"""Hardware encyclopedia (硬件百科): component & design knowledge grounded in the real catalog.

Every entry's example LCSC codes are verified against the sharded catalog before
being returned, so no part number, stock or price is ever invented.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from . import catalog

_EXAMPLES_LOCK = threading.Lock()
_EXAMPLES_MEM: dict[str, list[dict[str, Any]]] = {}


def _cache_path() -> Path:
    return catalog.data_dir() / "encyclopedia_examples.json"


def _load_disk_cache() -> None:
    if _EXAMPLES_MEM:
        return
    try:
        p = _cache_path()
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for k, v in data.items():
                    if isinstance(v, list):
                        _EXAMPLES_MEM[k] = v
    except Exception:  # noqa: BLE001
        pass


def _save_disk_cache() -> None:
    try:
        p = _cache_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(_EXAMPLES_MEM, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)
    except Exception:  # noqa: BLE001
        pass


def _resolve_examples(queries: list[str], limit: int = 3) -> None:
    """Resolve missing queries in ONE streaming pass over the shards, then cache on disk.

    Previously every entry ran a full ``store.search`` pass (15 x ~45s on a cold cache),
    making /api/wb/encyclopedia take minutes. One pass + persistent cache fixes that.
    """
    with _EXAMPLES_LOCK:
        _load_disk_cache()
        pending = [q for q in dict.fromkeys(queries) if q and q not in _EXAMPLES_MEM]
        if not pending:
            return
        token_map = {q: [t for t in q.lower().split() if t] for q in pending}
        found: dict[str, list[dict[str, Any]]] = {q: [] for q in pending}
        store = catalog.get_store()
        for shard_idx in range(len(store.shards)):
            header = store._load_header(shard_idx)
            for block_no in range(len(header["blocks"])):
                for line in store._read_block_lines(shard_idx, block_no):
                    low = line.lower()
                    for q, toks in token_map.items():
                        if len(found[q]) >= limit:
                            continue
                        if all(t in low for t in toks):
                            rec = catalog.decode_record(line)
                            found[q].append({
                                "code": rec["code"],
                                "mpn": rec.get("mpn", ""),
                                "package": rec.get("package", ""),
                                "price": rec.get("price"),
                            })
                if all(len(found[q]) >= limit for q in pending):
                    break
            if all(len(found[q]) >= limit for q in pending):
                break
        for q in pending:
            _EXAMPLES_MEM[q] = found[q]
        _save_disk_cache()

# Static educational knowledge (well-established electronics fundamentals).
# Example queries are search terms, resolved to real catalog parts at request time.
ENTRIES: list[dict[str, Any]] = [
    {
        "id": "resistor",
        "title": "电阻 Resistor",
        "category": "基础元件",
        "summary": "限制电流、分压、上拉/下拉与采样。关键参数：阻值、精度、功率、温漂、封装。",
        "key_params": ["阻值 (Ω)", "精度 (%)", "额定功率 (W)", "温度系数 (ppm/℃)", "封装"],
        "tips": ["分压电阻建议同精度同温漂以减小误差", "功率留 2 倍余量，按 P=I²R 校验", "0603 常用 1/10W，0805 常用 1/8W"],
        "query": "电阻",
        "tool": "calc_voltage_divider",
    },
    {
        "id": "capacitor",
        "title": "电容 Capacitor",
        "category": "基础元件",
        "summary": "去耦、滤波、储能与耦合。MLCC 注意直流偏压导致容量下降，电解电容注意极性与寿命。",
        "key_params": ["容值 (F)", "耐压 (V)", "介质 (X7R/C0G)", "ESR", "封装"],
        "tips": ["芯片电源脚就近放 0.1µF 去耦电容", "高频/定时用 C0G/NP0，温漂小", "MLCC 在额定耐压下有效容量可能下降 30%~60%"],
        "query": "贴片电容",
        "tool": "calc_decoupling",
    },
    {
        "id": "inductor",
        "title": "电感 Inductor",
        "category": "基础元件",
        "summary": "用于 DC-DC 储能、滤波与谐振。关键参数：感值、饱和电流、直流电阻、自谐振频率。",
        "key_params": ["感值 (µH)", "饱和电流 Isat (A)", "直流电阻 DCR (mΩ)", "自谐振频率 SRF"],
        "tips": ["Isat 需大于峰值电感电流并留余量", "DCR 直接影响转换效率与温升", "功率电感关注屏蔽结构以降低 EMI"],
        "query": "功率电感",
        "tool": "calc_buck_duty",
    },
    {
        "id": "diode",
        "title": "二极管 Diode / LED",
        "category": "半导体",
        "summary": "整流、续流、钳位与指示。LED 需限流；肖特基压降低适合续流；TVS 用于 ESD/浪涌保护。",
        "key_params": ["反向耐压 Vr", "正向电流 If", "正向压降 Vf", "反向恢复时间 Trr"],
        "tips": ["LED 必须串限流电阻，按 (Vsupply−Vf)/If 计算", "感性负载并联续流二极管", "ESD 敏感接口加 TVS 到地"],
        "query": "二极管",
        "tool": "calc_led_resistor",
    },
    {
        "id": "mosfet",
        "title": "MOSFET",
        "category": "半导体",
        "summary": "开关与功率控制。关注 Vds、Id、Rds(on)、栅极驱动电压 Vgs 与开关损耗。",
        "key_params": ["漏源耐压 Vds", "连续电流 Id", "导通电阻 Rds(on)", "栅源电压 Vgs", "Qg"],
        "tips": ["逻辑电平驱动需选 Vgs(th) 低、Rds(on) 在 3.3V 下达标的型号", "Vds 留 1.5~2 倍余量", "大电流注意封装散热与铜皮面积"],
        "query": "MOSFET",
        "tool": "calc_thermal",
    },
    {
        "id": "ldo",
        "title": "LDO 线性稳压器",
        "category": "电源管理",
        "summary": "低噪声、低压差稳压，适合模拟/射频供电。功耗为 (Vin−Vout)×Iout，需核算温升。",
        "key_params": ["输出电压", "最大输出电流", "压差 Dropout", "静态电流 Iq", "PSRR"],
        "tips": ["输入输出电容按数据手册推荐值并靠近引脚", "功耗 Pd=(Vin−Vout)×Iout，按 θJA 核算结温", "大压差大电流优先考虑 DC-DC"],
        "query": "LDO",
        "tool": "calc_ldo_power",
    },
    {
        "id": "buck",
        "title": "Buck 降压转换器",
        "category": "电源管理",
        "summary": "高效率降压，占空比 D≈Vout/Vin，电感与输出电容决定纹波与瞬态。",
        "key_params": ["输入/输出电压", "开关频率", "电感值", "输出电容 ESR", "效率"],
        "tips": ["续流回路面积尽量小以降低 EMI", "反馈走线远离开关节点", "电感饱和电流大于峰值电流"],
        "query": "DC-DC",
        "tool": "calc_buck_duty",
    },
    {
        "id": "mcu",
        "title": "MCU 微控制器",
        "category": "数字器件",
        "summary": "系统主控。选型关注内核、主频、Flash/RAM、IO 数量、外设与封装、供电电压。",
        "key_params": ["内核/主频", "Flash / RAM", "GPIO 数量", "外设 (UART/SPI/I2C/ADC)", "封装与供电"],
        "tips": ["预留 20%~30% Flash 与 IO 余量", "每个电源脚就近去耦，复位/启动脚按手册处理", "调试接口 (SWD/JTAG) 务必引出"],
        "query": "STM32",
        "tool": "calc_decoupling",
    },
    {
        "id": "crystal",
        "title": "晶振与负载电容",
        "category": "数字器件",
        "summary": "为 MCU/时钟提供基准。负载电容需匹配晶振规格与 PCB 杂散电容。",
        "key_params": ["频率", "负载电容 CL", "等效串联电阻 ESR", "封装"],
        "tips": ["CL 按 (C1×C2)/(C1+C2)+Cstray 估算", "晶振下方铺地但避免走高速信号", "外壳接地以改善 EMC"],
        "query": "晶振",
        "tool": "calc_crystal_load_caps",
    },
    {
        "id": "connector",
        "title": "连接器 Connector",
        "category": "接口连接",
        "summary": "板间/线缆/外部接口。关注间距、针数、额定电流电压、锁扣与插拔寿命。",
        "key_params": ["间距 (mm)", "针数", "额定电流", "安装方式 (SMT/THT)", "锁扣"],
        "tips": ["电源连接器按峰值电流留余量", "板边连接器注意禁布区与拼板分板", "防呆与丝印方向标注清楚"],
        "query": "连接器",
        "tool": "calc_trace_width",
    },
    {
        "id": "pcb_stackup",
        "title": "PCB 叠层与阻抗",
        "category": "PCB 工艺",
        "summary": "层叠决定阻抗、串扰与翘曲。常见 FR-4 双层/四层，差分对需等长与参考平面连续。",
        "key_params": ["层数", "板厚", "介质厚度", "铜厚 (oz)", "目标阻抗 (Ω)"],
        "tips": ["叠层对称以避免翘曲", "高速信号下方保留完整参考地平面", "差分对 (USB/以太网) 做等长与阻抗控制"],
        "query": "",
        "tool": "calc_microstrip_impedance",
    },
    {
        "id": "trace_width",
        "title": "走线载流与线宽 (IPC-2221)",
        "category": "PCB 工艺",
        "summary": "线宽与铜厚、允许温升共同决定载流能力。电源/大电流路径需加宽或铺铜。",
        "key_params": ["电流 (A)", "铜厚 (oz)", "允许温升 (℃)", "外层/内层"],
        "tips": ["按 IPC-2221 公式核算并留余量", "内层散热差，同电流需更宽", "高电流用铺铜/多层并联并增加过孔"],
        "query": "",
        "tool": "calc_trace_width",
    },
    {
        "id": "drc_dfm",
        "title": "DRC 与可制造性 DFM",
        "category": "PCB 工艺",
        "summary": "检查线距、线宽、过孔、阻焊桥、丝印与板边间距，确保嘉立创可制造可贴片。",
        "key_params": ["最小线宽/线距", "最小过孔/孔径", "阻焊桥", "板边间距", "SMT 焊盘"],
        "tips": ["嘉立创常规工艺最小线宽/线距 3.5mil/3.5mil", "过孔建议外径≥0.5mm 孔径≥0.3mm", "密脚器件注意阻焊桥与钢网开口"],
        "query": "",
        "tool": "pcb_drc",
    },
    {
        "id": "esd",
        "title": "ESD 与浪涌保护",
        "category": "可靠性",
        "summary": "对外部接口与敏感引脚加 TVS/ESD 二极管，泄放静电与浪涌能量。",
        "key_params": ["工作电压 Vrwm", "钳位电压 Vc", "峰值脉冲功率", "结电容"],
        "tips": ["TVS 尽量靠近接口放置，接地路径短", "高速线选低结电容 ESD 器件", "Vrwm 高于信号最高工作电压"],
        "query": "TVS",
        "tool": "calc_pullup",
    },
    {
        "id": "i2c",
        "title": "I2C 上拉电阻",
        "category": "接口连接",
        "summary": "开漏总线需要上拉电阻，阻值由总线电容、速率与供电电压决定。",
        "key_params": ["上拉电压", "总线电容", "通信速率 (100k/400k)", "从机数量"],
        "tips": ["阻值太小增加灌电流，太大边沿变慢", "常见 4.7kΩ 起步，按总线电容核算", "长线/多从机适当减小阻值"],
        "query": "",
        "tool": "calc_i2c_pullup",
    },
]


def categories() -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for e in ENTRIES:
        counts[e["category"]] = counts.get(e["category"], 0) + 1
    return [{"name": k, "count": v} for k, v in counts.items()]


def search(q: str = "", category: str = "", limit: int = 50) -> dict[str, Any]:
    """Search encyclopedia entries; resolve example parts from the real catalog."""
    ql = (q or "").strip().lower()
    cat = (category or "").strip()
    matched = [
        e for e in ENTRIES
        if (not cat or e["category"] == cat)
        and (not ql or ql in e["title"].lower() or ql in e["summary"].lower()
             or ql in e["category"].lower() or ql in " ".join(e["key_params"]).lower())
    ][:limit]
    try:
        _resolve_examples([e["query"] for e in matched if e["query"]])
    except Exception:  # noqa: BLE001
        pass
    items: list[dict[str, Any]] = []
    for e in matched:
        entry = dict(e)
        entry["examples"] = list(_EXAMPLES_MEM.get(e["query"], [])) if e["query"] else []
        items.append(entry)
    return {"total": len(items), "categories": categories(), "items": items}


def get(entry_id: str) -> dict[str, Any] | None:
    for e in ENTRIES:
        if e["id"] == entry_id:
            return search(q=e["title"], limit=1)["items"][0] if e["query"] else {**e, "examples": []}
    return None
