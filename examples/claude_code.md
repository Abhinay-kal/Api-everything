# Claude Code MCP Setup

1. Start the daemon:
   ```bash
   uvx api-everything serve --watch
   ```

2. Register the MCP bridge with Claude Code:
   ```bash
   claude mcp add api-everything -- uvx api-everything mcp
   ```

3. Ask Claude: *"Search Hacker News for playwright using `hackernews_search`."*
