/* 临时自检脚本：不经过 vite（沙箱禁止 esbuild spawn 子进程），
 * 直接用 @vue/compiler-sfc 编译 EditorView.vue 验证语法与模板表达式。 */
import { readFileSync } from 'node:fs'
import { compileScript, compileStyle, compileTemplate, parse } from '@vue/compiler-sfc'

const file = 'src/views/EditorView.vue'
const source = readFileSync(file, 'utf8')
const { descriptor, errors } = parse(source, { filename: 'EditorView.vue' })
if (errors.length) {
  console.log('PARSE ERRORS:')
  for (const e of errors) console.log(' -', e.message, e.loc && e.loc.start ? JSON.stringify(e.loc.start) : '')
  process.exit(1)
}
console.log('parse OK (template +', descriptor.styles.length, 'style blocks)')

let bindings
try {
  const script = compileScript(descriptor, { id: 'check' })
  bindings = script.bindings
  console.log('script setup OK,', Object.keys(bindings || {}).length, 'bindings')
} catch (e) {
  console.log('SCRIPT ERROR:', e.message)
  process.exit(1)
}

const tpl = compileTemplate({
  source: descriptor.template.content,
  filename: 'EditorView.vue',
  id: 'check',
  compilerOptions: { bindingMetadata: bindings },
})
const tplErrors = (tpl.errors || []).map((e) => e.message || e)
if (tplErrors.length) {
  console.log('TEMPLATE ERRORS:')
  for (const e of tplErrors) console.log(' -', e)
  process.exit(1)
}
console.log('template OK, generated code', tpl.code.length, 'chars')

// 未在 setup/props 声明的标识符会被编译为 _ctx.xxx —— 有残留就说明模板里写了没定义的名字
const ctxRefs = [...new Set([...tpl.code.matchAll(/_ctx\.([\w$]+)/g)].map((m) => m[1]))]
if (ctxRefs.length) {
  console.log('UNBOUND TEMPLATE REFS (need fixing):', ctxRefs.join(', '))
  process.exit(1)
}
console.log('no unbound template refs')

for (const s of descriptor.styles) {
  const r = compileStyle({ source: s.content, filename: 'EditorView.vue', id: 'check', scoped: s.scoped })
  if (r.errors.length) {
    console.log('STYLE ERRORS:')
    for (const e of r.errors) console.log(' -', e.message || e)
    process.exit(1)
  }
}
console.log('styles OK')
console.log('EditorView.vue SFC compile: ALL PASS')
