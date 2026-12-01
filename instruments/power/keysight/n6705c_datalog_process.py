import math
import struct
import re
from log_config import get_logger

logger = get_logger(__name__)


_MEAS_TYPE_TO_UNIT = {"I": "mA", "V": "mV", "P": "mW"}
_MEAS_TYPE_TO_BASE_UNIT = {"I": "A", "V": "V", "P": "W"}


def paired_samples(channel):
    """每通道仅输出 time/value 同时存在的样本对。"""
    return list(zip(channel.get("time", []), channel.get("values", [])))


def parse_channel_label(label):
    """从通道标签解析 (channel_num, meas_type, is_slot_b)。

    兼容两种命名：
      - "CH1 I" / "F1-A CH2 V" / "B CH3 P"
      - "A-I1" / "F1-B_V2"（Datalog Viewer 导出风格）
    解析失败返回 (None, None, False)。纯函数，无 Qt 依赖，供 UI 与 AI 摘要共用。
    """
    raw = (label or "").strip()
    fm = re.match(r'^(F\d+)-(.*)', raw)
    if fm:
        raw = fm.group(2).strip()
    m = re.search(r'CH(\d+)\s*(I|V|P)', raw)
    if m:
        ch_num = int(m.group(1))
        mtype = m.group(2)
        is_b = raw.startswith("B ") or raw.startswith("B_")
        return ch_num, mtype, is_b
    dm = re.match(r'^([AB])\s*[-_]\s*(I|V|P)(\d+)$', raw)
    if dm:
        is_b = dm.group(1) == "B"
        mtype = dm.group(2)
        ch_num = int(dm.group(3))
        return ch_num, mtype, is_b
    return None, None, False


def unit_for_label(label):
    """返回通道显示单位（mA/mV/mW）。

    内存值统一为 mA/mV/mW 量纲（电流/电压 ×1000、CSV 导出即工程值），
    与 Datalog Viewer 显示语义一致。无法识别时返回空串。
    """
    _, mtype, _ = parse_channel_label(label)
    return _MEAS_TYPE_TO_UNIT.get(mtype, "")


def base_unit_for_label(label):
    """返回通道基础单位（A/V/W）。无法识别时返回空串。"""
    _, mtype, _ = parse_channel_label(label)
    return _MEAS_TYPE_TO_BASE_UNIT.get(mtype, "")


def parse_csv_text(csv_text, curr_channels, volt_channels, ulabel, sample_period_s):
    actual_interval = None
    match = re.search(r'Sample interval:\s*([\d.eE+\-]+)', csv_text)
    if match:
        actual_interval = float(match.group(1))

    if actual_interval is not None:
        sample_period_s = actual_interval
        logger.info("[Datalog] Using sample interval from CSV: %s", sample_period_s)

    lines = csv_text.splitlines()
    logger.info("[Datalog] Total CSV lines: %d", len(lines))

    ordered_cols = []
    all_chs = sorted(set(curr_channels) | set(volt_channels))
    for ch in all_chs:
        if ch in volt_channels:
            ordered_cols.append(("volt", ch))
        if ch in curr_channels:
            ordered_cols.append(("curr", ch))

    col_data = {i: [] for i in range(len(ordered_cols))}

    sample_idx = 0
    for line in lines:
        if not line.strip() or "," not in line:
            continue
        parts = line.split(",")
        try:
            row_time = float(parts[0])
            if not math.isfinite(row_time):
                continue
        except (ValueError, IndexError):
            continue
        for col_idx in range(len(ordered_cols)):
            try:
                value = float(parts[1 + col_idx])
                if math.isfinite(value):
                    col_data[col_idx].append((sample_idx, value))
            except (ValueError, IndexError):
                pass
        sample_idx += 1

    all_data = {}
    for col_idx, (meas_type, ch) in enumerate(ordered_cols):
        suffix = "I" if meas_type == "curr" else "V"
        label = f"{ulabel} CH{ch} {suffix}".strip()
        samples = col_data[col_idx]
        logger.info("[Datalog] %s: %d points", label, len(samples))
        if samples:
            t = [idx * sample_period_s for idx, _ in samples]
            values = [value * 1000.0 for _, value in samples]
            all_data[label] = {"time": t, "values": values}

    return all_data


