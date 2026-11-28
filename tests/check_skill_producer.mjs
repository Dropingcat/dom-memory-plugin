import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { fileURLToPath } from "node:url"
import { dirname, join } from "node:path"
import test from "node:test"

import { register, stepFromBrief } from "../opencode/index.js"
import { computeFingerprint } from "../opencode/gates/tau_gate.js"

const PY = process.env.DOM_PYTHON || process.env.PYTHON_BIN || "python"
const HERE = dirname(fileURLToPath(import.meta.url))
const SCRIPT = join(HERE, "..", "opencode", "scripts", "queue_producer.py")

const BRIEF = [
  "[DOM MEMORY INDEX] plan r28 · 26 items / 26 open · 497 claims · CHAIN_OK",
  "MAIN TASK: Разработка плагина DOM (root 149d33e5)",
  "LINE:",
  '  П15 "card — verified card has this skill" [ER pending] baseline: card',
  'CURRENT: П15 "card — verified card has this skill" [ER pending] anchor ?',
  "ACTIVE: pinned by current_task=П15",
  "CURRENT MEANING: card verification means the card provides the capability",
  "WHY: the selector must trust curated provides",
  "NOW: implement the card check",
  "NEXT: 1) П1 Timeout: 100 ms [pending]",
].join("\n")

test("stepFromBrief reads the CURRENT line, its context and the plan revision", () => {
  const step = stepFromBrief(BRIEF)
  assert.equal(step.step_id, "П15")
  assert.equal(step.title, "card — verified card has this skill")
  assert.equal(step.plan_version, 28)
  assert.deepEqual(step.cap, [])
  assert.match(step.context, /card verification means/)
  assert.match(step.context, /trust curated provides/)
  assert.match(step.context, /implement the card check/)
  assert.ok(step.context.length <= 600)
})

test("stepFromBrief handles the auto CURRENT form and no-plan notes", () => {
  const auto = stepFromBrief('CURRENT (auto): П1 "Timeout: 100 ms" [pending blocked] anchor ?')
  assert.equal(auto.step_id, "П1")
  assert.equal(auto.title, "Timeout: 100 ms")
  assert.equal(auto.plan_version, undefined)
  assert.equal(auto.context, undefined)

  assert.equal(stepFromBrief("[DOM MEMORY INDEX] no active plan items; call dom_plan_status/dom_plan_ingest.\n"), null)
  assert.equal(stepFromBrief("memory started for this project (branch main)"), null)
  assert.equal(stepFromBrief(""), null)
  assert.equal(stepFromBrief(undefined), null)
})

test("producer state and the JS tau-gate hash the same sigma", () => {
  const result = spawnSync(
    PY,
    ["-B", SCRIPT, "--step", JSON.stringify({ step_id: "П2", title: "L2 V5 migration", cap: ["sqlite", "migration"] }),
      "--no-cache"],
    { encoding: "utf8", timeout: 120000, windowsHide: true },
  )
  assert.equal(result.error, undefined, String(result.error))
  assert.equal(result.status, 0, result.stderr)
  const data = JSON.parse(result.stdout)
  assert.equal(data.status, "OK", JSON.stringify(data))
  assert.equal(typeof data.block_text, "string")
  assert.ok(data.block_text.length > 0 && data.block_text.length <= 800)
  assert.equal(computeFingerprint(data.state), data.fingerprint)
  assert.equal(data.state.indexDigest, data.index_digest)
  assert.equal(data.state.stepId, data.step_id)
})

/* F1 regression: the producer block must reach the request under assembly.  The
   keyed instruction entry is attempted first (the live host accepts it silently),
   so the block only counts as delivered when it is observed in `event.system`. */
