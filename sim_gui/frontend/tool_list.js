/* The tools an agent has, for the pages that let one be chosen by name (Settings -> Hooks, Permissions): the
   app's own, in the groups of Settings -> Tools, then those of every MCP server there is that has told its
   tools. A server's tool is known as mcp__<server>__<tool> (plain: the name its server gives it): the engine
   knows it so whatever else is called the same (agent_sim/core/tool_meta.py names_of). */
window.ToolList = (function toolList() {
  "use strict";
  function groups(state, t) {
    const live = state.current?.tool_catalog, own = live?.builtins?.length ? live.builtins : state.catalog.tools?.builtins || [];
    const there = new Set((state.catalog.mcp || []).map((server) => server.name)); // one taken out leaves its tools in the memory
    const servers = Object.fromEntries(Object.entries(state.catalog.tools?.mcp || {}).filter(([name]) => there.has(name)));
    for (const row of live?.mcp || []) servers[row.name] = row;
    return [["toolGroupWrite", (tool) => tool.destructive], ["toolGroupRead", (tool) => tool.read_only], ["toolGroupOther", (tool) => !tool.destructive && !tool.read_only]]
      .map(([key, fits]) => ({ title: t(key), tools: own.filter(fits) }))
      .concat(Object.entries(servers).map(([name, server]) => ({ title: name, server: true, tools: (server.tools || []).map((tool) => ({ ...tool, name: `mcp__${name}__${tool.name}`, plain: tool.name, label: tool.name })) })))
      .filter((group) => group.tools.length);
  }
  return { groups };
})();