def parse_dlog_binary(raw_data, curr_channels, volt_channels, ulabel, sample_period_s):
    all_data = {}
    try:
        xml_header = raw_data[:min(len(raw_data), 8192)].decode('ascii', errors='replace')

        tint_match = re.search(r'<tint>([\d.eE+\-]+)</tint>', xml_header)
        if tint_match:
            sample_period_s = float(tint_match.group(1))
            logger.debug("[Datalog] dlog tint (sample interval): %s", sample_period_s)

        dlog_curr_chs = []
        dlog_volt_chs = []
        for m in re.finditer(r'<channel id="(\d+)">(.*?)</channel>', xml_header, re.DOTALL):
            ch_id = int(m.group(1))
            ch_xml = m.group(2)
            sc = re.search(r'<sense_curr>(\d+)</sense_curr>', ch_xml)
            sv = re.search(r'<sense_volt>(\d+)</sense_volt>', ch_xml)
            if sc and sc.group(1) == '1':
                dlog_curr_chs.append(ch_id)
            if sv and sv.group(1) == '1':
                dlog_volt_chs.append(ch_id)

        dlog_col_order = []
        all_ch_ids = sorted(set(dlog_curr_chs + dlog_volt_chs))
        for ch in all_ch_ids:
            if ch in dlog_volt_chs:
                dlog_col_order.append(("volt", ch))
            if ch in dlog_curr_chs:
                dlog_col_order.append(("curr", ch))

        num_traces = len(dlog_col_order)
        if num_traces == 0:
            logger.warning("[Datalog] No active traces found in dlog XML header")
            return None

        close_tag = b'</dlog>'
        tag_pos = raw_data.find(close_tag)
        if tag_pos < 0:
            logger.warning("[Datalog] Could not find </dlog> tag in dlog file")
            return None

        data_offset = tag_pos + len(close_tag) + 9

        if data_offset + num_traces * 4 > len(raw_data):
            logger.warning("[Datalog] dlog file too small for data at offset %d", data_offset)
            return None

        logger.debug("[Datalog] dlog data_offset: %d, traces: %d", data_offset, num_traces)

        data_section = raw_data[data_offset:]
        float_count = len(data_section) // 4
        num_samples = float_count // num_traces

        logger.debug("[Datalog] dlog: %d floats, %d samples, %d traces", float_count, num_samples, num_traces)

        values_all = struct.unpack_from(f'>{float_count}f', data_section, 0)

        requested = []
        all_req_chs = sorted(set(curr_channels) | set(volt_channels))
        for ch in all_req_chs:
            if ch in volt_channels:
                requested.append(("volt", ch))
            if ch in curr_channels:
                requested.append(("curr", ch))

        for meas_type, ch in requested:
            try:
                col_idx = dlog_col_order.index((meas_type, ch))
            except ValueError:
                continue

            values = [values_all[i * num_traces + col_idx] * 1000.0
                      for i in range(num_samples)]

            suffix = "I" if meas_type == "curr" else "V"
            label = f"{ulabel} CH{ch} {suffix}".strip()
            logger.info("[Datalog] %s: %d points (from dlog)", label, len(values))
            if values:
                t = [i * sample_period_s for i in range(len(values))]
                all_data[label] = {"time": t, "values": values}

        return all_data
    except Exception as e:
        logger.error("[Datalog] dlog parse error: %s", e)
        import traceback
        logger.debug(traceback.format_exc())
        return None


def compute_power_channels(all_data, power_chs_a, power_chs_b):
    for i, active in enumerate(power_chs_a):
        if active:
            calc_power_for_ch(all_data, i + 1, _unit_prefix_for_ch(all_data, i + 1, False))
    for i, active in enumerate(power_chs_b):
        if active:
            calc_power_for_ch(all_data, i + 1, _unit_prefix_for_ch(all_data, i + 1, True))


def _unit_prefix_for_ch(all_data, ch, is_b):
    """从实际数据 key 反推槽位前缀（"A"/"B"/""）。

    录制 key 格式随连接形态变化：A 单机塌缩无前缀（"CH1 V"）、B 单机或
    双机带槽位前缀（"B CH1 V" / "A CH1 V"）。硬编码 "" / "B" 会在双机
    A 侧 / B 单机时配不出 V/I，须按 key 解析结果反推。
    """
    for key in all_data:
        c_num, _, c_is_b = parse_channel_label(key)
        if c_num != ch or c_is_b != is_b:
            continue
        m = re.match(r'^(.*?)\s*CH\d+\s*[IVP]\s*$', key.strip())
        if m and not re.match(r'^F\d+-', m.group(1).strip()):
            return m.group(1).strip()
    return "B" if is_b else ""