test("skill-queue reaches the context request (F1 regression)", async () => {
  const base = mkdtempSync(join(tmpdir(), "dom-skill-queue-"))
  const root = join(base, "plugin")
  const project = join(base, "project")
  const plans = join(project, "plans")
  for (const dir of [join(root, "hooks"), join(root, "scripts"), plans]) mkdirSync(dir, { recursive: true })
  writeFileSync(join(root, "hooks", "plan_hook.py"), "import sys\nsys.exit(0)\n", "utf8")

  const brief = [
    "[DOM MEMORY INDEX] plan r7 · 1 items / 1 open · 3 claims · CHAIN_OK",
    'CURRENT: П2 "Add sqlite migration" [pending] anchor abcdef12 CAP: sqlite,migration',
  ].join("\n")
  writeFileSync(
    join(root, "hooks", "plan_check_hook.py"),
    `import sys\nsys.stdout.write(${JSON.stringify(brief)})\n`,
    "utf8",
  )

  const BLOCK = "use: sqlite-migration (sqlite,migration)"
  writeFileSync(
    join(root, "scripts", "queue_producer.py"),
    `import json, sys
args = sys.argv
step = json.loads(args[args.index("--step") + 1])
cap = list(step.get("cap") or [])
state = {"stepId": step.get("step_id", ""), "capSet": cap, "categoryHint": "",
         "markers": [], "planVersion": int(step.get("plan_version") or 0), "indexDigest": "idx-f1"}
print(json.dumps({"status": "OK", "step_id": step.get("step_id", ""), "plan_version": state["planVersion"],
                  "index_digest": "idx-f1", "state": state, "block_text": ${JSON.stringify(BLOCK)},
                  "queue": ["sqlite-migration"], "gaps": [], "confidence_bp": 6500}, ensure_ascii=False))
`,
    "utf8",
  )

  const handlers = {}
  const puts = []
  const ctx = {
    options: {
      pluginRoot: root,
      projectDir: project,
      planDir: plans,
      pythonPath: PY,
      timeoutMs: 30000,
      skillTimeoutMs: 30000,
    },
    location: { directory: project },
    session: {
      hook: async (name, fn) => {
        handlers[name] = fn
        return { dispose() {} }
      },
      instructions: { entry: { put: (key, value) => puts.push([key, value]) } },
    },
  }
  const cleanup = await register(ctx)
  const logged = []
  const original = console.log
  console.log = (...args) => logged.push(args.join(" "))
  try {
    const sessionID = `skill-queue-${process.pid}-${Date.now()}`
    await handlers.prompt({ sessionID, prompt: { text: "go" } })
    assert.equal(handlers.context instanceof Function, true, "context hook must be registered")

    const event = { sessionID, system: [] }
    await handlers.context(event)

    const texts = event.system.map((block) => (typeof block?.text === "string" ? block.text : ""))
    assert.equal(texts.filter((text) => text.includes(BLOCK)).length, 1, JSON.stringify(texts))
    // The entry was attempted, but the observed delivery is the request array.
    assert.equal(puts.length, 1)
    assert.equal(puts[0][0], "dom.skill-queue")
    assert.ok(
      logged.some((line) => /skill-queue injected via system: sqlite-migration/.test(line)),
      logged.join("\n"),
    )

    // A throwing entry must not lose the block: the fallback delivers and warns.
    const warnings = []
    const originalWarn = console.warn
    console.warn = (...args) => warnings.push(args.join(" "))
    try {
      const secondSession = `${sessionID}-entry-error`
      ctx.session.instructions.entry.put = () => {
        throw new Error("entry unavailable")
      }
      await handlers.prompt({ sessionID: secondSession, prompt: { text: "go" } })
      const second = { sessionID: secondSession, system: [] }
      await handlers.context(second)
      assert.ok(second.system.some((block) => String(block?.text ?? "").includes(BLOCK)), JSON.stringify(second.system))
      assert.ok(
        warnings.some((line) => /entry\.put failed: entry unavailable/.test(line)),
        warnings.join("\n"),
      )
    } finally {
      console.warn = originalWarn
    }
  } finally {
    console.log = original
    cleanup()
    rmSync(base, { recursive: true, force: true })
  }
})
