// WAVE-1: Code Mode router вЂ” same pattern as skill_select.
// In the context hook (after brief push), find the host Code Mode block in
// event.system and compress it 79Kв†’5K when the current step's CAP doesn't
// include "codemode".  When CAP=codemode, the full catalog stays.
//
// This works because event.system is a mutable array at hook time.
// The host injects the block BEFORE our hook; we mutate it AFTER.

const CODE_MODE_ORIGINS = ["core/codemode", "core/codemode,core/mcp-guidance,core/skill-guidance,core/date,core/environment"]
const CODE_MODE_PREFIX = "# Code Mode"
// WAVE-1b: Orchestrator role block (18K static). Origin may be "core/model" or
// start with "You are the **Code Orchestrator**". Compress to role essence when
// CAP doesn't include "orchestrator"/"factory".
const ORCHESTRATOR_PREFIX = "You are the **Code Orchestrator**"

/** Extract tool names + 1-line descriptions from the full Code Mode block. */
export function compressCodeMode(fullText) {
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

  const header = "# Code Mode (compressed вЂ” full JSON schema when CAP includes codemode)\n"
  const toolList = tools.slice(0, 60).map((t) => `- ${t.name}: ${t.desc}`).join("\n")
  const tail = tools.length > 60 ? `\n... and ${tools.length - 60} more (full catalog when CAP=codemode)` : ""
  return header + toolList + tail
}

/** WAVE-1b: compress the 18K Orchestrator role block to ~2K essence. */
export function compressOrchestrator(fullText) {
  if (!fullText || fullText.includes("orchestrator-compressed")) return fullText
  // Extract role-defining sentences: factory, workers, review, quality, dispatch
  const lines = fullText.split("\n")
  const keepers = []
  const keywords = ["factory", "worker", "review", "quality", "dispatch", "orchestrat", "module", "distribute", "control"]
  for (const line of lines) {
    const lower = line.toLowerCase()
    if (keywords.some((k) => lower.includes(k)) && line.trim().length > 20) {
      keepers.push(line.trim().slice(0, 200))
    }
  }
  if (keepers.length === 0) return "# Orchestrator role (compressed)\n" + fullText.slice(0, 1500)
  return "# Orchestrator role (compressed вЂ” full when CAP=orchestrator) [orchestrator-compressed]\n" + keepers.slice(0, 15).join("\n") + "\n... (full role when CAP includes orchestrator)"
}

/** Apply Code Mode routing to event.system in the context hook.
 *  Call AFTER the brief has been pushed (event.system already has DOM block).
 *  Returns { compressed: boolean, savedChars: number } for observability.
 */
export function routeCodeModeBlock(eventSystem, stepCaps) {
  if (!Array.isArray(eventSystem)) return { compressed: false, savedChars: 0 }
  const needsFull = Array.isArray(stepCaps) && stepCaps.some(
    (c) => String(c).toLowerCase().includes("codemode") || String(c).toLowerCase().includes("browser")
  )
  let savedChars = 0
  let compressed = false
  for (let i = 0; i < eventSystem.length; i++) {
    const block = eventSystem[i]
    if (!block || typeof block.text !== "string") continue
    const origin = String(block.origin || "")
    const text = block.text
    // --- Code Mode block ---
    const isCodeMode =
      CODE_MODE_ORIGINS.some((o) => origin.includes(o.replace("core/", ""))) ||
      text.startsWith(CODE_MODE_PREFIX) ||
      origin.includes("codemode")
    if (isCodeMode) {
      if (needsFull) { continue }
      const originalLen = text.length
      const compressedText = compressCodeMode(text)
      // Replace array entry (event.system entries may be frozen; index assign persists)
      eventSystem[i] = Object.assign({}, block, { text: compressedText, origin: (origin ? origin + ",dom-routed" : "dom-routed") })
      savedChars += originalLen - compressedText.length
      compressed = true
      continue
    }
    // --- Orchestrator role block (WAVE-1b) ---
    const isOrchestrator =
      origin.includes("core/model") ||
      text.startsWith(ORCHESTRATOR_PREFIX) ||
      (origin.includes("model") && text.length > 5000 && text.includes("Orchestrator"))
    if (isOrchestrator) {
      const needsOrch = Array.isArray(stepCaps) && stepCaps.some(
        (c) => String(c).toLowerCase().includes("orchestrator") || String(c).toLowerCase().includes("factory")
      )
      if (needsOrch) { continue }
      const originalLen = text.length
      const compressedText = compressOrchestrator(text)
      eventSystem[i] = Object.assign({}, block, { text: compressedText, origin: (origin ? origin + ",dom-routed" : "dom-routed") })
      savedChars += originalLen - compressedText.length
      compressed = true
      continue
    }
  }
  return { compressed, savedChars }
}