def calc_power_for_ch(all_data, ch, unit_prefix, key_prefix=""):
    prefix = f"{unit_prefix} " if unit_prefix else ""
    v_label = f"{key_prefix}{prefix}CH{ch} V".strip()
    i_label = f"{key_prefix}{prefix}CH{ch} I".strip()
    p_label = f"{key_prefix}{prefix}CH{ch} P".strip()
    if v_label in all_data and i_label in all_data:
        v_samples = paired_samples(all_data[v_label])
        i_vals = dict(paired_samples(all_data[i_label]))
        p_samples = [(t, v * i_vals[t] / 1000.0) for t, v in v_samples if t in i_vals]
        if p_samples:
            all_data[p_label] = {
                "time": [t for t, _ in p_samples],
                "values": [p for _, p in p_samples],
            }


def _parse_csv_field(field):
    field = field.strip()
    if field.startswith('"') and field.endswith('"'):
        field = field[1:-1].replace('""', '"')
    return field


def import_csv_file(path):
    with open(path, "rb") as f:
        raw_bytes = f.read()
    # 仪器/Excel 在中文系统导出的 CSV 可能是 GBK/ANSI 编码，逐级回退解码
    for enc in ("utf-8-sig", "gbk", "latin-1"):
        try:
            raw_text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    logger.info("import_csv_file: %s decoded as %s", path, enc)

    section_data = raw_text
    custom_labels = []
    ch_name_renames = {}
    combined_meta = None

    is_combined = raw_text.lstrip().startswith("[COMBINED_EXPORT]")
    if is_combined:
        lines_all = raw_text.splitlines()
        start_idx = 0
        while start_idx < len(lines_all) and lines_all[start_idx].strip() != "[COMBINED_EXPORT]":
            start_idx += 1
        consume_idx = start_idx + 1
        while consume_idx < len(lines_all):
            ln = lines_all[consume_idx].strip()
            if not ln:
                consume_idx += 1
                break
            consume_idx += 1
        raw_text_effective = "\n".join(lines_all[consume_idx:])
    else:
        raw_text_effective = raw_text

    cl_marker = "\n[CUSTOM_LABELS]\n"
    rn_marker = "\n[CH_NAME_RENAMES]\n"
    to_marker = "\n[TIME_OFFSETS]\n"
    sf_marker = "\n[SOURCE_FILES]\n"

    cl_pos = raw_text_effective.find(cl_marker)
    rn_pos = raw_text_effective.find(rn_marker)
    to_pos = raw_text_effective.find(to_marker)
    sf_pos = raw_text_effective.find(sf_marker)

    meta_start = len(raw_text_effective)
    for p in (cl_pos, rn_pos, to_pos, sf_pos):
        if p >= 0:
            meta_start = min(meta_start, p)
    section_data = raw_text_effective[:meta_start]

    def _slice_block(start_pos, marker_len):
        if start_pos < 0:
            return ""
        block_start = start_pos + marker_len
        block_end = len(raw_text_effective)
        for other in (cl_pos, rn_pos, to_pos, sf_pos):
            if other > start_pos and other < block_end:
                block_end = other
        return raw_text_effective[block_start:block_end].strip()

    raw_text = raw_text_effective

    if cl_pos >= 0:
        cl_block = _slice_block(cl_pos, len(cl_marker))
        cl_lines = cl_block.splitlines()
        for cl_line in cl_lines[1:]:
            cl_line = cl_line.strip()
            if not cl_line:
                continue
            import csv
            import io
            reader = csv.reader(io.StringIO(cl_line))
            for row in reader:
                if len(row) >= 3:
                    try:
                        t = float(row[0])
                    except ValueError:
                        continue
                    custom_labels.append({"time": t, "text": row[1], "channel": row[2]})
                break

    if rn_pos >= 0:
        rn_block = _slice_block(rn_pos, len(rn_marker))
        rn_lines = rn_block.splitlines()
        for rn_line in rn_lines[1:]:
            rn_line = rn_line.strip()
            if not rn_line:
                continue
            import csv
            import io
            reader = csv.reader(io.StringIO(rn_line))
            for row in reader:
                if len(row) >= 2:
                    ch_name_renames[row[0]] = row[1]
                break

    time_offsets = {}
    source_files = []
    if to_pos >= 0:
        to_block = _slice_block(to_pos, len(to_marker))
        to_lines = to_block.splitlines()
        for to_line in to_lines[1:]:
            to_line = to_line.strip()
            if not to_line:
                continue
            import csv
            import io
            reader = csv.reader(io.StringIO(to_line))
            for row in reader:
                if len(row) >= 2:
                    try:
                        time_offsets[row[0]] = float(row[1])
                    except ValueError:
                        pass
                break

    if sf_pos >= 0:
        sf_block = _slice_block(sf_pos, len(sf_marker))
        sf_lines = sf_block.splitlines()
        for sf_line in sf_lines[1:]:
            sf_line = sf_line.strip()
            if not sf_line:
                continue
            import csv
            import io
            reader = csv.reader(io.StringIO(sf_line))
            for row in reader:
                if len(row) >= 2:
                    source_files.append((row[0], row[1]))
                break

    if is_combined:
        combined_meta = {
            "time_offsets": time_offsets,
            "source_files": source_files,
        }

    lines = section_data.splitlines()

    if not lines:
        return None

    header = lines[0].strip().split(",")
    if len(header) < 2:
        return None

    col_headers = [h.strip() for h in header]

    time_col_indices = []
    channel_col_map = {}
    current_time_idx = None
    for col_idx, h in enumerate(col_headers):
        h_lower = h.lower()
        if h_lower.startswith("time") and ("(s)" in h_lower or h_lower == "time"):
            time_col_indices.append(col_idx)
            current_time_idx = col_idx
        else:
            if current_time_idx is None:
                current_time_idx = 0
            channel_col_map[col_idx] = (h, current_time_idx)

    if not channel_col_map:
        return None

    all_data = {}
    for col_idx, (name, _) in channel_col_map.items():
        all_data[name] = {"time": [], "values": []}

    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split(",")
        if len(parts) < 2:
            continue

        time_values = {}
        for ti in time_col_indices:
            if ti < len(parts) and parts[ti].strip():
                try:
                    time_values[ti] = float(parts[ti])
                except ValueError:
                    pass

        if not time_col_indices:
            try:
                time_values[0] = float(parts[0])
            except ValueError:
                continue

        for col_idx, (name, ti) in channel_col_map.items():
            t = time_values.get(ti)
            if t is None or not math.isfinite(t):
                continue
            try:
                val = float(parts[col_idx])
                if not math.isfinite(val):
                    continue
            except (ValueError, IndexError):
                continue
            all_data[name]["time"].append(t)
            all_data[name]["values"].append(val)

    empty_keys = [k for k, v in all_data.items() if not v["time"]]
    for k in empty_keys:
        del all_data[k]

    if not all_data:
        return None

    return all_data, custom_labels, ch_name_renames, combined_meta


