import { readFileSync } from 'node:fs'
import { parse, compileScript, compileTemplate } from 'vue/compiler-sfc'

let bad = 0
for (const f of process.argv.slice(2)) {
  const src = readFileSync(f, 'utf8')
  const { descriptor, errors } = parse(src, { filename: f })
  const errs = [...errors]
  if (!errs.length) {
    try {
      compileScript(descriptor, { id: 'check' })
      const tpl = compileTemplate({ source: descriptor.template.content, filename: f, id: 'check' })
      errs.push(...tpl.errors)
    } catch (e) {
      errs.push(e)
    }
  }
  if (errs.length) {
    bad++
    console.error('FAIL', f)
    for (const e of errs) console.error('  ', e.message || e)
  } else {
    console.log('OK  ', f)
  }
}
process.exitCode = bad ? 1 : 0
