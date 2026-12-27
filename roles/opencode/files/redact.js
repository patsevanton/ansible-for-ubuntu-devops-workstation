import { spawnSync } from "node:child_process"

// The agent could write [REDACTED] over a real value, so files stay as they are.
const files = ["read", "edit", "write", "apply_patch"]

// opencode cuts long output and keeps all of it in a file. A part can't be
// checked, as the line that says what a value is may be missing.
const savedIn = (args, result) =>
  /[\\/]opencode[\\/]tool-output[\\/]/.test(args?.filePath) ? args.filePath : result.metadata?.outputPath
const note = (path) =>
  `[redact: this output is too long to check in parts, so it is hidden. To see it, run: f=$(mktemp); redact < '${path.replaceAll("'", "'\\''")}' > $f; echo $f   Then print that file in parts.]`

const clean = (text) => {
  const run = spawnSync("redact", { input: text, encoding: "utf8", maxBuffer: 1 << 28 })
  return !run.error && run.status === 0 ? run.stdout : "[this result is hidden, as redact did not run]"
}

export default {
  id: "redact",
  async setup(ctx) {
    await ctx.tool.hook("execute.after", async (event) => {
      if (event.status !== "completed" || !event.result) return
      const { tool, input, result } = event
      const path = savedIn(input, result)
      if (path) {
        result.output = note(path)
        result.content = result.content && [{ type: "text", text: note(path) }]
        return
      }
      if (files.includes(tool)) return
      if (typeof result.output === "string") result.output = clean(result.output)
      for (const part of result.content ?? []) {
        if (typeof part.text === "string") part.text = clean(part.text)
        for (const key of ["text", "uri"]) {
          if (typeof part.resource?.[key] === "string") part.resource[key] = clean(part.resource[key])
        }
      }
    })
  },
}
