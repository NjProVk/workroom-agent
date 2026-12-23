/* The tools an agent has, for the pages that let one be chosen by name (Settings -> Hooks): the app's own, in
   the groups of Settings -> Tools, then those of every MCP server that has told its tools (plain: the name its
   server gives it). */
window.ToolList = (function toolList() {
  "use strict";
  function groups(state, t) {
    const live = state.current?.tool_catalog, own = live?.builtins?.length ? live.builtins : state.catalog.tools?.builtins || [];
    const servers = { ...state.catalog.tools?.mcp };
    for (const row of live?.mcp || []) servers[row.name] = row;
    const times = new Map(own.map((tool) => [tool.name, 1]));
    for (const server of Object.values(servers)) for (const tool of server.tools || []) times.set(tool.name, (times.get(tool.name) || 0) + 1);
    // The engine puts the server's name before a tool that is called like another one (mcp_client/manager.py).
    const called = (server, name) => (times.get(name) > 1 ? `${server.replace(/[^\w-]/g, "_")}__${name}` : name);
    return [["toolGroupWrite", (tool) => tool.destructive], ["toolGroupRead", (tool) => tool.read_only], ["toolGroupOther", (tool) => !tool.destructive && !tool.read_only]]
      .map(([key, fits]) => ({ title: t(key), tools: own.filter(fits) }))
      .concat(Object.entries(servers).map(([name, server]) => ({ title: name, server: true, tools: (server.tools || []).map((tool) => ({ ...tool, name: called(name, tool.name), plain: tool.name })) })))
      .filter((group) => group.tools.length);
  }
  return { groups };
})();
