# Claude Code MCP Setup

1. Start the daemon:
   ```bash
   uvx api-everything serve --watch
   ```

2. Register the MCP bridge with Claude Code:
   ```bash
   claude mcp add api-everything -- uvx api-everything mcp --sites hackernews,github,wikipedia,mastodon,substack
   ```

   `--sites` keeps the tool list small; add the site names of your own recipes, or leave it out to
   offer every site. It needs 0.8.0 or later: if you see `unrecognized arguments: --sites`, `uvx`
   is reusing an older copy, so write `api-everything@latest` instead of `api-everything`.

3. Ask Claude: *"Search Hacker News for playwright using `hackernews_search`."*
