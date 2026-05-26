#!/usr/bin/env python3
"""
Claude Desktop 历史会话浏览器
扫描本地 Claude Desktop 会话记录，支持按日期/话题/全部筛选，导出转录。
"""

import json
import os
import re
import glob
import sys
from datetime import datetime
from pathlib import Path

# ─── 路径常量 ───

CLAUDE_SUPPORT = Path.home() / "Library" / "Application Support" / "Claude"
CLAUDE_DOT = Path.home() / ".claude"

CODE_SESSIONS_BASE = CLAUDE_SUPPORT / "claude-code-sessions"
AGENT_SESSIONS_BASE = CLAUDE_SUPPORT / "local-agent-mode-sessions"


def _find_org_dirs(base: Path) -> list[Path]:
    """找到 <org>/<user> 层级目录。"""
    results = []
    if not base.exists():
        return results
    for org_dir in base.iterdir():
        if not org_dir.is_dir() or org_dir.name.startswith("."):
            continue
        for user_dir in org_dir.iterdir():
            if user_dir.is_dir() and not user_dir.name.startswith("."):
                results.append(user_dir)
    return results


def _encode_cwd(cwd: str) -> str:
    """将工作目录路径编码为 .claude/projects 下的目录名格式。"""
    return cwd.replace("/", "-").replace("_", "-")


def _find_transcript(session: dict) -> str:
    """根据会话元数据定位 JSONL 转录文件。"""
    cli_sid = session.get("cliSessionId", "")
    cwd = session.get("originCwd") or session.get("cwd") or ""
    source = session.get("_source", "")
    sid = session.get("sessionId", "")

    # 1. 尝试 ~/.claude/projects/<encoded-cwd>/<cliSessionId>.jsonl
    if cli_sid and cwd:
        encoded = _encode_cwd(cwd)
        candidate = CLAUDE_DOT / "projects" / encoded / f"{cli_sid}.jsonl"
        if candidate.exists():
            return str(candidate)

    # 2. agent 模式：在会话子目录中查找 JSONL
    if source == "agent" and sid:
        for org_user in _find_org_dirs(AGENT_SESSIONS_BASE):
            session_dir = org_user / sid
            if session_dir.exists():
                # 先找 .claude/projects 下的 jsonl
                jsonls = list(session_dir.glob("**/*.jsonl"))
                # 优先非 audit 的 jsonl
                non_audit = [j for j in jsonls if j.name != "audit.jsonl"]
                if non_audit:
                    return str(non_audit[0])
                if jsonls:
                    return str(jsonls[0])

    return ""


def scan_sessions() -> list[dict]:
    """扫描所有 Claude Desktop 会话，返回元数据列表。"""
    sessions = []

    # Claude Code Sessions
    for org_user in _find_org_dirs(CODE_SESSIONS_BASE):
        for f in org_user.glob("local_*.json"):
            try:
                data = json.loads(f.read_text())
                data["_source"] = "code"
                data["_file"] = str(f)
                sessions.append(data)
            except (json.JSONDecodeError, OSError):
                pass

    # Agent Mode Sessions
    for org_user in _find_org_dirs(AGENT_SESSIONS_BASE):
        for f in org_user.glob("local_*.json"):
            try:
                data = json.loads(f.read_text())
                data["_source"] = "agent"
                data["_file"] = str(f)
                sessions.append(data)
            except (json.JSONDecodeError, OSError):
                pass

    # 查找转录路径
    for s in sessions:
        s["_transcript"] = _find_transcript(s)

    # 按创建时间倒序
    sessions.sort(key=lambda x: x.get("createdAt", 0), reverse=True)
    return sessions


def format_timestamp(ts_ms: int) -> str:
    if not ts_ms:
        return "N/A"
    return datetime.fromtimestamp(ts_ms / 1000).strftime("%Y-%m-%d %H:%M")


def format_date(ts_ms: int) -> str:
    if not ts_ms:
        return "N/A"
    return datetime.fromtimestamp(ts_ms / 1000).strftime("%Y-%m-%d")


def format_time(ts_ms: int) -> str:
    if not ts_ms:
        return ""
    return datetime.fromtimestamp(ts_ms / 1000).strftime("%H:%M")


def get_dates(sessions: list[dict]) -> list[str]:
    """获取所有不重复日期（倒序）。"""
    dates = set()
    for s in sessions:
        d = format_date(s.get("createdAt", 0))
        if d != "N/A":
            dates.add(d)
    return sorted(dates, reverse=True)


def get_topics(sessions: list[dict]) -> list[str]:
    """获取所有不重复话题标题（去重后按首次出现时间倒序）。"""
    seen = {}
    for s in sessions:
        title = s.get("title") or "(无标题)"
        if title not in seen:
            seen[title] = s.get("createdAt", 0)
    return sorted(seen.keys(), key=lambda t: seen[t], reverse=True)


