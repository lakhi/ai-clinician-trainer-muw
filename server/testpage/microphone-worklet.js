// Turns the microphone into 20 ms pieces of 24 kHz, 16-bit audio. Runs in the browser's audio thread.
// Browsers record at 44.1 or 48 kHz, and not every browser converts that by itself.

const STEPS = 256 // positions between two input samples for which the filter is worked out in advance

class Resampler {
  constructor(from, to) {
    const reach = Math.ceil(8 * Math.max(1, from / to)) // input samples on each side that make up one output sample
    this.step = from / to
    this.position = 0
    this.width = 2 * reach
    this.input = new Float32Array(this.width)
    // Everything above half the target rate has to go, or it would come back as noise.
    const cutoff = Math.min(1, to / from) * 0.92
    this.filter = Array.from({ length: STEPS + 1 }, (_, s) =>
      Float32Array.from({ length: this.width }, (_, k) => {
        const x = k - reach + 1 - s / STEPS
        const wave = x === 0 ? cutoff : Math.sin(Math.PI * cutoff * x) / (Math.PI * x)
        return Math.abs(x) < reach ? wave * (0.5 + 0.5 * Math.cos((Math.PI * x) / reach)) : 0
      })
    )
  }

  convert(samples, take) {
    const all = new Float32Array(this.input.length + samples.length)
    all.set(this.input)
    all.set(samples, this.input.length)
    while (Math.floor(this.position) + this.width <= all.length) {
      const start = Math.floor(this.position)
      const filter = this.filter[Math.round((this.position - start) * STEPS)]
      let sum = 0
      for (let k = 0; k < this.width; k++) sum += all[start + k] * filter[k]
      take(sum)
      this.position += this.step
    }
    const used = Math.min(Math.floor(this.position), all.length)
    this.input = all.slice(used)
    this.position -= used
  }
}

class Microphone extends AudioWorkletProcessor {
  constructor({ processorOptions: { rate, piece } }) {
    super()
    this.resampler = new Resampler(sampleRate, rate)
    this.piece = new Int16Array(piece)
    this.filled = 0
  }

  process([input]) {
    if (input[0]) this.resampler.convert(input[0], (sample) => this.add(sample))
    return true
  }

  add(sample) {
    this.piece[this.filled++] = Math.max(-1, Math.min(1, sample)) * 32767
    if (this.filled < this.piece.length) return
    let sum = 0
    for (const s of this.piece) sum += s * s
    this.port.postMessage({ pcm: this.piece.slice().buffer, loudness: Math.sqrt(sum / this.piece.length) })
    this.filled = 0
  }
}

registerProcessor('microphone', Microphone)
