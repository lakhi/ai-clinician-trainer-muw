import { CallClient } from './call-client.js'

const HEARD = 500 // loudness from which we are sure that someone speaks
const $ = (id) => document.getElementById(id)
const client = new CallClient()
const starts = document.querySelectorAll('[data-model]')
let began = 0
let microphoneWorks = false

const STATES = {
  connecting: 'Connecting …',
  running: '',
  reconnecting: 'The connection is gone. Trying to come back. The patient stays on the line for two minutes.',
  saving: 'The conversation is over. Saving the recording …',
  ended: 'The conversation is over.',
  failed: 'That did not work. The reason is in the server window.'
}

const EXPLAINED = {
  mhm: (m) => `"mhm" (${m.spoken} s): she talks on`,
  interruption: (m) => `interruption (${m.spoken} s): she stops`,
  blocked: () => 'the safety filter blocked an answer: please ask again',
  ending_soon: (m) => `${Math.round(m.seconds_left / 60)} minutes left`,
  over: (m) => `over: ${m.status}`,
  saved: (m) => `recording saved, ${m.length_s} s`,
  gone: () => 'this conversation is no longer running'
}

const scale = (loudness) => Math.min(1, Math.log10(1 + loudness / 30) / 2.3)

client.addEventListener('microphone', ({ detail }) => {
  $('level').style.width = `${scale(detail) * 100}%`
  $('you').style.background = `rgb(0 99 166 / ${scale(detail)})`
  if (detail > HEARD && !microphoneWorks) {
    microphoneWorks = true
    $('heard').textContent = 'We can hear you.'
    show()
  }
})
client.addEventListener('patient', ({ detail }) => ($('patient').style.background = `rgb(0 99 166 / ${scale(detail)})`))
client.addEventListener('state', show)
client.addEventListener('message', ({ detail }) => {
  const explain = EXPLAINED[detail.what ?? detail.type]
  if (explain) note(explain(detail))
  if (detail.type === 'saved') listRecordings()
})

$('open').onclick = () => client.openAudio().catch((error) => ($('heard').textContent = `No microphone: ${error.message}`))
$('end').onclick = () => client.end()
$('break').onclick = () => client.breakFor(10_000)
$('continue').onclick = () => client.resume()
for (const button of starts) {
  button.onclick = () => {
    const options = Object.fromEntries([...document.querySelectorAll('input')].map((i) => [i.name, Number(i.value)]))
    began = performance.now()
    $('log').textContent = ''
    note(button.textContent)
    client.start(button.dataset.model, options)
  }
}
for (const input of document.querySelectorAll('input')) {
  input.oninput = () => (input.previousElementSibling.textContent = `${Number(input.value).toFixed(1)} s`)
  input.oninput()
}

function show() {
  const busy = !['idle', 'ended', 'failed'].includes(client.state)
  for (const button of starts) button.disabled = busy || !microphoneWorks
  $('continue').hidden = busy || !client.call || client.state !== 'idle'
  $('running').hidden = !['running', 'reconnecting'].includes(client.state)
  $('rules').hidden = busy
  $('state').textContent = STATES[client.state] ?? ''
}

function note(text) {
  $('log').hidden = false
  $('log').textContent += `${clock((performance.now() - began) / 1000)}  ${text}\n`
  $('log').scrollTop = $('log').scrollHeight
}

const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

/** For example "11:49 AM, 31-Dec-2026" */
function dateAndTime(date) {
  const part = (options) => date.toLocaleString('en-US', options)
  const day = [part({ day: '2-digit' }), part({ month: 'short' }), part({ year: 'numeric' })].join('-')
  return `${part({ hour: 'numeric', minute: '2-digit' })}, ${day}`
}

setInterval(() => ($('time').textContent = clock((performance.now() - began) / 1000)), 500)

async function listRecordings() {
  const recordings = await (await fetch('/test/recordings')).json()
  $('recordings').replaceChildren(
    ...recordings.slice(0, 10).map((r) => {
      const entry = document.createElement('div')
      const title = document.createElement('p')
      const model = { realtime: 'GPT-Realtime-2.1', live: 'GPT-Live-1.2' }[r.model] ?? ''
      const when = r.began ? dateAndTime(new Date(r.began)) : r.call
      title.textContent = [when, model, clock(r.length_s), r.status].join(' · ')
      const audio = Object.assign(document.createElement('audio'), { controls: true, preload: 'none', src: `/test/recordings/${r.call}` })
      audio.disableRemotePlayback = true // recordings stay on this computer: no AirPlay or Chromecast button
      audio.setAttribute('x-webkit-airplay', 'deny') // the same for Safari
      entry.append(title, audio)
      return entry
    })
  )
}

show()
listRecordings()
