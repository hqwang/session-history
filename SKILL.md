---
name: session-history
description: 浏览和导出 Claude Desktop 历史会话记录。支持按日期、话题筛选或查看全部。Use when user mentions 会话记录, 历史会话, 聊天记录, session history, 查看之前的对话, 对话历史, 导出会话, browse sessions, chat history。
---

# Claude Desktop 会话历史浏览器

交互式浏览和导出本地 Claude Desktop 历史会话记录。

## 脚本位置

`~/.claude/skills/session-history/scripts/session_browser.py`

## 工作流程

严格按以下步骤执行，使用 AskUserQuestion 工具与用户交互。

### Step 1 — 扫描会话

运行脚本获取概览：

```bash
python3 ~/.claude/skills/session-history/scripts/session_browser.py scan
```

返回 JSON 数组，每个元素包含 `title`, `time`, `date`, `model`, `source`, `has_transcript`, `sessionId`。

### Step 2 — 询问筛选方式

用 AskUserQuestion 询问用户：

- **按日期筛选** — 先选日期，再选会话
- **按话题筛选** — 先选话题，再选会话
- **查看全部** — 直接展示所有会话列表

### Step 3 — 获取筛选数据

根据用户选择运行对应命令：

```bash
# 获取日期列表
python3 ~/.claude/skills/session-history/scripts/session_browser.py dates

# 获取话题列表
python3 ~/.claude/skills/session-history/scripts/session_browser.py topics

# 按日期过滤的会话列表 (Markdown 表格)
python3 ~/.claude/skills/session-history/scripts/session_browser.py list date 2026-05-22

# 按话题过滤的会话列表
python3 ~/.claude/skills/session-history/scripts/session_browser.py list topic "Daily report comment"

# 全部会话列表
python3 ~/.claude/skills/session-history/scripts/session_browser.py list
```

### Step 4 — 展示会话列表

将命令输出的 Markdown 表格展示给用户。表格包含序号、时间、会话名称、模型、类型。

用 AskUserQuestion 让用户选择要查看的会话。选项中列出会话名称和时间。

### Step 5 — 展示会话内容

根据用户选择的 sessionId 获取转录：

```bash
python3 ~/.claude/skills/session-history/scripts/session_browser.py transcript <session_id>
```

将输出的 Markdown 直接展示给用户。

### Step 6 — 后续操作

用 AskUserQuestion 询问用户：

- **导出到文件** — 运行 `export <session_id> [output_dir]` 导出 Markdown 文件
- **继续查看其他会话** — 回到 Step 2
- **结束** — 结束浏览

导出命令：

```bash
python3 ~/.claude/skills/session-history/scripts/session_browser.py export <session_id> /path/to/output
```

## 展示规范

- 会话列表：Markdown 表格，包含序号、时间、会话名称、模型、类型
- 会话排序：始终按时间倒序
- 会话内容：直接输出脚本返回的 Markdown 格式
- 用中文回复用户
