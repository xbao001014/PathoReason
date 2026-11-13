// OpenCode 1.18.33 copies optional websearch arguments into permission metadata
// before applying its defaults. Undefined values make GET /permission fail.
// Normalize at the native tool boundary; never change the permission decision.
export default async function websearchPermissionCompatibility() {
  return {
    "tool.execute.before": async ({ tool }, { args }) => {
      if (tool !== "websearch") return;
      for (const [key, value] of Object.entries({
        numResults: 8,
        livecrawl: "fallback",
        type: "auto",
        contextMaxCharacters: 10000,
      })) {
        if (args[key] === undefined) args[key] = value;
      }
    },
  };
}
