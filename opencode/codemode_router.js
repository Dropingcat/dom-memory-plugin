// WAVE-1: Code Mode router — same pattern as skill_select.
// In the context hook (after brief push), find the host Code Mode block in
// event.system and compress it 79K→5K when the current step's CAP doesn't
// include "codemode".  When CAP=codemode, the full catalog stays.
//
// This works because event.system is a mutable array at hook time.
// The host injects the block BEFORE our hook; we mutate it AFTER.

const CODE_MODE_ORIGINS = ["core/codemode", "core/codemode,core/mcp-guidance,core/skill-guidance,core/date,core/environment"]
const CODE_MODE_PREFIX = "# Code Mode"

/** Extract tool names + 1-line descriptions from the full Code Mode block. */
function compressCodeMode(fullText) {
  if (!fullText || fullText.length < 1000) return fullText  // already compressed or absent
  const lines = fullText.split("\n")
  const tools = []
  for (const line of lines) {
    // Match "- tools.browser.back" or "## tools.browser" or "tools.browser.check({"
    const m = line.match(/(?:^|\s)(tools\.[a-z_]+(?:\.[a-z_]+)?)|(?:^|\s)(browser\.[a-z_]+(?:\.[a-z_]+)?)|(?:^|\s)(dom_[a-z_]+)/)
    if (m) {
      const name = (m[1] || m[2] || m[3]).trim()
      // Skip duplicates
      if (!tools.some((t) => t.name === name)) {
        // Grab a short description from the same line if present
        const desc = line.replace(name, "").replace(/[{}]/g, "").trim().slice(0, 80)
        tools.push({ name, desc: desc || "tool" })
      }
    }
  }
  if (tools.length === 0) return "# Code Mode (catalog unavailable)\n" + fullText.slice(0, 2000)

  const header = "# Code Mode (compressed — full JSON schema when CAP includes codemode)\n"
  const toolList = tools.slice(0, 60).map((t) => `- ${t.name}: ${t.desc}`).join("\n")
  const tail = tools.length > 60 ? `\n... and ${tools.length - 60} more (full catalog when CAP=codemode)` : ""
  return header + toolList + tail
}

/** Apply Code Mode routing to event.system in the context hook.
 *  Call AFTER the brief has been pushed (event.system already has DOM block).
 *  Returns { compressed: boolean, savedChars: number } for observability.
 */
function routeCodeModeBlock(eventSystem, stepCaps) {
  if (!Array.isArray(eventSystem)) return { compressed: false, savedChars: 0 }
  const needsFull = Array.isArray(stepCaps) && stepCaps.some(
    (c) => String(c).toLowerCase().includes("codemode") || String(c).toLowerCase().includes("browser")
  )
  let savedChars = 0
  let compressed = false
  for (let i = 0; i < eventSystem.length; i++) {
    const block = eventSystem[i]
    if (!block || typeof block.text !== "string") continue
    const isCodeMode =
      CODE_MODE_ORIGINS.includes(block.origin || "") ||
      block.text.startsWith(CODE_MODE_PREFIX) ||
      (block.origin && String(block.origin).includes("codemode"))
    if (!isCodeMode) continue
    if (needsFull) {
      // Restore full catalog if previously compressed (check marker)
      if (block.text.includes("compressed")) {
        // Full text was replaced; we don't have the original in memory.
        // Re-fetch from host cache not possible — leave as-is with marker.
        // Full catalog comes back on next host restart.
      }
      continue  // keep full block
    }
    // Compress
    const originalLen = block.text.length
    block.text = compressCodeMode(block.text)
    savedChars = originalLen - block.text.length
    compressed = true
    // Mark origin so we know it was routed
    block.origin = block.origin ? block.origin + ",dom-routed" : "dom-routed"
    break  // only compress the first Code Mode block
  }
  return { compressed, savedChars }
}