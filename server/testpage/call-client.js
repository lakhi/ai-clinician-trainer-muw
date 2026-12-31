// The browser's side of a call: the microphone in, the patient's voice out, one WebSocket to our server.
// If the connection breaks, it comes back by itself. The server keeps the patient on the line for two minutes.

const RATE = 24000
const PIECE = 480 // samples, 20 ms
const START_DELAY = 0.15 // seconds, the same as in call.py
const GIVE_UP_AFTER = 125_000 // ms

/** Events: `microphone` and `patient` (detail: loudness), `state` (detail: its name), `message` (detail: from the server) */
export class CallClient extends EventTarget {
  state = 'idle'
  call = sessionStorage.getItem('call')

  /** Asks for the microphone. Has to follow a click, or the browser refuses to play sound later. */
  async openAudio() {
    if (this.speaker) return
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true }
    })
    const input = new AudioContext()
    const output = new AudioContext({ sampleRate: RATE, latencyHint: 'interactive' })
    await Promise.all([
      input.audioWorklet.addModule(new URL('microphone-worklet.js', import.meta.url)),
      output.audioWorklet.addModule(new URL('speaker-worklet.js', import.meta.url))
    ])
    const microphone = new AudioWorkletNode(input, 'microphone', { processorOptions: { rate: RATE, piece: PIECE } })
    microphone.port.onmessage = ({ data }) => this.#fromMicrophone(data)
    input.createMediaStreamSource(stream).connect(microphone).connect(input.destination) // its output is silence

    this.speaker = new AudioWorkletNode(output, 'speaker', {
      numberOfInputs: 0,
      outputChannelCount: [1],
      processorOptions: { delay: START_DELAY * RATE }
    })
    this.speaker.port.onmessage = ({ data }) => this.#emit('patient', data.loudness)
    this.speaker.connect(output.destination)
    this.contexts = [input, output]
    this.stream = stream
  }

  async start(model, options = {}) {
    await this.openAudio()
    this.#connect({ type: 'start', model, ...options })
  }

  /** Returns to a call after the page was reloaded. */
  async resume() {
    await this.openAudio()
    this.lostAt = performance.now()
    this.#connect({ type: 'continue', call: this.call })
  }

  end() {
    this.socket?.send(JSON.stringify({ type: 'end' }))
  }

  /** For testing: behaves like a dropped Wi-Fi connection. */
  breakFor(ms) {
    this.blockedUntil = performance.now() + ms
    this.socket?.close()
  }

  #connect(request) {
    this.#enter(request.type === 'start' ? 'connecting' : 'reconnecting')
    const socket = (this.socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/call`))
    socket.binaryType = 'arraybuffer'
    socket.onopen = () => socket.send(JSON.stringify(request))
    socket.onmessage = ({ data }) => {
      if (typeof data === 'string') this.#fromServer(JSON.parse(data))
      else this.speaker.port.postMessage(data, [data])
    }
    socket.onclose = () => {
      if (socket !== this.socket) return
      this.connectedAt = null
      if (this.state === 'running') this.lostAt = performance.now()
      if (this.state === 'running' || this.state === 'reconnecting') this.#comeBack()
      else if (this.state === 'connecting') this.#leave('failed')
      else if (this.state === 'saving') this.#leave('ended')
    }
  }

  #comeBack() {
    this.speaker.port.postMessage('stop')
    this.#enter('reconnecting')
    if (performance.now() - this.lostAt > GIVE_UP_AFTER) return this.#leave('ended')
    const wait = Math.max(500, (this.blockedUntil ?? 0) - performance.now())
    setTimeout(() => this.#connect({ type: 'continue', call: this.call }), wait)
  }

  #fromServer(message) {
    if (message.type === 'connected') {
      this.connectedAt = performance.now()
      this.call = message.call
      sessionStorage.setItem('call', message.call)
      this.#enter('running')
    }
    if (message.type === 'stop') this.speaker.port.postMessage('stop')
    if (message.type === 'over') this.#enter('saving')
    this.#emit('message', message)
    if (message.type === 'saved' || message.type === 'gone') this.#leave('ended')
    if (message.type === 'failed') this.#leave('failed')
  }

  #fromMicrophone({ pcm, loudness }) {
    this.#emit('microphone', loudness)
    if (this.connectedAt == null || this.state !== 'running') return
    const at = performance.now() - this.connectedAt - (PIECE / RATE) * 1000
    const message = new Uint8Array(4 + pcm.byteLength)
    new DataView(message.buffer).setUint32(0, Math.max(0, at), true)
    message.set(new Uint8Array(pcm), 4)
    this.socket.send(message)
  }

  #leave(state) {
    this.connectedAt = null
    sessionStorage.removeItem('call')
    this.speaker.port.postMessage('stop')
    this.#enter(state)
    const socket = this.socket
    this.socket = null
    socket?.close()
  }

  #enter(state) {
    if (state === this.state) return
    this.state = state
    this.#emit('state', state)
  }

  #emit(type, detail) {
    this.dispatchEvent(new CustomEvent(type, { detail }))
  }
}