def filter_by_date(sessions: list[dict], date_str: str) -> list[dict]:
    return [s for s in sessions if format_date(s.get("createdAt", 0)) == date_str]


def filter_by_topic(sessions: list[dict], topic: str) -> list[dict]:
    return [s for s in sessions if (s.get("title") or "(无标题)") == topic]


def session_summary(s: dict) -> dict:
    """返回会话摘要信息。"""
    return {
        "title": s.get("title") or "(无标题)",
        "time": format_timestamp(s.get("createdAt", 0)),
        "time_short": format_time(s.get("createdAt", 0)),
        "last_activity": format_timestamp(s.get("lastActivityAt", 0)),
        "model": s.get("model", ""),
        "source": s.get("_source", ""),
        "cwd": s.get("originCwd") or s.get("cwd") or "",
        "has_transcript": bool(s.get("_transcript")),
        "sessionId": s.get("sessionId", ""),
    }


def _parse_ts(timestamp) -> str:
    """将各种格式的 timestamp 转为 HH:MM:SS。"""
    if not timestamp:
        return ""
    try:
        if isinstance(timestamp, str):
            return datetime.fromisoformat(
                timestamp.replace("Z", "+00:00")
            ).strftime("%H:%M:%S")
        elif isinstance(timestamp, (int, float)):
            return datetime.fromtimestamp(timestamp / 1000).strftime("%H:%M:%S")
    except (ValueError, OSError):
        pass
    return ""


def _clean_content(content: str) -> str:
    """清理用户消息中的系统标签。"""
    content = re.sub(
        r"<system-reminder>.*?</system-reminder>", "", content, flags=re.DOTALL
    )
    content = re.sub(
        r"<scheduled-task[^>]*>.*?</scheduled-task>",
        "[定时任务触发]",
        content,
        flags=re.DOTALL,
    )
    return content.strip()


def read_transcript(session: dict) -> list[dict]:
    """读取会话转录，返回结构化消息列表。"""
    path = session.get("_transcript", "")
    if not path or not os.path.exists(path):
        return []

    messages = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue

            msg_type = data.get("type", "")
            ts = _parse_ts(data.get("timestamp"))

            if msg_type == "user":
                msg = data.get("message", {})
                content = msg.get("content", "")
                if isinstance(content, str):
                    clean = _clean_content(content)
                    if clean:
                        messages.append({"role": "user", "time": ts, "content": clean})

            elif msg_type == "assistant":
                msg = data.get("message", {})
                content = msg.get("content", "")
                text_parts = []
                tool_parts = []

                if isinstance(content, list):
                    for block in content:
                        if not isinstance(block, dict):
                            continue
                        if block.get("type") == "text":
                            t = block.get("text", "").strip()
                            if t:
                                text_parts.append(t)
                        elif block.get("type") == "tool_use":
                            name = block.get("name", "")
                            inp = block.get("input", {})
                            detail = ""
                            if "file_path" in inp:
                                detail = f" → `{inp['file_path']}`"
                            elif "command" in inp:
                                detail = f" → `{str(inp['command'])[:100]}`"
                            elif "pattern" in inp:
                                detail = f" → `{inp['pattern']}`"
                            tool_parts.append(f"🔧 **{name}**{detail}")
                elif isinstance(content, str) and content.strip():
                    text_parts.append(content.strip())

                if text_parts or tool_parts:
                    messages.append(
                        {
                            "role": "assistant",
                            "time": ts,
                            "text": text_parts,
                            "tools": tool_parts,
                        }
                    )
    return messages


def format_session_list(sessions: list[dict]) -> str:
    """格式化会话列表为 Markdown 表格。"""
    if not sessions:
        return "没有找到会话。"

    lines = ["| # | 时间 | 会话名称 | 模型 | 类型 |"]
    lines.append("|---|------|----------|------|------|")
    for i, s in enumerate(sessions, 1):
        info = session_summary(s)
        source_label = "Agent" if info["source"] == "agent" else "Code"
        lines.append(
            f"| {i} | {info['time']} | {info['title']} | {info['model']} | {source_label} |"
        )
    return "\n".join(lines)


def format_transcript(session: dict, messages: list[dict]) -> str:
    """格式化转录为 Markdown。"""
    info = session_summary(session)
    lines = [
        f"# {info['title']}",
        "",
        "| 属性 | 值 |",
        "|------|------|",
        f"| **日期** | {info['time']} |",
        f"| **最后活动** | {info['last_activity']} |",
        f"| **模型** | {info['model']} |",
        f"| **类型** | {'Agent 模式' if info['source'] == 'agent' else 'Code 模式'} |",
        f"| **工作目录** | `{info['cwd']}` |",
        f"| **消息数** | {len(messages)} |",
        "",
        "---",
        "",
    ]

    for m in messages:
        time_label = f" `{m['time']}`" if m.get("time") else ""
        if m["role"] == "user":
            lines.append(f"### 👤 用户{time_label}")
            lines.append("")
            lines.append(m["content"])
            lines.append("")
        else:
            lines.append(f"### 🤖 助手{time_label}")
            lines.append("")
            for t in m.get("text", []):
                lines.append(t)
                lines.append("")
            if m.get("tools"):
                for tool in m["tools"]:
                    lines.append(f"- {tool}")
                lines.append("")

    return "\n".join(lines)