def _parse_dlog_raw(raw_data):
    xml_header = raw_data[:min(len(raw_data), 8192)].decode('ascii', errors='replace')

    sample_period_s = 0.001
    tint_match = re.search(r'<tint>([\d.eE+\-]+)</tint>', xml_header)
    if tint_match:
        sample_period_s = float(tint_match.group(1))

    dlog_col_order = []
    for m in re.finditer(r'<channel id="(\d+)">(.*?)</channel>', xml_header, re.DOTALL):
        ch_id = int(m.group(1))
        ch_xml = m.group(2)
        sc = re.search(r'<sense_curr>(\d+)</sense_curr>', ch_xml)
        sv = re.search(r'<sense_volt>(\d+)</sense_volt>', ch_xml)
        if sv and sv.group(1) == '1':
            dlog_col_order.append(("volt", ch_id))
        if sc and sc.group(1) == '1':
            dlog_col_order.append(("curr", ch_id))

    num_traces = len(dlog_col_order)
    if num_traces == 0:
        return None, None

    close_tag = b'</dlog>'
    tag_pos = raw_data.find(close_tag)
    if tag_pos < 0:
        return None, None

    return sample_period_s, dlog_col_order


def import_edlg_file(path):
    import zipfile
    from xml.etree import ElementTree

    with zipfile.ZipFile(path, 'r') as zf:
        mdlg_name = None
        dlog_name = None
        for name in zf.namelist():
            if name.endswith('.mdlg'):
                mdlg_name = name
            elif name.endswith('.dlog'):
                dlog_name = name

        if not dlog_name:
            return None, None

        trace_names = []
        if mdlg_name:
            mdlg_xml = zf.read(mdlg_name).decode('utf-8', errors='replace')
            root = ElementTree.fromstring(mdlg_xml)
            for trace_el in root.findall('.//TraceSettings/Frames/Frame/Trace'):
                name_el = trace_el.find('Name')
                if name_el is not None and name_el.text:
                    trace_names.append(name_el.text.strip())

        raw_data = zf.read(dlog_name)

    xml_header = raw_data[:min(len(raw_data), 8192)].decode('ascii', errors='replace')

    sample_period_s = 0.001
    tint_match = re.search(r'<tint>([\d.eE+\-]+)</tint>', xml_header)
    if tint_match:
        sample_period_s = float(tint_match.group(1))

    dlog_col_order = []
    for m in re.finditer(r'<channel id="(\d+)">(.*?)</channel>', xml_header, re.DOTALL):
        ch_id = int(m.group(1))
        ch_xml = m.group(2)
        sc = re.search(r'<sense_curr>(\d+)</sense_curr>', ch_xml)
        sv = re.search(r'<sense_volt>(\d+)</sense_volt>', ch_xml)
        if sv and sv.group(1) == '1':
            dlog_col_order.append(("volt", ch_id))
        if sc and sc.group(1) == '1':
            dlog_col_order.append(("curr", ch_id))

    num_traces = len(dlog_col_order)
    if num_traces == 0:
        return None, None

    close_tag = b'</dlog>'
    tag_pos = raw_data.find(close_tag)
    if tag_pos < 0:
        return None, None

    data_start = tag_pos + len(close_tag)
    while data_start < len(raw_data) and raw_data[data_start:data_start+1] in (b'\r', b'\n'):
        data_start += 1
    data_start += 8

    if data_start + num_traces * 4 > len(raw_data):
        return None, None

    data_section = raw_data[data_start:]
    float_count = len(data_section) // 4
    num_samples = float_count // num_traces

    values_all = struct.unpack_from(f'>{float_count}f', data_section, 0)

    has_power = any(n.endswith('-P1') or n.endswith('-P2') or n.endswith('-P3') or n.endswith('-P4')
                    for n in trace_names)

    all_data = {}
    for col_idx, (meas_type, ch) in enumerate(dlog_col_order):
        values = [values_all[i * num_traces + col_idx] * 1000.0
                  for i in range(num_samples)]
        suffix = "I" if meas_type == "curr" else "V"
        label = f"CH{ch} {suffix}"
        if values:
            t = [i * sample_period_s for i in range(len(values))]
            all_data[label] = {"time": t, "values": values}

    if has_power:
        for ch_id in sorted(set(c for _, c in dlog_col_order)):
            v_label = f"CH{ch_id} V"
            i_label = f"CH{ch_id} I"
            if v_label in all_data and i_label in all_data:
                v_samples = paired_samples(all_data[v_label])
                i_vals = dict(paired_samples(all_data[i_label]))
                p_samples = [(t, v * i_vals[t] / 1000.0) for t, v in v_samples if t in i_vals]
                if p_samples:
                    all_data[f"CH{ch_id} P"] = {
                        "time": [t for t, _ in p_samples],
                        "values": [p for _, p in p_samples],
                    }

    if not all_data:
        return None, None

    return all_data, raw_data


