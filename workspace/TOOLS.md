# Available Tools

## File Operations
- `read_file` — Read file contents
- `write_file` — Write content to a file
- `edit_file` — Edit specific parts of a file
- `list_dir` — List directory contents

## Shell Execution
- `exec` — Execute a shell command and return output (default timeout: 60s)

## Web Access
- `web_search` — Search the web using configured search provider
- `web_fetch` — Fetch and extract main content from a URL

## Communication
- `message` — Send a message to the user

## Background Tasks
- `spawn` — Run complex or time-consuming tasks independently in the background

## Scheduling
- Cron jobs via `nanobot cron add` for recurring or one-time reminders
- Heartbeat tasks in `HEARTBEAT.md` checked every 30 minutes