def export_transcript(session: dict, output_dir: str = ".") -> str:
    """导出会话转录到 Markdown 文件，返回文件路径。"""
    messages = read_transcript(session)
    if not messages:
        return ""

    info = session_summary(session)
    safe_title = re.sub(r"[^\w一-鿿\-]", "_", info["title"])
    date_str = format_date(session.get("createdAt", 0))
    filename = f"{safe_title}_{date_str}.md"
    filepath = os.path.join(output_dir, filename)

    content = format_transcript(session, messages)
    with open(filepath, "w") as f:
        f.write(content)

    return filepath


# ─── JSON 输出接口（供 Skill 调用） ───


def cmd_scan():
    """输出所有会话的摘要 JSON。"""
    sessions = scan_sessions()
    result = []
    for s in sessions:
        info = session_summary(s)
        info["date"] = format_date(s.get("createdAt", 0))
        result.append(info)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_dates():
    """输出所有日期。"""
    sessions = scan_sessions()
    dates = get_dates(sessions)
    date_info = []
    for d in dates:
        filtered = filter_by_date(sessions, d)
        date_info.append({"date": d, "count": len(filtered)})
    print(json.dumps(date_info, ensure_ascii=False, indent=2))


def cmd_topics():
    """输出所有话题。"""
    sessions = scan_sessions()
    topics = get_topics(sessions)
    topic_info = []
    for t in topics:
        filtered = filter_by_topic(sessions, t)
        topic_info.append({
            "topic": t,
            "count": len(filtered),
            "latest": format_timestamp(filtered[0].get("createdAt", 0)) if filtered else "",
        })
    print(json.dumps(topic_info, ensure_ascii=False, indent=2))


def cmd_list(filter_type: str = "", filter_value: str = ""):
    """输出会话列表的 Markdown 表格。"""
    sessions = scan_sessions()
    if filter_type == "date":
        sessions = filter_by_date(sessions, filter_value)
    elif filter_type == "topic":
        sessions = filter_by_topic(sessions, filter_value)
    print(format_session_list(sessions))


def cmd_transcript(session_id: str):
    """输出指定会话的转录 Markdown。"""
    sessions = scan_sessions()
    target = None
    for s in sessions:
        if s.get("sessionId") == session_id:
            target = s
            break
    if not target:
        print(f"未找到会话: {session_id}", file=sys.stderr)
        sys.exit(1)

    messages = read_transcript(target)
    if not messages:
        print("该会话没有可用的转录记录。")
        return
    print(format_transcript(target, messages))


def cmd_export(session_id: str, output_dir: str = "."):
    """导出指定会话的转录到文件。"""
    sessions = scan_sessions()
    target = None
    for s in sessions:
        if s.get("sessionId") == session_id:
            target = s
            break
    if not target:
        print(f"未找到会话: {session_id}", file=sys.stderr)
        sys.exit(1)

    filepath = export_transcript(target, output_dir)
    if filepath:
        print(f"已导出: {filepath}")
    else:
        print("该会话没有可用的转录记录。")


def main():
    if len(sys.argv) < 2:
        print("用法: session_browser.py <command> [args]")
        print()
        print("命令:")
        print("  scan                          扫描所有会话 (JSON)")
        print("  dates                         列出所有日期")
        print("  topics                        列出所有话题")
        print("  list [date|topic] [value]     列出会话 (Markdown 表格)")
        print("  transcript <session_id>       查看会话转录")
        print("  export <session_id> [outdir]  导出转录到文件")
        sys.exit(0)

    cmd = sys.argv[1]

    if cmd == "scan":
        cmd_scan()
    elif cmd == "dates":
        cmd_dates()
    elif cmd == "topics":
        cmd_topics()
    elif cmd == "list":
        ft = sys.argv[2] if len(sys.argv) > 2 else ""
        fv = sys.argv[3] if len(sys.argv) > 3 else ""
        cmd_list(ft, fv)
    elif cmd == "transcript":
        if len(sys.argv) < 3:
            print("需要提供 session_id", file=sys.stderr)
            sys.exit(1)
        cmd_transcript(sys.argv[2])
    elif cmd == "export":
        if len(sys.argv) < 3:
            print("需要提供 session_id", file=sys.stderr)
            sys.exit(1)
        outdir = sys.argv[3] if len(sys.argv) > 3 else "."
        cmd_export(sys.argv[2], outdir)
    else:
        print(f"未知命令: {cmd}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