def build_marker_dlog_bytes(unit_channels, lo, hi):
    """把标记区间内的通道数据打包成 N6705C dlog 二进制（与解析格式对偶）。

    纯函数，无 Qt 依赖。``unit_channels`` 形如 ``{ch_num: {"V": info, "I": info}}``，
    其中 ``info`` 含 ``times`` / ``values`` / ``offset``。返回二进制 ``bytes``，
    无有效样本时返回 ``None``。供 UI 导出标记区间 dlog 复用，避免解析/导出格式
    知识散落两处。
    """
    import struct

    traces = []
    for ch_num in sorted(unit_channels.keys()):
        entry = unit_channels[ch_num]
        if "V" in entry:
            traces.append(("volt", ch_num, entry["V"]))
        if "I" in entry:
            traces.append(("curr", ch_num, entry["I"]))
    if not traces:
        return None

    sample_period = 0.001
    window_samples = []
    for _, _, info in traces:
        times = info["times"]
        values = info["values"]
        off = info["offset"]
        sample_count = min(len(times), len(values))
        idxs = [j for j in range(sample_count) if lo <= (times[j] + off) <= hi]
        window_samples.append(idxs)
        if sample_count >= 2:
            sample_period = float(times[1] - times[0])

    num_samples = min((len(idxs) for idxs in window_samples), default=0)
    if num_samples <= 0:
        return None

    ch_ids = sorted(unit_channels.keys())
    header_parts = ['<?xml version="1.0" encoding="UTF-8"?>']
    header_parts.append("<dlog>")
    header_parts.append(f"<frame><tint>{sample_period:.9g}</tint>"
                        f"<points>{num_samples}</points></frame>")
    for ch_num in ch_ids:
        entry = unit_channels[ch_num]
        sense_v = 1 if "V" in entry else 0
        sense_c = 1 if "I" in entry else 0
        header_parts.append(
            f'<channel id="{ch_num}">'
            f"<sense_volt>{sense_v}</sense_volt>"
            f"<sense_curr>{sense_c}</sense_curr>"
            f"</channel>"
        )
    header_parts.append("</dlog>")
    header_str = "".join(header_parts)

    out = bytearray()
    out.extend(header_str.encode("ascii", errors="replace"))
    out.extend(b"\x00" * 9)

    num_traces = len(traces)
    flat = []
    for i in range(num_samples):
        for t_idx, (_, _, info) in enumerate(traces):
            src_idx = window_samples[t_idx][i]
            flat.append(info["values"][src_idx] / 1000.0)
    out.extend(struct.pack(f">{num_traces * num_samples}f", *flat))
    return bytes(out)


def import_dlog_file(path):
    with open(path, "rb") as f:
        raw_data = f.read()

    xml_header = raw_data[:min(len(raw_data), 8192)].decode('ascii', errors='replace')

    sample_period_s = 0.001
    tint_match = re.search(r'<tint>([\d.eE+\-]+)</tint>', xml_header)
    if tint_match:
        sample_period_s = float(tint_match.group(1))

    dlog_col_order = []
    for m in re.finditer(r'<channel id="(\d+)">(.*?)</channel>', xml_header, re.DOTALL):
        ch_id = int(m.group(1))
        ch_xml = m.group(2)
        sc = re.search(r'<sense_curr>(\d+)</sense_curr>', ch_xml)
        sv = re.search(r'<sense_volt>(\d+)</sense_volt>', ch_xml)
        if sv and sv.group(1) == '1':
            dlog_col_order.append(("volt", ch_id))
        if sc and sc.group(1) == '1':
            dlog_col_order.append(("curr", ch_id))

    num_traces = len(dlog_col_order)
    if num_traces == 0:
        return None, None

    close_tag = b'</dlog>'
    tag_pos = raw_data.find(close_tag)
    if tag_pos < 0:
        return None, None

    data_offset = tag_pos + len(close_tag) + 9
    if data_offset + num_traces * 4 > len(raw_data):
        return None, None

    data_section = raw_data[data_offset:]
    float_count = len(data_section) // 4
    num_samples = float_count // num_traces

    values_all = struct.unpack_from(f'>{float_count}f', data_section, 0)

    all_data = {}
    for col_idx, (meas_type, ch) in enumerate(dlog_col_order):
        values = [values_all[i * num_traces + col_idx] * 1000.0
                  for i in range(num_samples)]
        suffix = "I" if meas_type == "curr" else "V"
        label = f"CH{ch} {suffix}"
        if values:
            t = [i * sample_period_s for i in range(len(values))]
            all_data[label] = {"time": t, "values": values}

    for ch_id in sorted(set(c for _, c in dlog_col_order)):
        v_label = f"CH{ch_id} V"
        i_label = f"CH{ch_id} I"
        if v_label in all_data and i_label in all_data:
            v_samples = paired_samples(all_data[v_label])
            i_vals = dict(paired_samples(all_data[i_label]))
            p_samples = [(t, v * i_vals[t] / 1000.0) for t, v in v_samples if t in i_vals]
            if p_samples:
                all_data[f"CH{ch_id} P"] = {
                    "time": [t for t, _ in p_samples],
                    "values": [p for _, p in p_samples],
                }

    if not all_data:
        return None, None

    return all_data, raw_data
